"""Prueba Windows del instalador con Microsoft Graph ficticio y modelos reales."""
import ctypes
import os
import sqlite3
import subprocess
import sys
import time
import zipfile
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit


def ingest(database, audio):
    import msal
    from unittest.mock import patch
    from teams import GRAPH, Graph, TeamsError, iso, sync
    from canales import position
    base = int(time.time())-90

    def msg(key, body, offset, author):
        return dict(id=key,body={'contentType':'html','content':'<p>'+body+'</p>'},
                    createdDateTime=iso(base+offset),lastModifiedDateTime=iso(base+offset),
                    **{'from':{'user':{'displayName':author}}})

    chat = msg('1','Clara enviará por correo el presupuesto de 120 euros.',1,'Clara')
    root = msg('1','Clara ya ha enviado por correo el presupuesto de 120 euros.',2,'Clara')
    reply = msg('2','Leo preparará los planos del almacén.',3,'Leo')
    root['replies@odata.nextLink'] = GRAPH+'/next-replies'
    event = {'subject':'Revisión de planos','onlineMeeting':{'joinUrl':'https://example.invalid/reunion'},
             'onlineMeetingProvider':'teamsForBusiness'}
    vtt = b'WEBVTT\n\n1\n00:00:01.000 --> 00:00:05.000\n<v Leo>Leo ya ha preparado los planos del almac\xc3\xa9n.</v>\n'
    pages = {
        '/me/chats': {'value':[],'@odata.nextLink':GRAPH+'/next-chat'},
        '/next-chat':{'value':[{'id':'chat','topic':'Compras'}]},
        '/chats/chat/messages':{'value':[chat]},
        '/me/joinedTeams':{'value':[{'id':'team','displayName':'Demo'}]},
        '/teams/team/channels':{'value':[{'id':'channel','displayName':'Taller'}]},
        '/teams/team/channels/channel/messages':{'value':[root]},
        '/next-replies':{'value':[reply]},
        '/me/calendarView':{'value':[event,event]},
        '/me/onlineMeetings':{'value':[{'id':'meet','subject':'Planos'}]},
        '/me/onlineMeetings/meet/transcripts':{'value':[{'id':'v','createdDateTime':iso(base+4),'contentCorrelationId':'one'}]},
        '/me/onlineMeetings/meet/recordings':{'value':[{'id':'r','createdDateTime':iso(base+4),'contentCorrelationId':'one'}]},
    }
    class Response:
        def __init__(self,status,body):
            self.status_code,self.body = status,body
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def json(self):return self.body
        @property
        def content(self):return self.body
        def iter_content(self,size):yield self.body

    downloads = []
    def get(url,**kwargs):
        assert url.startswith(GRAPH+'/')
        assert kwargs['headers']['Authorization']=='Bearer ficticio'
        path = urlsplit(url).path.removeprefix('/v1.0')
        if path.endswith('/content'):
            downloads.append(path)
            if path.endswith('/transcripts/v/content'):return Response(200,vtt)
            assert path.endswith('/recordings/solo/content')
            return Response(200,Path(audio).read_bytes())
        return Response(200,pages[path])

    with closing(sqlite3.connect(database)) as db, patch('requests.get',side_effect=get):
        db.row_factory = sqlite3.Row
        with db:
            db.execute("INSERT INTO channels(id,kind,label,options,since,enabled) VALUES('teams-test','Teams','Equipo ficticio','{}',?,0)",(base-1,))
        account = db.execute("SELECT * FROM channels WHERE id='teams-test'").fetchone()
        graph = Graph('ficticio')
        sync(db,account,graph)
        sync(db,account,graph)
        assert len(downloads)==1
        assert db.execute('SELECT COUNT(*) FROM messages').fetchone()[0]==4
        # A partial page failure must not discard a watermark or prevent a later retry.
        before = position(db,account['id'],'graph','v1')
        pages['/me/chats']['@odata.nextLink']='https://example.invalid/blocked'
        try:
            sync(db,account,graph)
        except TeamsError:
            pass
        else:
            raise AssertionError('Se aceptó una URL ajena a Graph')
        assert position(db,account['id'],'graph','v1')==before
        pages['/me/chats']['@odata.nextLink']=GRAPH+'/next-chat'
        pages['/me/onlineMeetings/meet/recordings']['value'].append(dict(id='solo',createdDateTime=iso(base+5),contentCorrelationId='dos'))
        sync(db,account,graph)
        assert len(downloads)==2
        assert 'presupuesto' in db.execute("SELECT transcript FROM messages WHERE sent=?",(base+5,)).fetchone()[0].lower()


