"""Ámbitos, estados y revisión puntual del archivo que ya se ha recogido."""
import json
import re
import secrets
import time
from contextlib import closing

from flask import abort, redirect, render_template, request, url_for
from inteligencia import generate, object_schema

AREAS = ('Sin clasificar', 'Personal', 'Laboral')
STATES = ('Pendiente', 'Cerrada')


def migrate(db):
    columns = {r[1] for r in db.execute('PRAGMA table_info(tasks)')}
    for name, spec in [('area', "TEXT NOT NULL DEFAULT 'Sin clasificar'"),
                       ('state', "TEXT NOT NULL DEFAULT 'Pendiente'"), ('decision', 'INTEGER NOT NULL DEFAULT 0')]:
        if name not in columns:
            db.execute(f'ALTER TABLE tasks ADD COLUMN {name} {spec}')
    legacy="state" not in columns
    db.executescript("""
        CREATE TABLE IF NOT EXISTS account_areas(account TEXT PRIMARY KEY, area TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS task_changes(id INTEGER PRIMARY KEY, task INTEGER NOT NULL,
            stamp INTEGER NOT NULL, area TEXT, state TEXT, reason TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS chat_requests(id INTEGER PRIMARY KEY, nonce TEXT UNIQUE NOT NULL,
            mode TEXT NOT NULL, question TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Pendiente',
            result TEXT NOT NULL DEFAULT '', links TEXT NOT NULL DEFAULT '[]');
        UPDATE chat_requests SET status='Pendiente' WHERE status='En curso';
    """)
    if legacy:
        db.execute("""UPDATE tasks SET state='Cerrada',decision=coalesce((
            SELECT max(m.sent) FROM evidence e LEFT JOIN messages m USING(digest)
            WHERE e.task=tasks.id AND e.kind='finalización comunicada'),0)
            WHERE EXISTS(SELECT 1 FROM evidence e WHERE e.task=tasks.id AND e.kind='finalización comunicada')
            AND NOT EXISTS(SELECT 1 FROM evidence e WHERE e.task=tasks.id AND e.kind='avance')""")


def classify(title, quote):
    result = generate('Clasifica el encargo. Personal para vida privada o familiar, Laboral para actividad profesional. '
                      'Si el contexto es insuficiente devuelve Sin clasificar.',
                      {'encargo':title,'cita':quote},object_schema(area={'type':'string','enum':list(AREAS)}))
    return result['area']


def change(db, task, area, state, stamp, reason):
    row = db.execute('SELECT area,state,decision FROM tasks WHERE id=?',(task,)).fetchone()
    if row is None or stamp < row[2] or (area,state)==tuple(row[:2]):
        return
    db.execute('UPDATE tasks SET area=?,state=?,decision=? WHERE id=?',(area,state,stamp,task))
    db.execute('INSERT INTO task_changes(task,stamp,area,state,reason) VALUES(?,?,?,?,?)',
               (task,stamp,area,state,reason))


def register(app,connect,database):
    @app.post('/tareas/<int:identifier>/ficha')
    def edit_card(identifier):
        area,state = request.form.get('area'),request.form.get('state')
        if area not in AREAS or state not in STATES: abort(400)
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            current=db.execute('SELECT decision FROM tasks WHERE id=?',(identifier,)).fetchone()
            if current is None: abort(404)
            if str(current[0])!=request.form.get('previous'): abort(409)
            change(db,identifier,area,state,max(int(time.time()),current[0]+1),'Edición manual')
        return redirect(url_for('task_list',_anchor=f'tarea-{identifier}'),303)

    @app.post('/cuentas/ambito')
    def account_area():
        account=request.form.get('account','')
        area=request.form.get('area')
        if area not in AREAS:abort(400)
        with closing(connect()) as db,db:
            if not db.execute("SELECT 1 FROM channels WHERE id=?",(account,)).fetchone():abort(404)
            db.execute("INSERT OR REPLACE INTO account_areas VALUES(?,?)",(account,area))
        return redirect(url_for('messages'),303)

    @app.context_processor
    def account_options():
        if request.endpoint!='messages':return {}
        with closing(connect()) as db:
            return {'scopes':db.execute("SELECT c.id,c.label,a.area FROM channels c LEFT JOIN account_areas a ON a.account=c.id").fetchall()}

    @app.route('/chat',methods=['GET','POST'])
    def chat():
        with closing(connect()) as db,db:
            if request.method=='POST':
                nonce=request.form.get('nonce','')
                mode=request.form.get('mode','pregunta')
                q=request.form.get('question','').strip()
                if not re.fullmatch('[a-f0-9]{32}',nonce) or mode not in ('pregunta','corta','hora','integral'): abort(400)
                if mode=='pregunta':
                    command=q.casefold().strip(' .!')
                    commands={'lanza la de 5 minutos una sola vez':'corta','revisión de cinco minutos':'corta',
                              'lanza la de una hora':'hora','revisión integral':'integral','lanza la revisión integral':'integral'}
                    mode=commands.get(command,mode)
                if mode=='pregunta' and (not q or len(q)>500): abort(400)
                db.execute('INSERT OR IGNORE INTO chat_requests(nonce,mode,question) VALUES(?,?,?)',
                           (nonce,mode,q or {'corta':'Revisión de cinco minutos','hora':'Revisión de una hora',
                                            'integral':'Revisión integral'}.get(mode,'')))
                return redirect(url_for('chat'),303)
            rows=[dict(r) for r in db.execute('SELECT * FROM chat_requests ORDER BY id DESC LIMIT 100')]
        for r in rows:r['links']=json.loads(r['links'])
        return render_template('chat.html',rows=rows,nonce=secrets.token_hex(16))


