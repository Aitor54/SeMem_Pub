import hashlib
import json
import logging
import os
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import fichas
import expedientes
from datetime import datetime

from flask import abort, redirect, render_template, request, url_for
from inteligencia import analyze, answer_question, clean, generate, object_schema, task_updates
from canales import schema as channel_schema, start_channels
from transcripcion import FORMATS, MAX_BYTES


def enable_workflow(app, database, queue_recording, find_recording, render_index):
    data_dir = database.parent
    def connect():
        db = sqlite3.connect(database, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    with closing(connect()) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS analyses(digest TEXT PRIMARY KEY, source TEXT, summary TEXT, error TEXT);
            CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, title TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS task_notes(
                id INTEGER PRIMARY KEY, task INTEGER NOT NULL, content TEXT NOT NULL, review TEXT, error TEXT);
            CREATE INDEX IF NOT EXISTS idx_task_notes ON task_notes(task,id);
            CREATE TABLE IF NOT EXISTS evidence(task INTEGER, digest TEXT, quote TEXT, UNIQUE(task,digest,quote));
            CREATE TABLE IF NOT EXISTS flow_settings(id INTEGER PRIMARY KEY CHECK(id=1), folder TEXT, remote TEXT, error TEXT);
            INSERT OR IGNORE INTO flow_settings VALUES(1,'','','');
            CREATE TABLE IF NOT EXISTS uploaded(digest TEXT, remote TEXT, PRIMARY KEY(digest,remote));
        """)
        if "kind" not in {r[1] for r in db.execute("PRAGMA table_info(evidence)")}:
            db.execute("ALTER TABLE evidence ADD COLUMN kind TEXT NOT NULL DEFAULT 'compromiso'")
        channel_schema(db)
        fichas.migrate(db)
        expedientes.migrate(db)

    expedientes.register(app,connect)
    fichas.register(app,connect,database)
    collect_now=Event()
    collected=Event()
    def refresh(deadline):
        collected.clear()
        started=int(time.time())
        collect_now.set()
        wake_accounts()
        while time.monotonic()<deadline:
            with closing(connect()) as db:
                pending=db.execute("SELECT COUNT(*) FROM channels WHERE enabled=1 AND coalesce(checked,0)<?",(started,)).fetchone()[0]
            if collected.is_set() and not pending:return True
            time.sleep(1)
        return False

    def analyze_next():
        with closing(connect()) as db:
            row = db.execute("""SELECT r.digest, r.transcript FROM analysis_sources r LEFT JOIN analyses a ON a.digest=r.digest
                WHERE r.status='done' AND r.transcript<>'' AND (a.source IS NULL OR a.source<>r.transcript)
                ORDER BY r.seq,r.digest LIMIT 1""").fetchone()
            account_area = db.execute("SELECT area FROM account_areas WHERE account=(SELECT account FROM messages WHERE digest=?)",(row[0],)).fetchone() if row else None
            area = account_area[0] if account_area else 'Sin clasificar'
            version=db.execute("SELECT version FROM catalog").fetchone()[0]
            parents=db.execute("SELECT id,title,area,context FROM tasks WHERE parent IS NULL AND manual=1 AND state='Pendiente'").fetchall()
            existing = db.execute("""SELECT id,title,area,parent,state FROM tasks t WHERE (area=? OR area='Sin clasificar' OR ?='Sin clasificar')
                AND state IN ('Pendiente','Cerrada') AND NOT EXISTS(SELECT 1 FROM tasks c WHERE c.parent=t.id)
                AND NOT EXISTS(SELECT 1 FROM tasks p WHERE p.id=t.parent AND p.state IN ('Archivada','Postpuesta')) ORDER BY id""",(area,area)).fetchall()
        if not row:
            return False
        digest, transcript = row
        try:
            with closing(connect()) as db:
                named=db.execute("""SELECT v.text,n.name FROM voice_turns v LEFT JOIN effective_voices n USING(digest,speaker)
                    WHERE v.digest=? ORDER BY v.start""",(digest,)).fetchall()
            material=transcript
            if any(name for _,name in named):
                material='\n'.join((name or 'Voz sin identificar')+': '+txt for txt,name in named if txt)
            summary, tasks = analyze(material)
            with closing(connect()) as db:
                thread_tasks = db.execute("""SELECT DISTINCT t.id,t.title FROM messages cur
                    JOIN messages prior ON prior.thread=cur.thread AND prior.account=cur.account
                    JOIN evidence e ON e.digest=prior.digest JOIN tasks t ON t.id=e.task
                    WHERE cur.digest=? AND prior.sent<=cur.sent AND prior.digest<>cur.digest""",(digest,)).fetchall()
            allowed = {t["id"] for t in existing}
            thread_tasks = [t for t in thread_tasks if t["id"] in allowed]
            import re
            doubts=[]
            accepted=[]
            extra_updates=[]
            for sentence in re.split(r"(?<=[.!?])\s+|\n+|,?\s+pero\s+",material,flags=re.I):
                ids=expedientes.candidates(sentence,existing)
                completed=re.search(r'\b(ya (?:envié|entregué|terminé|he enviado|ha enviado)|enviad[oa]|entregad[oa]|resuelt[oa])\b',sentence,re.I)
                completed=completed and not re.search(r'\b(no|si|quizá|pendiente)\b|[¿?]',sentence,re.I)
                if len(ids)>1 and completed:
                    doubts.append((sentence,sentence,"finalización comunicada",area,ids))
                elif len(ids)==1 and completed and any(t['id']==ids[0] and t['parent'] for t in existing):
                    target=next(t for t in existing if t['id']==ids[0])
                    extra_updates.append((target['id'],target['title'],sentence,'finalización comunicada'))
                elif len(ids)==1 and re.search(r'\b(falta[n]?|queda[n]? pendiente[s]?)\b',sentence,re.I):
                    target=next(t for t in existing if t['id']==ids[0])
                    extra_updates.append((target['id'],target['title'],sentence,'avance'))
                else:accepted.append(sentence)
            updates = extra_updates+task_updates("\n".join(accepted),existing,thread_tasks)
            update_quotes = {clean(update[2]) for update in updates}
            resolved = list(updates)
            areas={}
            new_parents={}
            for item in tasks:
                if any(q.rstrip(" .") in clean(item["cita"]) for q in update_quotes):
                    continue
                if any(clean(q) in clean(item["cita"]) for _,q,_,_,_ in doubts):continue
                title = item["accion"].strip()
                item_area=area if area!='Sin clasificar' else fichas.classify(title,item["cita"])
                areas[title]=item_area
                possible=[t for t in existing if t['state']=='Pendiente' and (t['area'] in (item_area,'Sin clasificar') or item_area=='Sin clasificar')]
                with closing(connect()) as db:
                    prior = db.execute("SELECT task FROM evidence WHERE digest=? AND quote=? COLLATE NOCASE LIMIT 1",(digest,item["cita"])).fetchone()
                exact=[t["id"] for t in possible if clean(t["title"])==clean(title)]
                same = prior[0] if prior else exact[0] if len(exact)==1 else 0
                if not same and len(exact)>1:
                    doubts.append((title,item["cita"],"compromiso",item_area,exact))
                    continue
                matches=[]
                uncertain=False
                if not same and possible:
                    for offset in range(0,len(possible),20):
                        candidates = [dict(t) for t in possible[offset:offset+20]]
                        result = generate("Relaciona la acción con una tarea existente SOLO si es el mismo encargo "
                                          "y coinciden responsable y objeto. Devuelve id 0 si es nueva, -1 si hay indicios pero dudas.",
                                          {"accion":title,"evidencia":item["cita"],"candidatas":candidates},
                                          object_schema(id={"type":"integer"}))
                        if result["id"] in {t["id"] for t in candidates}:
                            matches.append(result["id"])
                        elif result["id"]==-1:uncertain=True
                    if uncertain or len(matches)>1:
                        doubts.append((title,item["cita"],"compromiso",item_area,matches or expedientes.candidates(title,possible)))
                        continue
                    if matches:same=matches[0]
                if not same:
                    related=[r for r in parents if (r['area']==item_area or item_area=='Sin clasificar') and
                             expedientes.anchors(r['title']+' '+r['context']) & expedientes.anchors(item['cita'])]
                    if related:
                        response=generate("¿El encargo pertenece explícitamente a una de estas fichas? "
                                          "Devuelve su id si es claro, -1 si hay duda, 0 si es independiente.",
                                          {"encargo":item["cita"],"fichas":[dict(r) for r in related[:20]]},object_schema(id={"type":"integer"}))
                        if response["id"] in [r['id'] for r in related[:20]]:
                            new_parents[title]=response["id"]
                            areas[title]=next(r['area'] for r in related if r['id']==response["id"])
                        elif response["id"]==-1:
                            doubts.append((title,item['cita'],'compromiso',item_area,[r['id'] for r in related]))
                            continue
                resolved.append((same,title,item["cita"],"compromiso"))
            with closing(connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                current = db.execute("SELECT status,transcript FROM analysis_sources WHERE digest=?", (digest,)).fetchone()
                if not current or tuple(current) != ("done",transcript) or version!=db.execute("SELECT version FROM catalog").fetchone()[0]:
                    return True
                for title,quote,kind,scope,choices in doubts:
                    expedientes.record(db,digest,quote,kind,title,scope,choices)

                dated=db.execute("SELECT sent FROM messages WHERE digest=?",(digest,)).fetchone()
                stamp=expedientes.stamp_for(db,digest)
                for task_id,title,quote,kind in resolved:
                    if db.execute("SELECT 1 FROM decisions WHERE digest=? AND quote=? AND kind=?",(digest,quote,kind)).fetchone():continue
                    new=not task_id
                    if not task_id:
                        match = db.execute("SELECT id FROM tasks WHERE title=? COLLATE NOCASE AND area=? AND parent IS ? AND state='Pendiente'",(title,areas[title],new_parents.get(title))).fetchone()
                        task_id = match[0] if match else db.execute("INSERT INTO tasks(title,area,parent) VALUES(?,?,?)",(title,areas[title],new_parents.get(title))).lastrowid
                    expedientes.attach(db,task_id,digest,quote,kind,stamp)
                    expedientes.record(db,digest,quote,kind,title,area,[],task_id,'Creada' if new else 'Actualizada')
                db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,'')",(digest,transcript,summary))
        except Exception:
            logging.exception("Falló el análisis local")
            with closing(connect()) as db, db:
                db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,?)",(digest,transcript,"","Error del modelo local. Puedes reintentar."))
        return True

    def review_note():
        with closing(connect()) as db:
            row = db.execute("""SELECT n.id,n.content,t.title FROM task_notes n JOIN tasks t ON t.id=n.task
                WHERE n.review IS NULL AND n.error IS NULL ORDER BY n.id LIMIT 1""").fetchone()
        if row is None:
            return False
        try:
            result = generate("Resume en una frase lo que la nota aporta a esta tarea. Conserva quién, "
                              "qué y cuándo si constan. No des por terminada una tarea sin confirmación explícita.",
                              {"tarea":row["title"],"nota":row["content"]},object_schema(resumen={"type":"string"}))
            review = result["resumen"].strip()
            if not review:
                raise ValueError("Revisión vacía")
            error = None
        except Exception:
            review,error = None,"Revisión pendiente. Guarda de nuevo para reintentar."
        with closing(connect()) as db, db:
            db.execute("UPDATE task_notes SET review=?,error=? WHERE id=?",(review,error,row["id"]))
        return True

    def analysis_worker():
        while True:
            try:
                if fichas.run_request(connect,database,analyze_next,review_note,refresh) or review_note() or analyze_next():
                    continue
            except Exception:
                logging.exception("Cola de análisis")
            time.sleep(2)

    @app.context_processor
    def workflow_context():
        def analysis_for(recording):
            with closing(connect()) as db:
                return db.execute("SELECT summary,error FROM analyses WHERE digest=? AND source=?",
                                  (recording["digest"],recording["transcript"])).fetchone()
        return {"analysis_for": analysis_for}

    @app.post("/grabaciones/<digest>/analizar")
    def retry_analysis(digest):
        with closing(connect()) as db, db:
            db.execute("DELETE FROM analyses WHERE digest=? AND error<>''",(digest,))
        return redirect(url_for("index", digest=digest),code=303)

    @app.get("/grabaciones/<digest>/resumen")
    def analysis_status(digest):
        with closing(connect()) as db:
            row = db.execute("""SELECT a.summary,a.error FROM analyses a JOIN recordings r ON r.digest=a.digest
                              WHERE a.digest=? AND a.source=r.transcript AND r.status='done'""",(digest,)).fetchone()
        return dict(row) if row else {"pending":True}

    @app.post("/grabaciones/<digest>/preguntar")
    def ask(digest):
        row = find_recording(digest)
        question = request.form.get("pregunta","").strip()
        if not question or len(question)>500 or row["status"] not in ("done","prepared"):
            abort(400)
        try:
            answers = answer_question(row["transcript"],question)
        except Exception:
            logging.exception("Consulta local")
            return render_index(row, ask_error="No se pudo consultar el modelo local. Vuelve a intentarlo.")
        return render_index(row, asked=question, answers=answers)

    @app.get("/tareas")
    def task_list():
        with closing(connect()) as db:
            tasks = db.execute("""SELECT t.id,t.title,t.area,t.state,t.decision,e.rowid AS entry,e.quote,e.kind,r.title AS recording,r.digest,r.channel,c.label FROM tasks t
                LEFT JOIN evidence e ON e.task=t.id LEFT JOIN analysis_sources r ON r.digest=e.digest LEFT JOIN messages m ON m.digest=r.digest
                LEFT JOIN channels c ON c.id=m.account WHERE (?='' OR t.area=?) AND (?='' OR t.state=?)
                ORDER BY CASE WHEN t.state='Postpuesta' AND t.review_day<>'' THEN t.review_day ELSE '9999' END,t.id DESC,r.seq DESC""",(request.args.get('area',''),)*2+(request.args.get('state',''),)*2).fetchall()
            notes = {n["task"]:n for n in db.execute("""SELECT n.* FROM task_notes n JOIN
                     (SELECT task,MAX(id) AS id FROM task_notes GROUP BY task) last ON last.id=n.id""")}
            old_notes={}
            for n in db.execute("SELECT * FROM task_notes ORDER BY id DESC"):old_notes.setdefault(n["task"],[]).append(n)
            tickets=dict(db.execute("SELECT key,info FROM review_jira"))
        evidence={}
        for t in tasks:evidence.setdefault(t['id'],[]).append(t)
        return render_template("tareas.html",ordered=list(evidence),evidence=evidence,notes=notes,old_notes=old_notes,tickets=tickets)

    @app.post("/tareas/<int:identifier>/nota")
    def write_note(identifier):
        note = request.form.get("note","").strip()
        if len(note)>4000:
            abort(400)
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT id FROM tasks WHERE id=?",(identifier,)).fetchone():
                abort(404)
            latest = db.execute("SELECT * FROM task_notes WHERE task=? ORDER BY id DESC LIMIT 1",(identifier,)).fetchone()
            if latest and latest["content"]==note:
                db.execute("UPDATE task_notes SET error=NULL WHERE id=? AND error IS NOT NULL",(latest["id"],))
            elif request.form.get("previous","0")!=str(latest["id"] if latest else 0):
                abort(409,"Otra sesión ha guardado una nota. Actualiza la página antes de editar.")
            elif latest or note:
                note_id=db.execute("INSERT INTO task_notes(task,content,review) VALUES(?,?,?)",
                           (identifier,note,None if note else "")).lastrowid
                if note:
                    from notas import schedule
                    schedule(db,note_id,identifier,note)
                    db.execute("INSERT OR IGNORE INTO chat_requests(nonce,mode,question) VALUES(?,'corta',?)",
                               (f'nota-{note_id}',f'Revisar la nota de la tarea {identifier}'))
        return redirect(url_for("task_list",_anchor=f"tarea-{identifier}"),code=303)

    @app.get("/mensajes")
    @app.get("/mensajes/<digest>")
    def messages(digest=None):
        with closing(connect()) as db:
            accounts = db.execute("SELECT kind,label,enabled,datetime(checked,'unixepoch','localtime') AS checked,error,(SELECT COUNT(*) FROM voice_queue q WHERE q.account=channels.id) AS pending_voice FROM channels ORDER BY rowid").fetchall()
            recent = db.execute("SELECT title,channel,author,digest FROM messages ORDER BY sent DESC,rowid DESC LIMIT 100").fetchall()
            message = None
            if digest:
                message = db.execute("""SELECT m.*,c.label,a.summary,a.error FROM messages m
                    JOIN channels c ON c.id=m.account LEFT JOIN analyses a ON a.digest=m.digest AND a.source=m.transcript
                    WHERE m.digest=?""",(digest,)).fetchone()
                if not message:
                    abort(404)
        return render_template("mensajes.html",accounts=accounts,recent=recent,message=message)

    @app.post("/mensajes/<digest>/reintentar")
    def retry_message(digest):
        with closing(connect()) as db, db:
            db.execute("DELETE FROM analyses WHERE digest=? AND error<>'' AND digest IN (SELECT digest FROM messages)",(digest,))
        return redirect(url_for("messages",digest=digest),code=303)

    drive_config = data_dir / "rclone.conf"
    def rclone(*arguments):
        return subprocess.run([(Path(__file__).with_name("rclone.exe") if os.name=="nt" else "rclone"), "--config", drive_config,
                               "--retries","2","--low-level-retries","2",*arguments],
                              capture_output=True, check=True, timeout=300, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))

    @app.route("/fuentes", methods=["GET","POST"])
    def sources():
        programs = Path(os.environ.get("APPDATA", data_dir))/"Microsoft/Windows/Start Menu/Programs"
        startup = programs/"Startup/SeMem_Pub.lnk"
        if request.method=="POST":
            folder = request.form.get("folder","").strip()
            remote = request.form.get("remote","").strip()
            if folder and (not Path(folder).is_absolute() or not Path(folder).is_dir()):
                return render_template("fuentes.html", folder=folder, remote=remote, config_file=drive_config,
                                       error="Elige una carpeta existente con ruta absoluta."),400
            if remote and (not remote.startswith("semem:") or not drive_config.is_file()):
                return render_template("fuentes.html", folder=folder, remote=remote, config_file=drive_config,
                                       error="Configura primero la conexión independiente llamada semem."),400
            if os.name=="nt" and request.form.get("startup")=="on":
                startup.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(programs/"Segunda Memoria (prototipo).lnk",startup)
            elif os.name=="nt" and startup.exists():
                startup.unlink()
            with closing(connect()) as db, db:
                db.execute("UPDATE flow_settings SET folder=?,remote=?,error='' WHERE id=1",(folder,remote))
            return redirect(url_for("sources"),code=303)
        with closing(connect()) as db:
            settings=db.execute("SELECT folder,remote,error FROM flow_settings").fetchone()
        return render_template("fuentes.html",config_file=drive_config,windows_startup=os.name=="nt",startup=startup.exists(),**dict(settings))

    def import_bytes(body,name,ext,stamp=None):
        queue_recording(body,name,ext,"auto",stamp)

    def sync_worker():
        previous = {}
        while True:
            try:
                with closing(connect()) as db:
                    folder,remote = db.execute("SELECT folder,remote FROM flow_settings").fetchone()
                observed = {}
                if folder:
                    for path in Path(folder).iterdir():
                        ext=path.suffix.lower()
                        if ext not in FORMATS or not path.is_file():
                            continue
                        stat=path.stat()
                        stamp=(stat.st_size,stat.st_mtime_ns,remote)
                        if not 0<stat.st_size<=MAX_BYTES:
                            continue
                        old=previous.get(path)
                        observed[path]=(stamp,False)
                        if not old or old[0]!=stamp:
                            continue
                        if old[1]:
                            observed[path]=old
                            continue
                        body=path.read_bytes()
                        if path.stat().st_mtime_ns!=stamp[1] or len(body)!=stamp[0]:
                            continue
                        digest=hashlib.sha256(body).hexdigest()
                        if remote:
                            with closing(connect()) as db:
                                uploaded=db.execute("SELECT 1 FROM uploaded WHERE digest=? AND remote=?",(digest,remote)).fetchone()
                            if not uploaded:
                                with TemporaryDirectory(dir=data_dir) as temp:
                                    copy=Path(temp)/path.name
                                    copy.write_bytes(body)
                                    rclone("copyto",str(copy),remote.rstrip("/")+"/"+digest+ext)
                                with closing(connect()) as db, db:
                                    db.execute("INSERT OR IGNORE INTO uploaded VALUES(?,?)",(digest,remote))
                        import_bytes(body,path.name,ext,int(stat.st_mtime))
                        observed[path]=(stamp,True)
                previous=observed
                if remote:
                    listing=json.loads(rclone("lsjson","--files-only","--hash",remote).stdout)
                    for item in listing:
                        name=item["Name"]
                        ext=Path(name).suffix.lower()
                        if ext not in FORMATS or Path(name).name!=name or not 0<item["Size"]<=MAX_BYTES:
                            continue
                        version=json.dumps([item.get("ID"),name,item["Size"],item.get("ModTime"),item.get("Hashes")],sort_keys=True)
                        key=hashlib.sha256(version.encode()).hexdigest()
                        with closing(connect()) as db:
                            if db.execute("SELECT 1 FROM uploaded WHERE digest=? AND remote=?",(key,"read:"+remote)).fetchone():
                                continue
                        body=rclone("cat",remote.rstrip("/")+"/"+name).stdout
                        if len(body)!=item["Size"]:
                            continue
                        import_bytes(body,name,ext,int(datetime.fromisoformat(item["ModTime"].replace("Z","+00:00")).timestamp()) if item.get("ModTime") else None)
                        with closing(connect()) as db, db:
                            db.execute("INSERT OR IGNORE INTO uploaded VALUES(?,?)",(key,"read:"+remote))
                error=""
            except Exception as exc:
                error="No se pudo sincronizar la fuente. Revisa la carpeta, la conexión y los permisos. "+type(exc).__name__
            with closing(connect()) as db, db:
                db.execute("UPDATE flow_settings SET error=? WHERE id=1 AND error<>?",(error,error))
            collected.set()
            collect_now.wait(10)
            collect_now.clear()

    from avisos import register as mobile_routes
    mobile_routes(app,database,collect_now.set)
    from novedades_publicas import register as version_routes
    version_routes(app,connect)
    wake_accounts=start_channels(connect,data_dir)
    Thread(target=analysis_worker,daemon=True,name="analisis-local").start()
    Thread(target=sync_worker,daemon=True,name="fuentes").start()