def verify():
    from playwright.sync_api import sync_playwright
    from verificar import install_package, make_m4a, read_shortcut, start_application, stop_application
    from verificar_flujo import wait_for_rows
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    archive=Path(__file__).resolve().parents[1]/'dist/SeMem_Pub-0.10.0-Windows-x64.zip'
    with TemporaryDirectory(prefix='SeMem Teams ') as tmp:
        root=Path(tmp)
        env=os.environ|{'LOCALAPPDATA':str(root/'Local'),'APPDATA':str(root/'Roaming')}
        pkg=root/'Paquete'
        with zipfile.ZipFile(archive) as z:z.extractall(pkg)
        install_package(pkg,env,False)
        menu=root/'Roaming/Microsoft/Windows/Start Menu/Programs'
        link=read_shortcut(menu/'Segunda Memoria (prototipo).lnk',env)
        proc,url=start_application(link,env)
        try:
            db=root/'Local/SeMem_Pub/Datos/archivo.sqlite3'
            audio=make_m4a(pkg,root,env)
            subprocess.run([link['target'],'-X','utf8',__file__,'--fixture',db,audio],cwd=link['directory'],env=env,check=True)
            wait_for_rows(db,"SELECT a.digest FROM analyses a JOIN messages m USING(digest) WHERE summary<>''",5,timeout=420)
            with closing(sqlite3.connect(db)) as conn:
                rows=conn.execute("SELECT m.title,m.transcript,e.task,e.kind FROM messages m JOIN evidence e USING(digest) ORDER BY m.sent").fetchall()
                budget={t for title,body,t,k in rows if title.startswith('Chat') and k=='compromiso'}
                plans={t for title,body,t,k in rows if title.startswith('Canal') and 'planos' in body and k=='compromiso'}
                assert len(budget)==len(plans)==1 and budget!=plans,rows
                assert any(t in budget and title.startswith('Canal') and k=='finalización comunicada' for title,b,t,k in rows),rows
                assert any(t in plans and title.startswith('Reunión') and k=='finalización comunicada' for title,b,t,k in rows),rows
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                page=browser.new_page();page.goto(url+'tareas')
                for label in ('Chat','Canal','Reunión'):
                    page.get_by_role('link',name='Teams · Equipo ficticio · '+label,exact=False).first.click()
                    assert page.locator('article blockquote').is_visible()
                    page.go_back()
                card=page.locator('article').first
                card.locator('textarea').fill('Revisar el plazo el viernes.')
                card.get_by_role('button',name='Guardar nota').click()
                wait_for_rows(db,"SELECT id FROM task_notes WHERE review IS NOT NULL AND review<>''",1)
                page.reload()
                assert card.locator('textarea').input_value()=='Revisar el plazo el viernes.'
                card.get_by_role('button',name='Guardar nota').click()
                with closing(sqlite3.connect(db)) as conn:
                    assert conn.execute('SELECT COUNT(*) FROM task_notes').fetchone()==(1,)
                browser.close()
            print('OK · Teams: chat crea, canal actualiza, respuesta crea otra tarea, reunión la actualiza. VTT, MP4, paginación, deduplicación, error parcial y citas en la web.')
        finally:
            stop_application(proc)


if __name__=='__main__':
    if len(sys.argv)>1:ingest(sys.argv[2],sys.argv[3])
    else:verify()
