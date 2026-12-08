"""Consulta puntual de cuentas autorizadas por el usuario de esta instalación."""
import base64
import getpass
import json
import re
from contextlib import closing
from datetime import datetime,timedelta,timezone
from urllib.parse import quote,urlencode
from urllib.request import Request,urlopen
from credencial import location,password_for,store_password
from google_tasks import pages,service

CALENDAR_SCOPE='https://www.googleapis.com/auth/calendar.readonly'


def fetch_jira():
    settings=json.loads(password_for('jira-revision'))
    site=settings['site']
    if not re.fullmatch(r'https://[a-z0-9-]+\.atlassian\.net',site):raise ValueError('Sitio Jira incorrecto')
    auth=base64.b64encode((settings['user']+':'+settings['key']).encode()).decode()
    token=None
    while True:
        params={'jql':'assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC','fields':['summary','status'],'maxResults':100}
        if token:params['nextPageToken']=token
        req=Request(site+'/rest/api/3/search/jql',data=json.dumps(params).encode(),headers={'Content-Type':'application/json','Authorization':'Basic '+auth})
        with urlopen(req,timeout=30) as reply:data=json.load(reply)
        for i in data['issues']:
            yield i['key'],i['fields']['summary'],i['fields']['status']['name'],site+'/browse/'+quote(i['key'])
        token=data.get('nextPageToken')
        if not token:return


def fetch_calendar():
    api=service('calendar-revision','https://www.googleapis.com/calendar/v3/')
    now=datetime.now(timezone.utc)
    query=urlencode({'singleEvents':'true','orderBy':'startTime','timeMin':now.isoformat(),'timeMax':(now+timedelta(days=30)).isoformat()})
    for calendar in pages(api,'users/me/calendarList?maxResults=250'):
        for event in pages(api,'calendars/'+quote(calendar['id'],safe='')+'/events?'+query):
            when=event.get('start',{})
            yield event['id'],event.get('summary','Evento'),when.get('dateTime',when.get('date','')),event.get('htmlLink','')


def fetch_tasks():
    api=service()
    for entry in pages(api,'users/@me/lists?maxResults=100'):
        for item in pages(api,'lists/'+quote(entry['id'],safe='')+'/tasks?maxResults=100&showCompleted=true&showHidden=true'):
            yield item['id'],item.get('title',''),item['status'],item.get('webViewLink',''),item.get('notes',''),item.get('updated','')


def review(connect):
    report=[]
    for title,key,fn in [('Jira','jira-revision',fetch_jira),('Google Calendar','calendar-revision',fetch_calendar),('Google Tasks','google-tasks',fetch_tasks)]:
        if not location(key).is_file():
            report.append(title+' · sin conectar')
            continue
        try:
            rows=list(fn())
            if title=='Jira':
                with closing(connect()) as db,db:
                    db.execute('DELETE FROM review_jira')
                    db.executemany('INSERT OR REPLACE INTO review_jira VALUES(?,?)',[(key,name+' · '+state) for key,name,state,_ in rows])
            if title=='Google Tasks':
                from fichas import change
                with closing(connect()) as db,db:
                    mapped=db.execute("SELECT 1 FROM sqlite_master WHERE name='google_keys'").fetchone()
                    for row in rows:
                        if not mapped or len(row)<6:continue
                        match=re.search(r'\[SeMem ([a-f0-9]{32})\]',row[4])
                        if not match or not row[5]:continue
                        card=db.execute("SELECT t.id,t.area,t.state FROM google_keys g JOIN tasks t ON t.id=g.task WHERE ref=?",(match[1],)).fetchone()
                        if card and card[2] not in ('Archivada','Postpuesta'):
                            stamp=int(datetime.fromisoformat(row[5].replace('Z','+00:00')).timestamp())
                            change(db,card[0],card[1],'Cerrada' if row[2]=='completed' else 'Pendiente',stamp,'Estado confirmado en Google Tasks')
            report.append(f'{title} · {len(rows)} resultados')
            report.extend(f'{name} · {state}' for _,name,state,*_ in rows)
        except Exception as exc:
            report.append(f'{title} · cobertura parcial ({type(exc).__name__})')
    return '\n'.join(report)


if __name__=='__main__':
    import argparse
    from pathlib import Path
    from google_tasks import authorize
    p=argparse.ArgumentParser()
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--jira',action='store_true')
    g.add_argument('--calendar',type=Path)
    args=p.parse_args()
    if args.calendar:authorize(args.calendar,'calendar-revision',CALENDAR_SCOPE)
    else:
        site=input('URL de Jira Cloud: ').strip().rstrip('/')
        if not re.fullmatch(r'https://[a-z0-9-]+\.atlassian\.net',site):p.error('Se requiere un sitio Jira Cloud')
        store_password('jira-revision',json.dumps({'site':site,'user':input('Correo: ').strip(),'key':getpass.getpass('Token de lectura: ')}))
