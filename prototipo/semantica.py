"""Búsqueda semántica local multilingüe sobre la evidencia y las tareas."""
import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Lock

from flask import render_template, request

MODELS = Path(__file__).with_name('modelos')
VERSION = 'multilingual-e5-small-q8-v1'
_lock = Lock()
_engine = None


def encode(texts, prefix):
    global _engine
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    if _engine is None:
        tokenizer = Tokenizer.from_file(str(MODELS/'tokenizer.json'))
        tokenizer.enable_truncation(max_length=256)
        tokenizer.enable_padding(pad_id=1,pad_token='<pad>')
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=3
        _engine=(tokenizer,ort.InferenceSession(str(MODELS/'e5.onnx'),opts,providers=['CPUExecutionProvider']))
    tokenizer,session=_engine
    batch=tokenizer.encode_batch([prefix+t for t in texts])
    ids=np.asarray([t.ids for t in batch],dtype=np.int64)
    mask=np.asarray([t.attention_mask for t in batch],dtype=np.int64)
    params={'input_ids':ids,'attention_mask':mask,'token_type_ids':np.zeros_like(ids)}
    hidden=session.run(None,{v.name:params[v.name] for v in session.get_inputs()})[0]
    pooled=(hidden*mask[:,:,None]).sum(axis=1)/mask.sum(axis=1)[:,None]
    return (pooled/np.maximum(np.linalg.norm(pooled,axis=1,keepdims=True),1e-12)).astype('<f4')


def search(database, query, channel="", person="", since="", until=""):
    import numpy as np
    with _lock, closing(sqlite3.connect(database,timeout=30)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS semantic_chunks
            (source TEXT, part INTEGER, version TEXT, chunk TEXT, vector BLOB, PRIMARY KEY(source,part))""")
        # Close each read cursor before model inference so ingestion can continue.
        def documents():
            last=''
            while True:
                batch=db.execute("""SELECT * FROM (
                    SELECT r.digest AS source,r.title,r.transcript,r.channel,m.author AS person,
                    coalesce(m.sent,a.captured,a.imported) AS stamp FROM analysis_sources r LEFT JOIN messages m USING(digest)
                    LEFT JOIN recordings a USING(digest) WHERE r.status='done'
                    UNION ALL SELECT 'turn/'||v.digest||'/'||v.rowid,a.title,v.text,'Grabación',n.name,coalesce(a.captured,a.imported)
                    FROM voice_turns v JOIN recordings a USING(digest) LEFT JOIN effective_voices n USING(digest,speaker) WHERE v.text<>''
                    UNION ALL SELECT 'task/'||t.id,t.title,t.title||' '||COALESCE(
                    (SELECT content FROM task_notes WHERE task=t.id ORDER BY id DESC LIMIT 1),''),'Tarea',NULL,NULL FROM tasks t
                    ) WHERE source>? AND (?='' OR channel=?) AND (?='' OR instr(lower(person),lower(?))>0)
                    AND (?='' OR date(stamp,'unixepoch','localtime')>=?) AND (?='' OR date(stamp,'unixepoch','localtime')<=?)
                    ORDER BY source LIMIT 32""",(last,channel,channel,person,person,since,since,until,until)).fetchall()
                if not batch:return
                yield from batch
                last=batch[-1][0]
        scores=[]
        needle=encode([query],'query: ')[0]
        for source,title,body,source_channel,author,stamp in documents():
            version=hashlib.sha256((VERSION+'\0'+title+'\0'+body).encode()).hexdigest()
            cached=db.execute('SELECT chunk,vector FROM semantic_chunks WHERE source=? AND version=? ORDER BY part',
                              (source,version)).fetchall()
            if not cached:
                words=body.split()
                pieces=[' '.join(words[i:i+120]) for i in range(0,len(words),100)]
                for start in range(0,len(pieces),12):
                    texts=pieces[start:start+12]
                    vecs=encode([title+' '+v for v in texts],'passage: ')
                    cached.extend((chunk,vec.tobytes()) for chunk,vec in zip(texts,vecs))
                with db:
                    db.execute('DELETE FROM semantic_chunks WHERE source=?',(source,))
                    db.executemany('INSERT INTO semantic_chunks VALUES(?,?,?,?,?)',
                                   [(source,idx,version,chunk,raw) for idx,(chunk,raw) in enumerate(cached)])
            if cached:
                score,best=max((float(needle@np.frombuffer(raw,'<f4')),chunk) for chunk,raw in cached)
                if score>=0.835:
                    scores.append((score,source,title,best,source_channel))
        return sorted(scores,reverse=True)[:12]


def register(app,database):
    @app.get('/buscar')
    def semantic_search():
        query=request.args.get('q','').strip()[:500]
        filters={k:request.args.get(k,'').strip()[:100] for k in ('channel','person','since','until')}
        results=search(database,query,**filters) if query else []
        with closing(sqlite3.connect(database)) as db:
            times={s:db.execute('SELECT start FROM voice_turns WHERE rowid=? AND digest=?',(s.split('/')[2],s.split('/')[1])).fetchone()[0]
                   for _,s,*_ in results if s.startswith('turn/')}
        return render_template('buscar.html',query=query,results=results,times=times)
