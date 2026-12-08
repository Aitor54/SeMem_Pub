"""Copias SQLite consistentes, verificables y restaurables con el servidor parado."""
import argparse
import hashlib
import json
import logging
from plataforma import lock as lock_file_handle
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

DB='archivo.sqlite3'


def checksum(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def read_db(path):
    return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=60)


def integrity(db):
    if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
        raise ValueError('SQLite no ha validado la integridad de la copia.')
    required={'recordings','analyses','tasks','evidence','messages'}
    if not required.issubset({r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}):
        raise ValueError('El archivo no corresponde a una instalación de Segunda Memoria.')


def backup(database, destination):
    destination.mkdir(parents=True,exist_ok=True)
    created=datetime.now(timezone.utc)
    name='SeMem-'+created.strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    with TemporaryDirectory(dir=destination,prefix='.preparando-') as tmp:
        folder=Path(tmp)/name
        folder.mkdir()
        target=folder/DB
        with closing(read_db(database)) as source,closing(sqlite3.connect(target)) as copy:
            source.backup(copy,pages=256,sleep=0.1)
            integrity(copy)
        metadata={'format':1,'created':created.isoformat(),'sha256':checksum(target),'bytes':target.stat().st_size}
        (folder/'manifest.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
        final=destination/name
        folder.rename(final)
    return final


def restore(folder,data_dir,destination):
    manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
    src=folder/DB
    if manifest.get('format')!=1 or src.stat().st_size!=manifest['bytes'] or checksum(src)!=manifest['sha256']:
        raise ValueError('Copia incompleta o huella SHA-256 incorrecta.')
    data_dir.mkdir(parents=True,exist_ok=True)
    target=data_dir/DB
    with (data_dir/'aplicacion.lock').open('a+b') as lock,closing(read_db(src)) as source:
        lock.seek(0)
        try:lock_file_handle(lock)
        except OSError:raise ValueError('Cierra el servidor y la aplicación antes de restaurar.') from None
        integrity(source)
        if src.resolve()==target.resolve():raise ValueError('Origen y destino coinciden.')
        with TemporaryDirectory(dir=data_dir,prefix='.restaurar-') as tmp:
            stage=Path(tmp)/DB
            with closing(sqlite3.connect(stage)) as staged:
                source.backup(staged)
                integrity(staged)
            if target.exists():
                try:
                    backup(target,destination)
                except (sqlite3.DatabaseError,ValueError):
                    # A damaged live database still deserves a recoverable byte-for-byte copy.
                    damaged=destination/('Danado-'+uuid.uuid4().hex)
                    damaged.mkdir(parents=True)
                    for suffix in ('','-wal','-shm','-journal'):
                        old=Path(str(target)+suffix)
                        if old.is_file():
                            saved=damaged/old.name
                            shutil.copyfile(old,saved)
                            if checksum(old)!=checksum(saved):raise IOError('Copia de rescate no válida')
            # The archived snapshot is fully checkpointed. Stale WAL/journals must
            # never be replayed over a replacement database.
            sidecars=[]
            try:
                for suffix in ('-wal','-shm','-journal'):
                    old=Path(str(target)+suffix)
                    if old.exists():
                        safe=Path(tmp)/old.name
                        old.replace(safe)
                        sidecars.append((safe,old))
                stage.replace(target)
            except OSError:
                for safe,old in reversed(sidecars):safe.replace(old)
                raise


def automatic(database,dest):
    state=database.parent/'estado-copias.json'
    def run():
        while True:
            try:
                last=json.loads(state.read_text('utf-8')) if state.is_file() else {}
                if (time.time()-last.get('last',0)>=86400 or last.get('dir')!=str(dest)
                        or not (dest/last.get('snapshot','')/'manifest.json').is_file()):
                    created=backup(database,dest)
                    temp=state.with_suffix('.tmp')
                    temp.write_text(json.dumps({'last':time.time(),'dir':str(dest),'snapshot':created.name}),encoding='utf-8')
                    temp.replace(state)
            except Exception:
                logging.exception('No se pudo completar la copia automática')
            time.sleep(300)
    Thread(target=run,daemon=True,name='copias-servidor').start()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['copiar','restaurar'])
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--destino',type=Path,required=True)
    parser.add_argument('--copia',type=Path)
    args=parser.parse_args()
    data=Path(json.loads(args.config.read_text('utf-8'))['data_dir'])
    if args.action=='copiar':print(backup(data/DB,args.destino))
    elif args.copia:restore(args.copia,data,args.destino)
    else:parser.error('Indica --copia para restaurar.')
