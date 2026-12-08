"""Conector delegado de solo lectura para Microsoft Teams (Graph v1.0)."""
import html
import re
import time
import uuid
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from tempfile import TemporaryFile
from urllib.parse import quote, urlencode, urlsplit

from canales import MailText, advance, position, save
from credencial import location, password_for, store_password

GRAPH = 'https://graph.microsoft.com/v1.0'
SCOPES = ['Chat.Read', 'Team.ReadBasic.All', 'Channel.ReadBasic.All', 'ChannelMessage.Read.All',
          'Calendars.Read', 'OnlineMeetings.Read', 'OnlineMeetingTranscript.Read.All',
          'OnlineMeetingRecording.Read.All']


class TeamsError(Exception):
    """Mensaje de estado que no contiene identificadores ni credenciales."""


def token(account, options, interactive=False):
    import msal
    cache = msal.SerializableTokenCache()
    key = 'teams-'+account
    if location(key).exists():
        cache.deserialize(password_for(key))
    client = msal.PublicClientApplication(options['client'],authority='https://login.microsoftonline.com/'+options['tenant'],
                                          token_cache=cache)
    previous = {a['home_account_id'] for a in client.get_accounts()}
    if interactive:
        result = client.acquire_token_interactive(scopes=SCOPES,prompt='select_account')
    else:
        identities = client.get_accounts()
        result = client.acquire_token_silent(SCOPES,account=identities[0]) if identities else None
    if not result or 'access_token' not in result:
        raise TeamsError('Renueva la autorización de Microsoft Teams en el asistente de Windows.')
    if interactive and previous and {a['home_account_id'] for a in client.get_accounts()} != previous:
        raise TeamsError('Para vincular otra identidad, añade una cuenta nueva.')
    if cache.has_state_changed:
        store_password(key,cache.serialize())
    return result['access_token']


def configure(account):
    print('Usa un registro de aplicación de escritorio en Microsoft Entra, con redirección http://localhost.')
    options = {k:str(uuid.UUID(input(prompt).strip())) for k,prompt in
               [('tenant','Id. de directorio (tenant): '),('client','Id. de aplicación (cliente): ')]}
    token(account,options,interactive=True)
    return options


class Graph:
    def __init__(self, bearer):
        self.bearer = bearer

    @contextmanager
    def response(self, path, accept):
        import requests
        url = GRAPH+path if path.startswith('/') else path
        if not url.startswith(GRAPH+'/'):
            raise TeamsError('Microsoft Graph devolvió un enlace de paginación inesperado.')
        for attempt in range(3):
            try:
                r = requests.get(url,headers={'Authorization':'Bearer '+self.bearer,'Accept':accept},
                             timeout=(15,90),stream=True,allow_redirects=False)
            except requests.RequestException as exc:
                raise TeamsError('No se pudo conectar con Microsoft Graph.') from exc
            if r.status_code not in (429,503) or attempt==2:
                break
            delay = int(r.headers.get('Retry-After','5')) if r.headers.get('Retry-After','5').isdigit() else 5
            r.close()
            if delay>120:
                raise TeamsError('Microsoft ha limitado temporalmente la sincronización.')
            time.sleep(max(1,delay))
        with r:
            if r.status_code in (301,302,303,307,308) and accept!='application/json':
                # Signed download URLs need no Graph credential.
                target = r.headers.get('Location','')
                if urlsplit(target).scheme!='https':
                    raise TeamsError('Enlace de descarga no válido.')
                with requests.get(target,timeout=(15,90),stream=True,allow_redirects=False) as content:
                    if content.status_code!=200:
                        raise TeamsError('No se pudo descargar el contenido de Teams.')
                    yield content
            else:
                if r.status_code!=200:
                    raise TeamsError(f'Microsoft Graph respondió HTTP {r.status_code}. Revisa los permisos y el acceso al recurso.')
                yield r

    def pages(self, path):
        while path:
            with self.response(path,'application/json') as response:
                data = response.json()
            yield from data['value']
            path = data.get('@odata.nextLink')

    def content(self, path, recording):
        accept = 'video/mp4' if recording else 'text/vtt'
        with self.response(path,accept) as r:
            if not recording:
                return transcript_text(r.content.decode('utf-8-sig'))
            from transcripcion import TranscriptionError, transcribe
            with TemporaryFile('w+b') as media:
                for chunk in r.iter_content(1024*1024):
                    media.write(chunk)
                media.seek(0)
                try:
                    return transcribe(media,'.m4a','auto')
                except TranscriptionError as exc:
                    raise TeamsError('No se pudo transcribir la grabación dentro del límite del motor local.') from exc


def transcript_text(vtt):
    lines = []
    for block in re.split(r'\n\s*\n',vtt.replace('\r','').strip()):
        cue = block.splitlines()
        timing = next((i for i,line in enumerate(cue) if '-->' in line),None)
        if timing is None:
            continue
        line = ' '.join(cue[timing+1:])
        line = re.sub(r'<v\s+([^>]+)>',r'\1: ',line)
        line = html.unescape(re.sub(r'<[^>]+>','',line)).strip()
        if line:
            lines.append(line)
    return '\n'.join(lines)


def stamp(value):
    return int(datetime.fromisoformat(value.replace('Z','+00:00')).timestamp())


