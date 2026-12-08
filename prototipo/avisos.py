"""Emparejamiento, fuente de avisos y recordatorios asociados a una tarea."""
import hashlib
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from flask import abort, redirect, render_template, request, url_for


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


def register(app,database,wake):
    def connect():
        db=sqlite3.connect(database,timeout=30)
        db.row_factory=sqlite3.Row
        return db
    with closing(connect()) as db,db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS mobile_pair(code TEXT PRIMARY KEY, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS mobile_clients(id INTEGER PRIMARY KEY, token TEXT UNIQUE, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS mobile_events(id INTEGER PRIMARY KEY AUTOINCREMENT,digest TEXT NOT NULL,
            summary TEXT NOT NULL,UNIQUE(digest,summary));
        CREATE TRIGGER IF NOT EXISTS notify_analysis AFTER INSERT ON analyses WHEN NEW.summary<>'' AND NEW.error=''
            BEGIN INSERT INTO mobile_events(digest,summary) VALUES(NEW.digest,NEW.summary)
            ON CONFLICT(digest,summary) DO NOTHING; END;
        CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT,task INTEGER NOT NULL,
            due INTEGER NOT NULL, UNIQUE(task,due));
        """)
    @app.route('/movil/avisos',methods=['GET','POST'])
    def mobile_settings():
        code=None
        with closing(connect()) as db,db:
            if request.method=='POST':
                if request.form.get('remove'):
                    db.execute('DELETE FROM mobile_clients WHERE id=?',(request.form['remove'],))
                else:
                    code=secrets.token_urlsafe(12)
                    db.execute('DELETE FROM mobile_pair')
                    db.execute('INSERT INTO mobile_pair VALUES(?,?)',(fingerprint(code),int(time.time())+600))
            clients=db.execute("SELECT id,datetime(created,'unixepoch','localtime') AS created FROM mobile_clients ORDER BY id").fetchall()
        response=app.make_response(render_template('avisos.html',code=code,clients=clients))
        response.headers['Cache-Control']='no-store'
        return response

    @app.post('/api/movil/enlazar')
    def pair_mobile():
        body=request.get_json(silent=True) or {}
        code=body.get('code','') if isinstance(body,dict) else ''
        if not isinstance(code,str) or not 1<=len(code)<=64:abort(403)
        token=secrets.token_urlsafe(32)
        with closing(connect()) as db,db:
            cur=db.execute('DELETE FROM mobile_pair WHERE code=? AND expires>=?',(fingerprint(code),int(time.time())))
            if cur.rowcount!=1:abort(403)
            db.execute('INSERT INTO mobile_clients(token,created) VALUES(?,?)',(fingerprint(token),int(time.time())))
            last=db.execute('SELECT COALESCE(MAX(id),0) FROM mobile_events').fetchone()[0]
        return {'token':token,'cursor':last},201,{'Cache-Control':'no-store'}

    @app.post('/api/movil/subida')
    def uploaded_mobile():
        header=request.headers.get('Authorization','')
        with closing(connect()) as db:
            if not header.startswith('Bearer ') or not db.execute('SELECT 1 FROM mobile_clients WHERE token=?',(fingerprint(header[7:]),)).fetchone():abort(401)
        wake()
        return {'recogida':'solicitada'},202

    @app.get('/api/movil/avisos')
    def mobile_feed():
        header=request.headers.get('Authorization','')
        if not header.startswith('Bearer ') or len(header)>120:abort(401)
        with closing(connect()) as db:
            if not db.execute('SELECT 1 FROM mobile_clients WHERE token=?',(fingerprint(header[7:]),)).fetchone():abort(401)
            cursor=request.args.get('desde',type=int,default=0)
            rows=db.execute("""SELECT e.id,e.summary,e.digest,r.title AS audio,m.title AS message
                FROM mobile_events e LEFT JOIN recordings r USING(digest) LEFT JOIN messages m USING(digest)
                WHERE e.id>? ORDER BY e.id LIMIT 50""",(cursor,)).fetchall()
            events=[{'id':r['id'],'title':r['audio'] or r['message'] or 'Resumen','text':r['summary'][:500],
                     'path':('/grabaciones/' if r['audio'] else '/mensajes/')+r['digest']} for r in rows]
            for event,r in zip(events,rows):
                if r['digest'].startswith('release-'):
                    event.update(title='Actualización de SeMem',path='/version/'+r['digest'][8:])
            reminders=[dict(r) for r in db.execute("""SELECT r.id,t.title,r.task,r.due FROM reminders r JOIN tasks t ON t.id=r.task
                 WHERE r.due>=? ORDER BY r.due""",(int(time.time())-86400,))]
        return {'events':events,'reminders':reminders,'more':len(events)==50},200,{'Cache-Control':'no-store'}

    @app.post('/tareas/<int:identifier>/recordatorio')
    def schedule_reminder(identifier):
        with closing(connect()) as db,db:
            if not db.execute('SELECT id FROM tasks WHERE id=?',(identifier,)).fetchone():abort(404)
            if request.form.get('remove'):
                db.execute('DELETE FROM reminders WHERE task=? AND id=?',(identifier,request.form['remove']))
            else:
                try: due=int(datetime.fromisoformat(request.form.get('due','')).timestamp())
                except (ValueError,OverflowError,OSError):abort(400)
                if due<=time.time():abort(400,'Elige una fecha futura en la hora local del servidor.')
                db.execute('INSERT OR IGNORE INTO reminders(task,due) VALUES(?,?)',(identifier,due))
        return redirect(url_for('task_list',_anchor=f'tarea-{identifier}'),303)

    @app.context_processor
    def reminder_context():
        if request.endpoint!='task_list':return {}
        by_task={}
        with closing(connect()) as db:
            for row in db.execute("SELECT id,task,datetime(due,'unixepoch','localtime') AS due FROM reminders ORDER BY due"):
                by_task.setdefault(row['task'],[]).append(row)
        return {'reminders':by_task}
