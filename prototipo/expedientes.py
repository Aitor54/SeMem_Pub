"""Fichas compuestas, decisiones pendientes y trazabilidad por fuente."""
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from flask import abort, redirect, render_template, request, url_for
from inteligencia import clean

STATES=('Pendiente','Cerrada','Postpuesta','Archivada')


def migrate(db):
    for table,fields in {
        'tasks':{'parent':'INTEGER','context':"TEXT NOT NULL DEFAULT ''",'manual':'INTEGER DEFAULT 0','review_day':"TEXT DEFAULT ''",'jira':"TEXT DEFAULT ''"},
        'recordings':{'captured':'INTEGER','contact':"TEXT DEFAULT ''",'owner':"TEXT DEFAULT ''"},
        'chat_requests':{'thread':'INTEGER NOT NULL DEFAULT 1'}
    }.items():
        columns={r[1] for r in db.execute('PRAGMA table_info('+table+')')}
        for field,spec in fields.items():
            if field not in columns:db.execute(f'ALTER TABLE {table} ADD COLUMN {field} {spec}')
    db.executescript("""
        CREATE VIEW IF NOT EXISTS effective_voices AS
          SELECT DISTINCT v.digest,v.speaker,coalesce(n.name,CASE WHEN r.contact<>'' AND r.owner<>'' AND
            (SELECT count(DISTINCT speaker) FROM voice_turns WHERE digest=v.digest)=2 AND
            EXISTS(SELECT 1 FROM voice_names own WHERE own.digest=v.digest AND own.name=r.owner AND own.speaker<>v.speaker)
            THEN r.contact END) AS name FROM voice_turns v JOIN recordings r USING(digest)
            LEFT JOIN voice_names n USING(digest,speaker);
        CREATE TABLE IF NOT EXISTS note_plans(note INTEGER PRIMARY KEY,task INTEGER,action TEXT,done INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS asr_segments(digest TEXT,model TEXT,part INTEGER,start REAL,end REAL,text TEXT);
        CREATE INDEX IF NOT EXISTS asr_time ON asr_segments(digest,start);
        CREATE TABLE IF NOT EXISTS office_hours(account TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS holidays(day TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS review_jira(key TEXT PRIMARY KEY,info TEXT);
        CREATE TABLE IF NOT EXISTS threads(id INTEGER PRIMARY KEY,title TEXT NOT NULL);
        INSERT OR IGNORE INTO threads VALUES(1,'General');
        CREATE TABLE IF NOT EXISTS decisions(id INTEGER PRIMARY KEY, digest TEXT,quote TEXT,kind TEXT,
          title TEXT,area TEXT,choices TEXT, task INTEGER,answer TEXT,stamp INTEGER, UNIQUE(digest,quote,kind));
        CREATE TABLE IF NOT EXISTS catalog(id INTEGER PRIMARY KEY,version INTEGER);
        INSERT OR IGNORE INTO catalog VALUES(1,0);
        CREATE TRIGGER IF NOT EXISTS catalog_new AFTER INSERT ON tasks BEGIN UPDATE catalog SET version=version+1; END;
        CREATE TRIGGER IF NOT EXISTS catalog_edit AFTER UPDATE ON tasks BEGIN UPDATE catalog SET version=version+1; END;
        CREATE TRIGGER IF NOT EXISTS catalog_remove AFTER DELETE ON tasks BEGIN UPDATE catalog SET version=version+1; END;
    """)


def anchors(text):
    return set(re.findall(r'[^\W\d_]{4,}',clean(text)))-set('para como esta este sobre mañana tiene queda falta enviado enviar enviará pendiente todavía correo'.split())


def candidates(text,rows):
    words=anchors(text)
    scores=[(len(words & anchors(r['title'])),r['id']) for r in rows]
    top=max((n for n,_ in scores),default=0)
    return [i for n,i in scores if n==top and n>0]


def stamp_for(db,digest):
    row=db.execute('SELECT sent FROM messages WHERE digest=? UNION ALL SELECT captured FROM recordings WHERE digest=?',(digest,digest)).fetchone()
    return row[0] if row and row[0] else 0


def record(db,digest,quote,kind,title,area,choices,task=None,answer=None):
    db.execute("""INSERT OR IGNORE INTO decisions(digest,quote,kind,title,area,choices,task,answer,stamp)
        VALUES(?,?,?,?,?,?,?,?,?)""",(digest,quote,kind,title,area,json.dumps(choices),task,answer,stamp_for(db,digest)))


