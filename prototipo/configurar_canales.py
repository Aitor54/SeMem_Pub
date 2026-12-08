"""Asistente de cuentas local. Se ejecuta en la consola del usuario del PC."""
import getpass
import imaplib
import json
import os
import sqlite3
import ssl
import subprocess
import time
import uuid
from contextlib import closing
from pathlib import Path

from canales import WACLI, ok, schema
from credencial import store_password
from teams import TeamsError


def configure():
    config = Path(os.environ['LOCALAPPDATA'])/'SeMem_Pub/config.json'
    directory = Path(json.loads(config.read_text(encoding='utf-8'))['data_dir'])
    with closing(sqlite3.connect(directory/'archivo.sqlite3',timeout=30)) as db:
        schema(db)
        accounts = db.execute('SELECT id,label,kind,enabled FROM channels ORDER BY rowid').fetchall()
        for idx,(_,label,kind,enabled) in enumerate(accounts,1):
            print(f'{idx}. {label} · {kind} ·', 'activa' if enabled else 'en pausa')
        print('C: añadir correo IMAP    W: vincular WhatsApp    T: conectar Teams    Número: gestionar cuenta')
        choice = input('Elige una opción (Intro para salir): ').strip().lower()
        if not choice:
            return
        if choice.isdigit() and 1 <= int(choice) <= len(accounts):
            identifier,label,kind,enabled = accounts[int(choice)-1]
            action = input('P: pausar   A: reactivar   R: renovar autorización: ').strip().lower()
            if action in ('p','a'):
                with db:
                    db.execute('UPDATE channels SET enabled=? WHERE id=?',(action=='a',identifier))
                return
            if action!='r':
                return
            if enabled:
                print('Pausa primero la cuenta y espera a que termine la sincronización en curso.')
                return
            since, = db.execute('SELECT since FROM channels WHERE id=?',(identifier,)).fetchone()
        elif choice in ('w','c','t'):
            identifier = uuid.uuid4().hex
            kind = {'w':'WhatsApp','c':'Correo','t':'Teams'}[choice]
            label = input('Nombre para identificar esta cuenta en Tareas: ').strip() or kind
            days = int(input('Importar los últimos cuántos días [7]: ').strip() or '7')
            if not 0 <= days <= 3650:
                raise ValueError('Intervalo no válido')
            since = int(time.time()) - days*86400
        else:
            return
        options = {}
        if kind == 'Teams':
            from teams import configure as configure_teams
            options = configure_teams(identifier)
        elif kind == 'Correo':
            host = input('Servidor IMAP con TLS [imap.gmail.com]: ').strip() or 'imap.gmail.com'
            user = input('Dirección de correo: ').strip()
            password = getpass.getpass('Contraseña de aplicación o credencial IMAP: ')
            with imaplib.IMAP4_SSL(host,993,ssl_context=ssl.create_default_context(),timeout=30) as client:
                ok(client.login(user,password))
                print('Carpetas que ofrece el servidor:')
                for folder in ok(client.list()) or []:
                    print(folder.decode('ascii',errors='replace'))
                print('Para incluir enviados elige también su carpeta. En Gmail puedes elegir solo la carpeta de todo el correo.')
                folders = [x.strip() for x in (input('Carpetas (separadas con |) [INBOX]: ') or 'INBOX').split('|') if x.strip()]
                if not folders:
                    raise ValueError('Se necesita una carpeta')
                for folder in folders:
                    ok(client.select('"'+folder.replace('\\','\\\\').replace('"','\\"')+'"',readonly=True))
            options = dict(host=host,port=993,user=user,folders=folders)
            store_password(identifier,password)
        else:
            store = directory/'whatsapp'/identifier
            store.mkdir(parents=True,exist_ok=True)
            print('En WhatsApp abre Dispositivos vinculados y escanea el QR con la cuenta elegida.')
            subprocess.run([WACLI,'--store',store,'auth','--idle-exit','5s'],check=True)
        with db:
            db.execute("""INSERT INTO channels(id,kind,label,options,since) VALUES(?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET options=excluded.options,enabled=1,error=''""",
                (identifier,kind,label,json.dumps(options),since))
        print('Cuenta preparada. Abre Segunda Memoria y consulta Correo, WhatsApp y Teams.')


if __name__=='__main__':
    try:
        configure()
    except TeamsError as error:
        print(error)
    except Exception as error:
        print('Configuración incompleta. Revisa los datos y la conexión.',type(error).__name__)
    input('Intro para cerrar.')
