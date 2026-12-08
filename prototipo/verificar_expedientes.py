"""Aceptación de fichas, aclaraciones, conversaciones y fuentes ficticias."""
import hashlib
import json
import os
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch


def verify(root):
    root.mkdir(exist_ok=True,parents=True)
    os.environ.update(LOCALAPPDATA=str(root/'perfil'),APPDATA=str(root/'roaming'),XDG_CONFIG_HOME=str(root/'config'))
    from app import create_app
    from notas import due
    from revision_externa import review
    from novedades_publicas import observe
    app=create_app(root,{'offer_sample':False})
    client=app.test_client()
    origin='http://127.0.0.1'
    def post(path,**values):
        r=client.post(path,base_url=origin,data={'token':app.config['CSRF_TOKEN'],**values})
        assert r.status_code in (200,303),(path,r.status_code)
        return r
    def get(path):
        r=client.get(path,base_url=origin)
        assert r.status_code==200,(path,r.status_code)
        return r.get_data(as_text=True)
    def connect():
        db=sqlite3.connect(root/'archivo.sqlite3',timeout=30)
        db.row_factory=sqlite3.Row
        return db
    def sql(statement,args=()):
        with closing(connect()) as db,db:return [tuple(x) for x in db.execute(statement,args)]
    def wait(statement,args=()):
        deadline=time.monotonic()+240
        while time.monotonic()<deadline:
            result=sql(statement,args)
            if result:return result
            time.sleep(.5)
        raise AssertionError(statement)
    post('/fichas/crear',title='Obra de muestra',context='Referencia XZ-9400',area='Laboral',steps='Enviar el presupuesto\nEntregar los planos')
    card,budget,plans=[x[0] for x in sql('SELECT id FROM tasks ORDER BY id')]
    def message(key,text):
        sql("INSERT INTO messages VALUES(?,'Correo','demo','h','Seguimiento','Clara',unixepoch(),?)",(key,text))
        wait("SELECT 1 FROM analyses WHERE digest=? AND error=''",(key,))
    message('m1','Ya envié el presupuesto, pero todavía faltan los planos.')
    assert sql('SELECT state FROM tasks WHERE id IN (?,?,?) ORDER BY id',(card,budget,plans))==[('Pendiente',),('Cerrada',),('Pendiente',)]
    assert sql('SELECT count(*) FROM tasks')==[(3,)]
    message('m1b','Clara ya ha enviado el presupuesto definitivo.')
    assert sql("SELECT task,kind FROM evidence WHERE digest='m1b'")==[(budget,'finalización comunicada')]
    assert sql('SELECT count(*) FROM tasks')==[(3,)]
    post('/fichas/crear',title='Obra de ejemplo',area='Laboral',steps='Entregar los planos')
    message('m2','Ya he enviado los planos.')
    key=wait("SELECT id FROM decisions WHERE digest='m2' AND answer IS NULL")[0][0]
    assert '¿A qué ficha' in get('/tareas') and sql("SELECT count(*) FROM tasks WHERE title='Entregar los planos'")==[(2,)]
    for _ in range(2):post(f'/dudas/{key}',action='vincular',task=plans)
    assert sql('SELECT state FROM tasks WHERE id=?',(card,))==[('Cerrada',)]
    assert sql("SELECT count(*) FROM evidence WHERE digest='m2'")==[(1,)]
    assert 'Referencia XZ-9400' in get('/buscar/literal?q=XZ-9400')
    post(f'/tareas/{card}/ficha',state='Postpuesta',area='Laboral',review_day='2032-05-04',jira='DEMO-13',previous=sql('SELECT decision FROM tasks WHERE id=?',(card,))[0][0])
    assert '2032-05-04' in get('/tareas?state=Postpuesta')
    post(f'/tareas/{card}/nota',previous=0,note='Recuérdame mañana a las 19:00 que revise los planos.')
    assert sql('SELECT count(*) FROM reminders WHERE task=?',(card,))==[(1,)]
    ts=due('Avísame el segundo día laborable de 2027',datetime(2026,12,8),{'2027-01-01'})
    assert datetime.fromtimestamp(ts)==datetime(2027,1,5,9)
    post('/chat/hilos',title='Obra independiente')
    hid=sql("SELECT id FROM threads WHERE title='Obra independiente'")[0][0]
    post('/chat',thread=hid,nonce='0'*32,mode='plan',question='Revisar el proyecto de muestra')
    key=sql("SELECT id FROM chat_requests WHERE nonce=?",('0'*32,))[0][0]
    assert 'Revisar el proyecto de muestra' not in get('/chat?thread=1')
    assert 'Por confirmar' in get('/chat?thread='+str(hid))
    with patch('revision_externa.location',return_value=Path(__file__)),patch('revision_externa.fetch_jira',return_value=[('DEMO-13','Prueba','En curso','')]),patch('revision_externa.fetch_calendar',return_value=[('demo','Reunión','2032','')]),patch('revision_externa.fetch_tasks',return_value=[('demo','Planos','completed','')]):
        post(f'/chat/confirmar/{key}')
        result=wait("SELECT result FROM chat_requests WHERE id=? AND status='Terminada'",(key,))[0][0]
        assert all(w in result for w in ['Jira · 1','Google Calendar · 1','Google Tasks · 1','completed'])
    assert 'Prueba · En curso' in get('/tareas')
    # Historical audio with verified turn and independent recording date.
    sql("INSERT INTO recordings(digest,title,wav,transcript,summary,status,captured) VALUES('audio','Llamada de muestra',X'00','Referencia XZ-9400','','prepared',123)")
    sql("INSERT INTO voice_turns VALUES('audio',1,12,15,'Referencia XZ-9400',NULL)")
    sql("INSERT INTO voice_turns VALUES('audio',2,16,19,'Gracias',NULL)")
    sql("INSERT INTO voice_names VALUES('audio',2,'Mi voz')")
    post('/grabaciones/audio/contacto',owner='Mi voz',contact='Contacto ficticio')
    assert sql("SELECT name FROM effective_voices WHERE digest='audio' AND speaker=1")==[('Contacto ficticio',)]
    with closing(connect()) as db,db:
        from expedientes import record,stamp_for
        assert stamp_for(db,'audio')==123
        record(db,'audio','Referencia XZ-9400','avance','Obra','Laboral',[],card,'Actualizada')
        db.execute('UPDATE public_watch SET enabled=1')
        observe(db,'a'*40);observe(db,'b'*40);observe(db,'b'*40)
        assert db.execute("SELECT COUNT(*) FROM mobile_events WHERE digest LIKE 'release-%'").fetchone()[0]==1
    assert 'audio#t=12' in get('/grabaciones/audio')
    assert 'audio#t=12' in get('/buscar/literal?q=XZ-9400')
    post('/fichas/crear',title='Ficha auxiliar',area='Laboral',steps='Paso transferido')
    aux=sql("SELECT id FROM tasks WHERE title='Ficha auxiliar'")[0][0]
    post(f'/tareas/{aux}/nota',previous=0,note='Fusiona la ficha con la obra de muestra.')
    plan=sql('SELECT note FROM note_plans WHERE task=?',(aux,))[0][0]
    post(f'/notas/{plan}/confirmar',target=card)
    assert sql("SELECT parent FROM tasks WHERE title='Paso transferido'")==[(card,)]
    assert sql('SELECT parent FROM tasks WHERE id=?',(aux,))==[(card,)]
    print('OK: cierre parcial, duda y respuesta idempotente, archivo literal, fecha y minuto, hilos y planes, revisión externa, recordatorio, postpuestas y atribución.')


if __name__=='__main__':verify(Path(sys.argv[1]))
