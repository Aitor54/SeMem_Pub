"""Prueba de aceptación de búsqueda, identificación, avisos y restauración en Windows."""
import argparse
import ctypes
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import wave
import zipfile
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from bs4 import BeautifulSoup
from verificar import install_package,read_shortcut,start_application,stop_application


def wait_db(db,query,minimum=1,timeout=250):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        with closing(sqlite3.connect(db,timeout=30)) as conn:rows=conn.execute(query).fetchall()
        if len(rows)>=minimum:return rows
        time.sleep(1)
    raise AssertionError('Sin resultado: '+query)


def voices(root):
    env=os.environ|{'SEMEM_TEST_AUDIO':str(root)}
    cmd="""
    Add-Type -AssemblyName System.Speech
    $s=New-Object System.Speech.Synthesis.SpeechSynthesizer
    $s.SelectVoice('Microsoft Helena Desktop')
    $s.SetOutputToWaveFile((Join-Path $env:SEMEM_TEST_AUDIO 'a.wav'))
    $s.Speak('Mañana por la mañana llevaré el vehículo al taller. El mecánico cambiará las ruedas y revisará los frenos.')
    $s.SetOutputToNull()
    $s.SetOutputToWaveFile((Join-Path $env:SEMEM_TEST_AUDIO 'c.wav'))
    $s.Speak('El jueves tenemos una cita para revisar el calendario de entregas. Después prepararemos la documentación pendiente.')
    $s.SetOutputToNull()
    $s.SelectVoice('Microsoft Zira Desktop')
    $s.SetOutputToWaveFile((Join-Path $env:SEMEM_TEST_AUDIO 'b.wav'))
    $s.Speak('The shipment will be delivered to the warehouse on Friday afternoon. We have already packed all the boxes.')
    $s.Dispose()
    """
    subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],env=env,check=True)
    with wave.open(str(root/'a.wav')) as a,wave.open(str(root/'b.wav')) as b:
        assert a.getparams()[:3]==b.getparams()[:3]
        params=a.getparams();silence=bytes(a.getframerate()*a.getsampwidth()*a.getnchannels())
        ab=[a.readframes(a.getnframes()),b.readframes(b.getnframes())]
    with wave.open(str(root/'conversacion.wav'),'wb') as out:
        out.setparams(params)
        for v in ab*2:out.writeframes(v+silence)


