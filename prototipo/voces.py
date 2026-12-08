"""Segmentos de voz e identificación local con referencias confirmadas."""
import io
import logging
import sqlite3
import time
import wave
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryFile
from threading import Thread

from flask import abort, redirect, render_template, request, url_for
from transcripcion import normalize_audio, transcribe, TranscriptionError

MODELS=Path(__file__).with_name('modelos')


def analyze_audio(data,extension,language,count=0):
    import numpy as np
    import sherpa_onnx as sh
    with TemporaryFile('w+b') as wav:
        normalize_audio(data,extension,wav)
        with wave.open(wav,'rb') as reader:
            samples=np.frombuffer(reader.readframes(reader.getnframes()),dtype='<i2').astype('float32')/32768
    embedding=sh.SpeakerEmbeddingExtractorConfig(model=str(MODELS/'voz.onnx'),num_threads=2)
    config=sh.OfflineSpeakerDiarizationConfig(
        segmentation=sh.OfflineSpeakerSegmentationModelConfig(
            pyannote=sh.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(MODELS/'segmentar.onnx')),
            num_threads=2),
        embedding=embedding,clustering=sh.FastClusteringConfig(num_clusters=count if count else -1,threshold=0.5))
    diarizer=sh.OfflineSpeakerDiarization(config)
    turns=diarizer.process(samples).sort_by_start_time()
    if not turns:
        raise ValueError('No se detectó voz.')
    extractor=sh.SpeakerEmbeddingExtractor(embedding)
    result=[]
    speakers={}
    for turn in turns:
        clip=samples[max(0,int(turn.start*16000)):int(turn.end*16000)]
        if len(clip)<1600:
            continue
        speaker=speakers.setdefault(turn.speaker,len(speakers)+1)
        stream=extractor.create_stream()
        stream.accept_waveform(16000,clip)
        stream.input_finished()
        vector=None
        if len(clip)>=16000 and extractor.is_ready(stream):
            emb=np.asarray(extractor.compute(stream),dtype='<f4')
            norm=np.linalg.norm(emb)
            if norm>0:vector=(emb/norm).astype('<f4').tobytes()
        wav=io.BytesIO()
        with wave.open(wav,'wb') as out:
            out.setparams((1,2,16000,0,'NONE','not compressed'))
            out.writeframes((clip*32767).astype('<i2').tobytes())
        try:
            text=transcribe(wav.getvalue(),'.wav',language)
        except TranscriptionError:
            text=''
        result.append((speaker,float(turn.start),float(turn.end),text,vector))
    if not result:raise ValueError('Audio sin turnos utilizables.')
    return result


def guess(vector,references):
    import numpy as np
    if vector is None:return ''
    scores={}
    for name,example in references:
        score=float(np.frombuffer(vector,'<f4')@np.frombuffer(example,'<f4'))
        scores[name]=max(score,scores.get(name,-1))
    ranked=sorted(scores,key=scores.get,reverse=True)
    if ranked and scores[ranked[0]]>=0.65 and (len(ranked)==1 or scores[ranked[0]]-scores[ranked[1]]>=0.08):
        return ranked[0]
    return ''


