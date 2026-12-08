"""Avisos optativos de cambios del proyecto público. Sin credenciales de GitHub."""
import json
import re
import time
from contextlib import closing
from threading import Thread
from urllib.request import Request,urlopen
from flask import abort,redirect,request

PROJECT='https://github.com/Aitor54/SeMem_Pub'


def observe(db,sha):
    if not re.fullmatch('[a-f0-9]{40}',sha):raise ValueError('Revisión no válida')
    row=db.execute('SELECT last FROM public_watch WHERE enabled=1').fetchone()
    if not row:return
    if row[0] and row[0]!=sha:
        db.execute('INSERT OR IGNORE INTO mobile_events(digest,summary) VALUES(?,?)',('release-'+sha,'Nueva revisión de SeMem_Pub: '+sha[:8]))
    db.execute('UPDATE public_watch SET last=?',(sha,))


def register(app,connect):
    with closing(connect()) as db,db:
        db.executescript("CREATE TABLE IF NOT EXISTS public_watch(id INTEGER PRIMARY KEY,enabled INTEGER,last TEXT);INSERT OR IGNORE INTO public_watch VALUES(1,0,'');")
    @app.post('/movil/versiones')
    def version_alerts():
        with closing(connect()) as db,db:
            db.execute("UPDATE public_watch SET enabled=?,last=''",(request.form.get('enabled')=='on',))
        return redirect('/movil/avisos',303)
    @app.get('/version/<sha>')
    def open_version(sha):
        if not re.fullmatch('[a-f0-9]{40}',sha):abort(404)
        return redirect(PROJECT+'/commit/'+sha)
    @app.context_processor
    def settings():
        if request.endpoint!='mobile_settings':return {}
        with closing(connect()) as db:return {'watching':db.execute('SELECT enabled FROM public_watch').fetchone()[0]}
    def loop():
        while True:
            try:
                with closing(connect()) as db,db:
                    if db.execute('SELECT enabled FROM public_watch').fetchone()[0]:
                        req=Request('https://api.github.com/repos/Aitor54/SeMem_Pub/commits/main',headers={'User-Agent':'SeMem-Publica'})
                        with urlopen(req,timeout=10) as reply:observe(db,json.load(reply)['sha'])
            except (OSError,ValueError):pass
            time.sleep(60)
    Thread(target=loop,daemon=True,name='version-publica').start()
