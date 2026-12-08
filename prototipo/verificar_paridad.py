"""Aceptación con cuentas, mensajes, audio y Google Tasks ficticios. Ejecutar con el runtime instalado."""
import io
import os
import sqlite3
import sys
import time
import wave
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import create_app
from google_tasks import publish
from transcripcion import transcribe


def verify(root):
    app=create_app(root,{'offer_sample':False})
    http=app.test_client()
    origin='http://127.0.0.1'
    def post(path,**values):
        return http.post(path,base_url=origin,data={'token':app.config['CSRF_TOKEN'],**values})
    def page(path):
        response=http.get(path,base_url=origin)
        assert response.status_code==200,(path,response.status_code)
        return response.get_data(as_text=True)
    file=root/'archivo.sqlite3'
    def read(sql,args=()):
        with closing(sqlite3.connect(file,timeout=30)) as db:return db.execute(sql,args).fetchall()
    def wait(sql,args=()):
        end=time.monotonic()+300
        while time.monotonic()<end:
            rows=read(sql,args)
            if rows:return rows
            time.sleep(.5)
        raise AssertionError(sql)
    def insert(sql,args):
        with closing(sqlite3.connect(file,timeout=30)) as db,db:db.execute(sql,args)
    def add(digest,account,text,stamp):
        insert("INSERT INTO messages VALUES(?,'Correo',?,'h','Asunto de muestra','Clara',?,?)",(digest,account,stamp,text))
    now=int(time.time())
    for account,area in [('buzon1','Personal'),('buzon2','Laboral')]:
        insert("INSERT INTO channels(id,kind,label,options,since,enabled) VALUES(?,'Correo',?,'{}',0,0)",(account,account))
        assert post('/cuentas/ambito',account=account,area=area).status_code==303
    sentence='Clara enviará por correo el presupuesto de 120 euros.'
    add('a','buzon1',sentence,now-300)
    task=wait("SELECT id FROM tasks WHERE area='Personal'")[0][0]
    add('b','buzon2',sentence,now-300)
    other=wait("SELECT id FROM tasks WHERE area='Laboral'")[0][0]
    assert task!=other
    add('c','buzon1','Clara ya ha enviado por correo el presupuesto de 120 euros.',now-200)
    wait("SELECT id FROM tasks WHERE id=? AND state='Cerrada'",(task,))
    assert post(f'/tareas/{task}/ficha',area='Personal',state='Pendiente',previous=str(now-200)).status_code==303
    add('d','buzon1','Clara ya ha enviado por correo el presupuesto de 120 euros.',now-150)
    wait("SELECT digest FROM analyses WHERE digest='d' AND error=''")
    assert read('SELECT state FROM tasks WHERE id=?',(task,))==[('Pendiente',)]
    assert f'id="tarea-{other}"' not in page('/tareas?area=Personal')
    assert post('/chat',mode='corta',nonce='a'*32).status_code==303
    assert post('/chat',mode='corta',nonce='a'*32).status_code==303
    wait("SELECT id FROM chat_requests WHERE status='Terminada'")
    assert read('SELECT count(*) FROM chat_requests')==[(1,)]
    assert 'Personal · Pendiente' in page('/chat')
    assert 'Fuentes del archivo local' in page('/chat')
    assert post('/chat',mode='pregunta',nonce='b'*32,question='¿De cuánto es el presupuesto?').status_code==303
    found=wait("SELECT result,links FROM chat_requests WHERE nonce=? AND status='Terminada'",('b'*32,))[0]
    assert '120' in found[0] and '/mensajes/' in found[1],found
    assert post(f'/tareas/{task}/nota',note='Confirmar el presupuesto con Clara mañana.',previous='0').status_code==303
    wait("SELECT id FROM chat_requests WHERE nonce LIKE 'nota-%' AND status='Terminada'")
    import urllib.parse
    params=urllib.parse.urlencode(dict(q='coste del presupuesto',person='Clara',channel='Correo'))
    assert '/mensajes/' in page('/buscar?'+params)
    assert '/mensajes/' not in page('/buscar?'+params+'&since=2099-01-01')
    for negative in ['Migración de las ballenas azules en invierno','Fotosíntesis de los helechos tropicales']:
        assert 'No se han encontrado' in page('/buscar?'+urllib.parse.urlencode({'q':negative}))
    print('Ámbitos independientes, cierre con evidencia, decisión posterior protegida, filtros y revisión única.',flush=True)
    from avisos import fingerprint
    insert('INSERT INTO mobile_clients(token,created) VALUES(?,?)',(fingerprint('solo-prueba'),now))
    assert http.post('/api/movil/subida',base_url=origin).status_code==401
    assert http.post('/api/movil/subida',base_url=origin,headers={'Authorization':'Bearer solo-prueba'}).status_code==202
    # Crash after one completed chunk; repeat and verify that the first chunk is reused.
    audio=io.BytesIO()
    with wave.open(audio,'wb') as out:
        out.setparams((1,2,16000,0,'NONE','not compressed'))
        out.writeframes(bytes(181*16000*2))
    with patch('transcripcion.infer',side_effect=['primero',RuntimeError('interrupción ficticia')]):
        try:transcribe(audio.getvalue(),'.wav','es',(file,'audio-ficticio'))
        except RuntimeError:pass
    with patch('transcripcion.infer',return_value='segundo') as engine:
        assert transcribe(audio.getvalue(),'.wav','es',(file,'audio-ficticio'))=='primero\nsegundo'
        assert engine.call_count==1
    items=[]
    def api(path,method='GET',body=None):
        if path.startswith('users/'):return {'items':[{'id':'lista','title':'Lista ficticia'}]}
        if method=='POST':
            items.append(body|{'id':'t1'})
            return items[0]
        if method=='PATCH':items[0].update(body)
        if path.endswith('/t1'):return items[0]
        return {'items':items}
    with closing(sqlite3.connect(file)) as db:
        publish(db,api,task,'lista',False)
        assert not items
        publish(db,api,task,'lista',True)
        publish(db,api,task,'lista',True)
        assert len(items)==1
    print('Aviso autenticado, reanudación tras interrupción y Google Tasks con lectura de confirmación.',flush=True)


if __name__=='__main__':
    # App workers live for the lifetime of the test process. Caller owns the temporary directory.
    verify(Path(sys.argv[1]))