def register(app,database):
    def connect():
        db=sqlite3.connect(database,timeout=30)
        db.row_factory=sqlite3.Row
        return db
    with closing(connect()) as db,db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS voice_jobs(digest TEXT PRIMARY KEY,status TEXT NOT NULL,count INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS voice_turns(digest TEXT,speaker INTEGER,start REAL,end REAL,text TEXT,vector BLOB);
        CREATE INDEX IF NOT EXISTS turns_digest ON voice_turns(digest);
        CREATE TABLE IF NOT EXISTS voice_names(digest TEXT,speaker INTEGER,name TEXT NOT NULL,PRIMARY KEY(digest,speaker));
        CREATE TRIGGER IF NOT EXISTS new_voice_job AFTER UPDATE OF status ON recordings
            WHEN NEW.status='done' BEGIN INSERT OR IGNORE INTO voice_jobs(digest,status) VALUES(NEW.digest,'queued'); END;
        UPDATE voice_jobs SET status='queued' WHERE status='running';
        """)
    def worker():
        while True:
            job=None
            try:
                with closing(connect()) as db,db:
                    job=db.execute("""SELECT r.digest,r.wav,r.extension,r.language,j.count FROM voice_jobs j
                        JOIN recordings r USING(digest) WHERE j.status='queued' ORDER BY j.rowid LIMIT 1""").fetchone()
                    if job:db.execute("UPDATE voice_jobs SET status='running' WHERE digest=?",(job['digest'],))
                if job:
                    turns=analyze_audio(job['wav'],job['extension'],job['language'],job['count'])
                    with closing(connect()) as db,db:
                        db.execute('DELETE FROM voice_turns WHERE digest=?',(job['digest'],))
                        db.execute('DELETE FROM voice_names WHERE digest=?',(job['digest'],))
                        db.executemany('INSERT INTO voice_turns VALUES(?,?,?,?,?,?)',[(job['digest'],*t) for t in turns])
                        db.execute("UPDATE voice_jobs SET status='done' WHERE digest=?",(job['digest'],))
                    continue
            except Exception:
                logging.exception('Análisis de hablantes')
                if job:
                    with closing(connect()) as db,db:
                        db.execute("UPDATE voice_jobs SET status='failed' WHERE digest=?",(job['digest'],))
            time.sleep(2)

    @app.route('/grabaciones/<digest>/voces',methods=['GET','POST'])
    def voices(digest):
        with closing(connect()) as db,db:
            rec=db.execute('SELECT title,status,contact,owner FROM recordings WHERE digest=?',(digest,)).fetchone()
            if rec is None:abort(404)
            job=db.execute('SELECT status FROM voice_jobs WHERE digest=?',(digest,)).fetchone()
            if request.method=='POST':
                count=request.form.get('count','0')
                if not count.isdecimal() or not 0<=int(count)<=12 or rec['status']!='done':abort(400)
                if job is None or job[0] not in ('running','queued'):
                    db.execute('INSERT OR REPLACE INTO voice_jobs VALUES(?,?,?)',(digest,'queued',int(count)))
                return redirect(url_for('voices',digest=digest),303)
            rows=db.execute('SELECT * FROM voice_turns WHERE digest=? ORDER BY start',(digest,)).fetchall()
            refs=db.execute("""SELECT n.name,t.vector FROM voice_names n JOIN voice_turns t USING(digest,speaker)
                WHERE t.vector IS NOT NULL AND t.digest<>?""",(digest,)).fetchall()
            labels=dict(db.execute('SELECT speaker,name FROM voice_names WHERE digest=?',(digest,)).fetchall())
            best={}
            for t in rows:
                if t['vector'] and (t['speaker'] not in best or t['end']-t['start']>best[t['speaker']][0]):
                    best[t['speaker']]=(t['end']-t['start'],t['vector'])
            suggestions={sp:guess(v[1],refs) for sp,v in best.items() if sp not in labels}
            display={r[0]:r[1] for r in db.execute('SELECT speaker,name FROM effective_voices WHERE digest=? AND name IS NOT NULL',(digest,))}
        return render_template('voces.html',rec=rec,digest=digest,rows=rows,labels=labels,
                               display=display,suggestions=suggestions,status=job[0] if job else 'sin analizar')

    @app.post('/grabaciones/<digest>/voces/<int:speaker>')
    def name_voice(digest,speaker):
        name=request.form.get('name','').strip()
        if len(name)>80:abort(400)
        with closing(connect()) as db,db:
            if not db.execute('SELECT 1 FROM voice_turns WHERE digest=? AND speaker=?',(digest,speaker)).fetchone():abort(404)
            if name:
                db.execute('INSERT OR REPLACE INTO voice_names VALUES(?,?,?)',(digest,speaker,name))
            else:
                db.execute('DELETE FROM voice_names WHERE digest=? AND speaker=?',(digest,speaker))
            db.execute('DELETE FROM analyses WHERE digest=?',(digest,))
        return redirect(url_for('voices',digest=digest),303)
    Thread(target=worker,daemon=True,name='hablantes').start()