def attach(db,task,digest,quote,kind,stamp):
    from fichas import change
    db.execute('INSERT OR IGNORE INTO evidence(task,digest,quote,kind) VALUES(?,?,?,?)',(task,digest,quote,kind))
    card=db.execute('SELECT area,state,parent FROM tasks WHERE id=?',(task,)).fetchone()
    if card and kind=='finalización comunicada' and card['state']=='Pendiente':
        change(db,task,card['area'],'Cerrada',stamp,quote)
        parent=card['parent']
        if parent and not db.execute("SELECT 1 FROM tasks WHERE parent=? AND state NOT IN ('Cerrada','Archivada')",(parent,)).fetchone():
            top=db.execute('SELECT area,state FROM tasks WHERE id=?',(parent,)).fetchone()
            if top and top['state']=='Pendiente':change(db,parent,top['area'],'Cerrada',stamp,quote)


def register(app,connect):
    def back(i):return redirect('/tareas#tarea-'+str(i),303)
    @app.post('/fichas/crear')
    def create_card():
        title=request.form.get('title','').strip()
        area=request.form.get('area','')
        parent=request.form.get('parent',type=int)
        context=request.form.get('context','').strip()
        if not title or len(title)>400 or len(context)>8000 or area not in ('Laboral','Personal','Sin clasificar'):abort(400)
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            if parent:
                p=db.execute('SELECT area FROM tasks WHERE id=? AND parent IS NULL AND state=\'Pendiente\'',(parent,)).fetchone()
                if not p:abort(409)
                area=p[0]
            key=db.execute('INSERT INTO tasks(title,area,parent,context,manual) VALUES(?,?,?,?,1)',(title,area,parent,context)).lastrowid
            for line in dict.fromkeys(request.form.get('steps','').splitlines()):
                if line.strip() and not parent:
                    db.execute('INSERT INTO tasks(title,area,parent,manual) VALUES(?,?,?,1)',(line.strip()[:400],area,key))
        return back(key)

    @app.post('/dudas/<int:key>')
    def resolve(key):
        action=request.form.get('action')
        target=request.form.get('task',type=int)
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            r=db.execute('SELECT * FROM decisions WHERE id=?',(key,)).fetchone()
            if not r:abort(404)
            if r['answer'] is not None:return back(r['task'] or '')
            if action=='descartar':target=None
            elif action=='nueva':
                target=db.execute('INSERT INTO tasks(title,area) VALUES(?,?)',(r['title'],r['area'])).lastrowid
            elif action in ('vincular','pendiente'):
                row=db.execute('SELECT * FROM tasks WHERE id=?',(target,)).fetchone()
                if not row or row['state'] in ('Archivada','Cerrada'):abort(409)
                if action=='pendiente':
                    target=db.execute('INSERT INTO tasks(title,area,parent) VALUES(?,?,?)',(r['title'],row['area'],row['parent'] or target)).lastrowid
            else:abort(400)
            if target:attach(db,target,r['digest'],r['quote'],r['kind'],int(time.time()))
            db.execute('UPDATE decisions SET task=?,answer=? WHERE id=?',(target,action,key))
        return back(target or '')

    @app.context_processor
    def details():
        if request.endpoint not in ('index','task_list','chat'):return {}
        with closing(connect()) as db:
            if request.endpoint=='index':
                digest=(request.view_args or {}).get('digest')
                actions=[dict(r) for r in db.execute("""SELECT d.*,t.title AS card FROM decisions d LEFT JOIN tasks t ON t.id=d.task
                    WHERE d.digest=? ORDER BY d.id""",(digest,))]
                turns=db.execute('SELECT start,end,text FROM voice_turns WHERE digest=? ORDER BY start',(digest,)).fetchall()
                segments=db.execute("SELECT s.start,s.end,s.text FROM asr_segments s JOIN recordings r USING(digest) WHERE s.digest=? AND s.model LIKE '%/'||r.language ORDER BY s.start",(digest,)).fetchall()
                for r in actions:
                    quote=clean(r['quote']).strip(' .')
                    quote=quote.split(': ',1)[-1] if ': ' in quote else quote
                    hits=[]
                    for seq in (segments,turns):
                        for i,t in enumerate(seq):
                            window=clean(' '.join(seg['text'] for seg in seq[i:i+4]))
                            at=window.find(quote)
                            if quote and 0<=at<len(clean(t['text'])):hits.append(t)
                        if hits:break
                    r['second']=hits[0][0] if len(hits)==1 else None
                return {'actions':actions}
            cards={r['id']:r for r in db.execute('SELECT * FROM tasks ORDER BY title')}
            doubts=db.execute('SELECT * FROM decisions WHERE answer IS NULL ORDER BY id').fetchall()
            history={}
            for r in db.execute('SELECT * FROM task_changes ORDER BY id DESC'):history.setdefault(r['task'],[]).append(r)
            plans={p['task']:p for p in db.execute('SELECT * FROM note_plans WHERE done=0 ORDER BY note')}
            recordings=db.execute('SELECT digest,title FROM recordings ORDER BY rowid DESC').fetchall() if plans else []
            return {'plans':plans,'recordings':recordings,'cards':cards,'doubts':doubts,'changes':history,'audio_ids':{r[0] for r in db.execute('SELECT digest FROM recordings WHERE digest IN (SELECT digest FROM decisions WHERE answer IS NULL)')}}

    @app.post('/notas/<int:note>/confirmar')
    def confirm_note(note):
        with closing(connect()) as db,db:
            db.execute('BEGIN IMMEDIATE')
            plan=db.execute('SELECT * FROM note_plans WHERE note=?',(note,)).fetchone()
            if not plan:abort(404)
            source=plan['task']
            if plan['done']:return back(source)
            if request.form.get('cancel'):
                msg='Propuesta descartada'
            elif plan['action']=='fusionar':
                target=request.form.get('target',type=int)
                pair=db.execute('SELECT id,parent,area,state FROM tasks WHERE id IN (?,?)',(target,source)).fetchall()
                if len(pair)!=2 or any(r['parent'] or r['state']=='Archivada' for r in pair) or pair[0]['area']!=pair[1]['area']:abort(409)
                db.execute('UPDATE tasks SET parent=? WHERE parent=?',(target,source))
                db.execute('UPDATE tasks SET parent=?,manual=1 WHERE id=?',(target,source))
                msg='Fusionada en la ficha '+str(target)+'; se conserva el historial.'
            elif plan['action']=='vincular':
                digest=request.form.get('digest','')
                if not db.execute('SELECT 1 FROM recordings WHERE digest=?',(digest,)).fetchone():abort(400)
                db.execute("INSERT OR IGNORE INTO evidence(task,digest,quote,kind) VALUES(?,?,?,'vínculo manual')",(source,digest,'Grabación vinculada al confirmar la nota.'))
                msg='Grabación vinculada'
            else:
                target=request.form.get('entry',type=int)
                item=db.execute('SELECT digest,quote FROM evidence WHERE rowid=? AND task=?',(target,source)).fetchone()
                if not item:abort(409)
                db.execute('DELETE FROM evidence WHERE rowid=?',(target,))
                msg='Entrada retirada de la cronología: '+item['quote']
            db.execute('UPDATE note_plans SET done=1 WHERE note=?',(note,))
            db.execute('UPDATE task_notes SET review=? WHERE id=?',(msg,note))
            db.execute("INSERT INTO task_changes(task,stamp,area,state,reason) SELECT id,unixepoch(),area,state,? FROM tasks WHERE id=?",(msg,source))
        return back(source)

    @app.route('/calendario-laboral',methods=['GET','POST'])
    def holidays():
        from datetime import date
        with closing(connect()) as db,db:
            if request.method=='POST':
                try:days={date.fromisoformat(line.strip()).isoformat() for line in request.form.get('days','').splitlines() if line.strip()}
                except ValueError:abort(400)
                db.execute('DELETE FROM holidays')
                db.executemany('INSERT INTO holidays VALUES(?)',[(day,) for day in days])
            days=[r[0] for r in db.execute('SELECT day FROM holidays ORDER BY day')]
        return render_template('festivos.html',days=days)

    @app.post('/grabaciones/<digest>/contacto')
    def call_contact(digest):
        contact=request.form.get('contact','').strip()
        owner=request.form.get('owner','').strip()
        if contact==owner and contact or max(len(contact),len(owner))>80:abort(400)
        with closing(connect()) as db,db:
            if not db.execute('SELECT 1 FROM recordings WHERE digest=?',(digest,)).fetchone():abort(404)
            db.execute('UPDATE recordings SET contact=?,owner=? WHERE digest=?',(contact,owner,digest))
            db.execute('DELETE FROM analyses WHERE digest=?',(digest,))
        return redirect('/grabaciones/'+digest+'/voces',303)

    @app.get('/buscar/literal')
    def literal():
        q=request.args.get('q','').strip()[:250]
        rows=[]
        if q:
            with closing(connect()) as db:
                rows=db.execute("""SELECT title,body,path FROM (
                SELECT title,transcript AS body,CASE WHEN channel='Grabación' THEN '/grabaciones/' ELSE '/mensajes/' END||digest AS path FROM analysis_sources
                UNION ALL SELECT title,title||' '||context||' '||coalesce((SELECT content FROM task_notes WHERE task=t.id ORDER BY id DESC LIMIT 1),''),'/tareas#tarea-'||id FROM tasks t
                UNION ALL SELECT r.title,coalesce(n.name,'Voz sin identificar')||' · '||v.text,'/grabaciones/'||r.digest||'/audio#t='||v.start FROM voice_turns v JOIN recordings r USING(digest) LEFT JOIN effective_voices n USING(digest,speaker)
                ) WHERE instr(lower(title||' '||body),lower(?))>0 ORDER BY title LIMIT 200""",(q,)).fetchall()
        found=[]
        for title,body,path in rows:
            at=max(0,body.lower().find(q.lower()))
            found.append((title,body[max(0,at-70):at+len(q)+110],path))
        return render_template('literal.html',q=q,rows=found)