def verify(args):
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    archive=Path(__file__).resolve().parents[1]/'dist/SeMem_Pub-0.10.0-Windows-x64.zip'
    with TemporaryDirectory(prefix='SeMem funciones ') as tmp:
        root=Path(tmp);pkg=root/'zip';local=root/'local';roaming=root/'roaming'
        with zipfile.ZipFile(archive) as z:z.extractall(pkg)
        env=os.environ|{'LOCALAPPDATA':str(local),'APPDATA':str(roaming)}
        install_package(pkg,env,False)
        menu=roaming/'Microsoft/Windows/Start Menu/Programs'
        link=read_shortcut(menu/'Segunda Memoria (prototipo).lnk',env)
        cfg=local/'SeMem_Pub/config.json';data=Path(json.loads(cfg.read_text('utf-8'))['data_dir']);db=data/'archivo.sqlite3'
        copies=root/'copias';server=link|{'arguments':link['arguments']+' --servidor --copias '+subprocess.list2cmdline([str(copies)])}
        def tool(*cmd,check=True):
            return subprocess.run([link['target'],str(Path(link['directory'])/'servidor.py'),*cmd,'--destino',str(copies)],
                                  env=env,capture_output=True,check=check)
        def csrf(url):
            return BeautifulSoup(requests.get(url).text,'html.parser').select_one('input[name=token]')['value']
        proc,url=start_application(server,env)
        try:
            assert url.endswith(':18745/')
            voices(root)
            with (root/'conversacion.wav').open('rb') as f:
                r=requests.post(url+'importar',data={'token':csrf(url),'language':'auto'},files={'audio':('Conversación ficticia.wav',f,'audio/wav')})
            r.raise_for_status()
            wait_db(db,"SELECT digest FROM recordings WHERE status='done'")
            wait_db(db,"SELECT digest FROM voice_jobs WHERE status IN ('done','failed')")
            with closing(sqlite3.connect(db)) as conn:
                digest,=conn.execute("SELECT digest FROM recordings").fetchone()
                turns=conn.execute("SELECT speaker,start,end,text FROM voice_turns ORDER BY start").fetchall()
            print('Turnos sintéticos:',[(s,round(a,1),round(b,1)) for s,a,b,t in turns],flush=True)
            assert len({t[0] for t in turns})==2 and all(t[3] for t in turns),turns
            with wave.open(str(root/'a.wav')) as a,wave.open(str(root/'b.wav')) as b:
                first=a.getnframes()/a.getframerate()
                cycle=first+b.getnframes()/b.getframerate()+2
            def voice_a(start,end):
                return sum(max(0,min(end,shift+first)-max(start,shift)) for shift in (0,cycle))
            ids=sorted({t[0] for t in turns})
            covered=sum(end-start for _,start,end,_ in turns)
            correct=max(sum(voice_a(start,end) if sp==candidate else end-start-voice_a(start,end)
                            for sp,start,end,_ in turns) for candidate in ids)
            print('Asignación temporal sobre los turnos detectados:',round(correct/covered,3),flush=True)
            assert correct/covered>0.75
            route=url+'grabaciones/'+digest+'/voces'
            sp=turns[0][0];requests.post(route+'/'+str(sp),data={'name':'Voz de muestra A','token':csrf(route)}).raise_for_status()
            assert 'Voz de muestra A' in requests.get(route).text
            # A different utterance from the same synthetic voice should suggest the confirmed label.
            with (root/'c.wav').open('rb') as f:
                requests.post(url+'importar',data={'token':csrf(url),'language':'es'},files={'audio':('Prueba hablante.wav',f,'audio/wav')}).raise_for_status()
            other=wait_db(db,"SELECT j.digest FROM voice_jobs j JOIN recordings USING(digest) WHERE title='Prueba hablante.wav' AND j.status='done'")[0][0]
            assert 'Coincidencia estimada: Voz de muestra A' in requests.get(url+'grabaciones/'+other+'/voces').text
            with closing(sqlite3.connect(db)) as conn,conn:
                conn.execute("INSERT INTO channels(id,kind,label,options,since,enabled) VALUES('demo','Correo','Buzón ficticio','{}',0,0)")
                seed=[('f1','Asunto A','El médico ha recetado un fármaco para reducir la fiebre.'),
                      ('f2','Asunto B','Los albañiles colocaron ladrillos para construir el muro.')]
                conn.executemany("INSERT INTO messages VALUES(?,'Correo','demo','h',?,'Autor ficticio',1,?)",seed)
            result=BeautifulSoup(requests.get(url+'buscar',params={'q':'tratamiento para bajar la temperatura corporal'}).text,'html.parser')
            assert result.select_one('article a').get('href')=='/mensajes/f1',result.get_text()
            print('E5 recuperó el correo clínico por paráfrasis y lo enlazó a la fuente.',flush=True)
            if args.adb:
                from prueba_android import check_android
                check_android(root,url,db,args.adb,args.adb_port,args.serial,args.reiniciar_emulador)
            assert list(copies.glob('SeMem-*/manifest.json'))
            subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(pkg/'Servidor.ps1'),
                            '-Accion','copiar','-DestinoCopias',str(copies)],env=env,check=True)
            snapshot=max(copies.glob('SeMem-*'),key=lambda p:p.stat().st_mtime_ns)
            assert tool('restaurar','--config',str(cfg),'--copia',str(snapshot),check=False).returncode
        finally:stop_application(proc)
        new=root/'restaurado';cfg2=root/'config-restaurada.json'
        cfg2.write_text(json.dumps({'data_dir':str(new),'language':'es'}),'utf-8')
        bad=root/'copia-alterada';shutil.copytree(snapshot,bad)
        with (bad/'archivo.sqlite3').open('ab') as f:f.write(b'damaged')
        assert tool('restaurar','--config',str(cfg2),'--copia',str(bad),check=False).returncode
        assert not (new/'archivo.sqlite3').exists()
        new.mkdir(exist_ok=True)
        (new/'archivo.sqlite3').write_bytes(b'archivo ficticio danado')
        tool('restaurar','--config',str(cfg2),'--copia',str(snapshot))
        assert any(p.read_bytes()==b'archivo ficticio danado' for p in copies.glob('Danado-*/archivo.sqlite3'))
        args2=subprocess.list2cmdline([str(Path(link['directory'])/'app.py'),'--config',str(cfg2),'--servidor','--copias',str(root/'copias-nuevas')])
        proc,url=start_application(link|{'arguments':args2},env)
        try:
            assert 'Voz de muestra A' in requests.get(url+'grabaciones/'+digest+'/voces').text
            assert 'fármaco' in requests.get(url+'buscar',params={'q':'medicina'}).text
            with closing(sqlite3.connect(new/'archivo.sqlite3')) as conn:
                assert conn.execute('PRAGMA integrity_check').fetchone()==('ok',)
                if args.adb:assert conn.execute('SELECT COUNT(*) FROM reminders').fetchone()[0]>=1
            print('Servidor de copia restaurado y abierto con audios, nombres, búsqueda y datos conservados.',flush=True)
        finally:stop_application(proc)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--reiniciar-emulador',action='store_true');p.add_argument('--adb');p.add_argument('--adb-port',type=int,default=5037);p.add_argument('--serial',default='emulator-5554')
    verify(p.parse_args())