def run_request(connect,database,analyze_next,review_note,refresh):
    with closing(connect()) as db,db:
        row=db.execute("SELECT * FROM chat_requests WHERE status='Pendiente' ORDER BY id LIMIT 1").fetchone()
        if row is None:return False
        db.execute("UPDATE chat_requests SET status='En curso' WHERE id=?",(row['id'],))
    mode=row['mode']
    links=[]
    try:
        if mode=='pregunta':
            from semantica import search
            from inteligencia import answer_question
            with closing(connect()) as db:
                previous=db.execute("SELECT question,result FROM chat_requests WHERE id<? AND mode='pregunta' AND status='Terminada' ORDER BY id DESC LIMIT 1",(row['id'],)).fetchone()
            query=row['question']
            if previous:
                query=generate('Reformula la pregunta actual para que se entienda sola. Conserva su intención.',
                               {'anterior':previous[0],'respuesta':previous[1][:500],'actual':query},
                               object_schema(pregunta={'type':'string'}))['pregunta'][:500] or query
            answers=[]
            for _,source,title,chunk,channel in search(database,query)[:4]:
                findings=answer_question(chunk,query)
                if findings:
                    answers.extend(f'{a} «{c}»' for a,c in findings)
                    path='/tareas#tarea-'+source[5:] if channel=='Tarea' else ('/grabaciones/' if channel=='Grabación' else '/mensajes/')+source
                    if source.startswith('turn/'):
                        path='/grabaciones/'+source.split('/')[1]+'/voces'
                    links.append((title,path))
            result='\n'.join(answers) or 'El dato no consta en los fragmentos recuperados.'
        else:
            deadline=time.monotonic()+{'corta':300,'hora':3600,'integral':86400}[mode]
            complete=refresh(deadline)
            with closing(connect()) as db,db:
                db.execute("DELETE FROM analyses WHERE error<>''")
                db.execute("UPDATE task_notes SET error=NULL WHERE review IS NULL")
            while time.monotonic()<deadline and (review_note() or analyze_next()):pass
            with closing(connect()) as db:
                counts=db.execute('SELECT area,state,count(*) FROM tasks GROUP BY area,state ORDER BY area,state').fetchall()
                totals=db.execute("""SELECT r.channel,count(*),sum(CASE WHEN a.error='' AND a.source=r.transcript THEN 1 ELSE 0 END)
                    FROM analysis_sources r LEFT JOIN analyses a USING(digest) GROUP BY r.channel""").fetchall()
                accounts=db.execute("SELECT label,error FROM channels WHERE enabled=1 AND coalesce(error,'')<>''").fetchall()
                pending=db.execute("SELECT id,title FROM tasks WHERE state='Pendiente' ORDER BY id").fetchall()
            result='Fuentes del archivo local:\n'+'\n'.join(f'{c}: {n} de {t} analizadas' for c,t,n in totals)
            result+='\nFichas:\n'+'\n'.join(f'{a} · {s}: {n}' for a,s,n in counts)
            if not complete:result+='\nAlgunas fuentes seguían en curso al finalizar el plazo.'
            with closing(connect()) as db:
                problem=db.execute("SELECT error FROM flow_settings WHERE id=1").fetchone()
            if problem and problem[0]:result+='\n'+problem[0]
            result+=''.join(f'\nIncidencia de sincronización: {a}.' for a,_ in accounts)
            links=[(t,'/tareas#tarea-'+str(i)) for i,t in pending]
        status='Terminada'
    except Exception:
        import logging
        logging.exception('Revisión del chat')
        result,status='No se pudo completar la petición. Puedes volver a solicitarla.','Error'
    with closing(connect()) as db,db:
        db.execute('UPDATE chat_requests SET status=?,result=?,links=? WHERE id=?',
                   (status,result,json.dumps(links),row['id']))
    return True