def iso(value):
    return datetime.fromtimestamp(value,timezone.utc).isoformat()


def segment(value):
    return quote(value,safe='')


def message_item(message, thread, title):
    if message.get('deletedDateTime') or message.get('messageType','message')!='message':
        return None
    body = message.get('body') or {}
    text = body.get('content','')
    if body.get('contentType','').lower()=='html':
        parser = MailText()
        parser.feed(text)
        text = ''.join(parser.parts)
    author = ((message.get('from') or {}).get('user') or {}).get('displayName') or 'Participante'
    if text.strip():
        return (thread+'/'+message['id'],thread,title,author,stamp(message['createdDateTime']),text.strip())


def sync(db, account, graph):
    start = int(time.time())
    since = account['since']
    cursor = position(db,account['id'],'graph','v1')
    cutoff = max(since,cursor-300)
    errors = set()

    def accessible(iterable):
        try:
            yield from iterable
        except TeamsError as exc:
            errors.add(str(exc))

    with closing(sqlite3.connect('')) as stage:
        stage.execute('CREATE TABLE batch(k PRIMARY KEY,thread,title,author,sent,body)')
        stage.execute('CREATE TABLE artifacts(marker,kind)')
        def collect(item):
            if item:
                stage.execute('INSERT OR REPLACE INTO batch VALUES(?,?,?,?,?,?)',item)

        for chat in accessible(graph.pages('/me/chats')):
            cid = segment(chat['id'])
            title = ('Chat de reunión' if chat.get('chatType')=='meeting' else 'Chat')+' · '+(chat.get('topic') or 'Teams')
            path = '/chats/'+cid+'/messages?'+urlencode({'$orderby':'lastModifiedDateTime desc','$top':50})
            for msg in accessible(graph.pages(path)):
                if stamp(msg['lastModifiedDateTime'])<cutoff:
                    break
                collect(message_item(msg,'chat/'+cid,title))

        for team in accessible(graph.pages('/me/joinedTeams')):
            prefix = '/teams/'+segment(team['id'])+'/channels'
            for channel in accessible(graph.pages(prefix)):
                path = prefix+'/'+segment(channel['id'])+'/messages'
                title = 'Canal · '+team['displayName']+' / '+channel['displayName']
                for root in accessible(graph.pages(path+'?$expand=replies&$top=50')):
                    thread = path+'/'+segment(root['id'])
                    if stamp(root['lastModifiedDateTime'])>=cutoff:
                        collect(message_item(root,thread,title))
                    for reply in root.get('replies',[]):
                        if stamp(reply['lastModifiedDateTime'])>=cutoff:
                            collect(message_item(reply,thread,title))
                    for reply in accessible(graph.pages(root.get('replies@odata.nextLink'))):
                        if stamp(reply['lastModifiedDateTime'])>=cutoff:
                            collect(message_item(reply,thread,title))

        # Revisit recent meetings: transcripts and recordings can appear after the event.
        calendar = '/me/calendarView?'+urlencode({'startDateTime':iso(max(since,cursor-30*86400)),
            'endDateTime':iso(start+1),'$select':'subject,onlineMeeting,onlineMeetingProvider,isCancelled'})
        seen = set()
        for event in accessible(graph.pages(calendar)):
            join = (event.get('onlineMeeting') or {}).get('joinUrl')
            if not join or join in seen or event.get('isCancelled') or event.get('onlineMeetingProvider')!='teamsForBusiness':
                continue
            seen.add(join)
            lookup = '/me/onlineMeetings?'+urlencode({'$filter':"JoinWebUrl eq '"+join.replace("'","''")+"'"})
            for meeting in accessible(graph.pages(lookup)):
                thread = 'meeting/'+segment(meeting['id'])
                base = '/me/onlineMeetings/'+segment(meeting['id'])
                covered = set()
                for kind in ('transcripts','recordings'):
                    for artifact in accessible(graph.pages(base+'/'+kind)):
                        ts = stamp(artifact['createdDateTime'])
                        link = artifact.get('contentCorrelationId')
                        if ts<since or (kind=='recordings' and link and link in covered):
                            continue
                        k = thread+'/'+(link or kind+'/'+artifact['id'])
                        marker = 'artifact/'+k
                        if position(db,account['id'],marker,kind):
                            if link:
                                covered.add(link)
                            continue
                        path = base+'/'+kind+'/'+segment(artifact['id'])+'/content'
                        try:
                            body = graph.content(path,kind=='recordings')
                        except (TeamsError,RuntimeError,ValueError) as exc:
                            errors.add('No se pudo leer un contenido de reunión: '+type(exc).__name__)
                            continue
                        if body:
                            title = 'Reunión · '+(meeting.get('subject') or event.get('subject') or 'Teams')
                            collect((k,thread,title,'Reunión de Teams',ts,body))
                            stage.execute('INSERT INTO artifacts VALUES(?,?)',(marker,kind))
                            if link:
                                covered.add(link)
        with db:
            for item in stage.execute('SELECT * FROM batch ORDER BY sent,k'):
                save(db,account,item)
            for marker,kind in stage.execute('SELECT * FROM artifacts'):
                advance(db,account['id'],marker,kind,1)
            if not errors:
                advance(db,account['id'],'graph','v1',start)
    if errors:
        raise TeamsError('Sincronización parcial. '+' '.join(sorted(errors)))
