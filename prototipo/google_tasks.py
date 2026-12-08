"""Publicación explícita de una ficha, con vista previa y lectura de confirmación."""
import argparse
import base64
import hashlib
import json
import os
import secrets
import sqlite3
import time
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from credencial import store_password,password_for

TOKEN_URL='https://oauth2.googleapis.com/token'
ROOT='https://tasks.googleapis.com/tasks/v1/'
SCOPE='https://www.googleapis.com/auth/tasks'


def exchange(fields):
    with urlopen(TOKEN_URL,urlencode(fields).encode(),timeout=30) as reply:
        return json.load(reply)


def authorize(file,key='google-tasks',scope=SCOPE):
    client=json.loads(file.read_text('utf-8'))['installed']
    verifier=secrets.token_urlsafe(64)
    state=secrets.token_urlsafe(24)
    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            params=parse_qs(urlsplit(self.path).query)
            if params.get('state')!=[state]:
                self.send_error(400)
                return
            self.server.result=params
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'Puedes volver a Segunda Memoria.')
    with HTTPServer(('127.0.0.1',0),Callback) as server:
        redirect=f'http://127.0.0.1:{server.server_port}/'
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        address='https://accounts.google.com/o/oauth2/v2/auth?'+urlencode(dict(client_id=client['client_id'],
            response_type='code',scope=scope,redirect_uri=redirect,state=state,code_challenge=challenge,
            code_challenge_method='S256',access_type='offline',prompt='consent'))
        webbrowser.open(address)
        server.timeout=2
        deadline=time.monotonic()+180
        while not hasattr(server,'result') and time.monotonic()<deadline:server.handle_request()
        if not hasattr(server,'result') or 'code' not in server.result:raise ValueError('Autorización incompleta')
    settings={k:client[k] for k in ('client_id','client_secret')}
    reply=exchange(settings|dict(grant_type='authorization_code',code=server.result['code'][0],
                                  redirect_uri=redirect,code_verifier=verifier))
    store_password(key,json.dumps(settings|{'refresh_token':reply['refresh_token']}))


def service(key='google-tasks',root=ROOT):
    config=json.loads(password_for(key))
    bearer=exchange(config|{'grant_type':'refresh_token'})['access_token']
    def api(path,method='GET',body=None):
        data=json.dumps(body).encode() if body is not None else None
        req=Request(root+path,data=data,method=method,headers={'Authorization':'Bearer '+bearer,'Content-Type':'application/json'})
        with urlopen(req,timeout=30) as reply:return json.load(reply)
    return api


def pages(api,path,field="items"):
    token=''
    while True:
        reply=api(path+('&pageToken='+quote(token,safe='') if token else ''))
        yield from reply.get(field,[])
        token=reply.get('nextPageToken')
        if not token:return


def publish(db,api,task,list_id,apply):
    row=db.execute('SELECT title,state FROM tasks WHERE id=?',(task,)).fetchone()
    if not row:raise ValueError('Ficha desconocida')
    db.execute('CREATE TABLE IF NOT EXISTS google_keys(task INTEGER PRIMARY KEY, ref TEXT UNIQUE)')
    with db:
        db.execute('INSERT OR IGNORE INTO google_keys VALUES(?,?)',(task,secrets.token_hex(16)))
    marker='[SeMem '+db.execute('SELECT ref FROM google_keys WHERE task=?',(task,)).fetchone()[0]+']'
    lists=list(pages(api,'users/@me/lists?maxResults=100'))
    if list_id not in {x['id'] for x in lists}:raise ValueError('Lista desconocida')
    matches=[]
    ambiguous=False
    for entry in lists:
        path='lists/'+quote(entry['id'],safe='')+'/tasks'
        for item in pages(api,path+'?maxResults=100&showCompleted=true&showHidden=true'):
            if marker in item.get('notes',''):matches.append((path,item))
            elif item.get('title','').casefold()==row[0].casefold():ambiguous=True
    if len(matches)>1 or (not matches and ambiguous):
        raise ValueError('Coincidencia ambigua en Google Tasks. Revisa las fichas antes de publicar.')
    status='completed' if row[1]=='Cerrada' else 'needsAction'
    body={'title':row[0],'status':status}
    action='Actualizar' if matches else 'Crear'
    print(action,row[0],status)
    if not apply:return
    if matches:
        path,item=matches[0]
        if path!='lists/'+quote(list_id,safe='')+'/tasks':raise ValueError('La ficha pertenece a otra lista.')
        endpoint=path+'/'+quote(item['id'],safe='')
        api(endpoint,'PATCH',body)
    else:
        path='lists/'+quote(list_id,safe='')+'/tasks'
        item=api(path,'POST',body|{'notes':marker})
        endpoint=path+'/'+quote(item['id'],safe='')
    actual=api(endpoint)
    if actual['status']!=status or actual['title']!=row[0] or marker not in actual.get('notes',''):
        raise ValueError('Google Tasks no confirmó el resultado.')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--autorizar',type=Path)
    parser.add_argument('--listas',action='store_true')
    parser.add_argument('--ficha',type=int)
    parser.add_argument('--lista')
    parser.add_argument('--aplicar',action='store_true')
    args=parser.parse_args()
    if args.autorizar:authorize(args.autorizar)
    elif args.listas:
        for item in pages(service(),'users/@me/lists?maxResults=100'):print(item['id'],item['title'])
    elif args.ficha and args.lista:
        from plataforma import config_path,lock
        directory=Path(json.loads(config_path().read_text('utf-8'))['data_dir'])
        with (directory/'google-tasks.lock').open('a+b') as handle,closing(sqlite3.connect(directory/'archivo.sqlite3',timeout=30)) as db:
            lock(handle)
            publish(db,service(),args.ficha,args.lista,args.aplicar)
    else:parser.error('Indica --autorizar, --listas o --ficha y --lista.')
