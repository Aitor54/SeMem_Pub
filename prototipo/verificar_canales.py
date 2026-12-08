"""Prueba Windows del ZIP con buzón TLS y almacén de WhatsApp ficticios."""
import ctypes
import json
import os
import socketserver
import sqlite3
import ssl
import subprocess
import threading
import time
import zipfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from tempfile import TemporaryDirectory

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from playwright.sync_api import sync_playwright

from verificar import install_package, read_shortcut, start_application, stop_application
from verificar_flujo import wait_for_rows


def mailbox(root, raw):
    key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,"localhost")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(now-timedelta(minutes=1)).not_valid_after(now+timedelta(days=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost')]),False)
            .add_extension(x509.BasicConstraints(ca=True,path_length=None),True).sign(key,hashes.SHA256()))
    (root/'cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (root/'key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(root/'cert.pem',root/'key.pem')

    class Session(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b'* OK Test IMAP\r\n')
            for line in self.rfile:
                tag,command = line.rstrip().split(b' ',1)
                if command.startswith(b'CAPABILITY'):
                    response=b'* CAPABILITY IMAP4rev1\r\n'
                elif command.startswith(b'LOGIN'):
                    response=b''
                elif command.startswith(b'EXAMINE'):
                    response=b'* 1 EXISTS\r\n* OK [UIDVALIDITY 17] Stable\r\n'
                elif command.startswith(b'UID SEARCH'):
                    response=b'* SEARCH 1\r\n'
                elif b'RFC822.SIZE' in command:
                    response=b'* 1 FETCH (UID 1 RFC822.SIZE %d)\r\n'%len(raw)
                elif b'BODY.PEEK[]' in command:
                    response=b'* 1 FETCH (UID 1 BODY[] {%d}\r\n'%len(raw)+raw+b')\r\n'
                elif command==b'LOGOUT':
                    self.wfile.write(b'* BYE goodbye\r\n'+tag+b' OK logout\r\n')
                    return
                else:
                    raise AssertionError('Operación IMAP inesperada')
                self.wfile.write(response+tag+b' OK done\r\n')

    server = socketserver.ThreadingTCPServer(('127.0.0.1',0),Session)
    server.socket=context.wrap_socket(server.socket,server_side=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    return server


def verify():
    assert not ctypes.windll.shell32.IsUserAnAdmin()
    archive=Path(__file__).resolve().parents[1]/'dist/SeMem_Pub-0.5.0-Windows-x64.zip'
    with TemporaryDirectory(prefix='SeMem canales ') as temp:
        root=Path(temp)
        env=os.environ|{'LOCALAPPDATA':str(root/'Local'),'APPDATA':str(root/'Roaming'),
                        'SSL_CERT_FILE':str(root/'cert.pem')}
        pkg=root/'Paquete'
        with zipfile.ZipFile(archive) as z:
            z.extractall(pkg)
        install_package(pkg,env,False)
        menu=root/'Roaming/Microsoft/Windows/Start Menu/Programs'
        assert (menu/'SeMem - Configurar correo y WhatsApp.lnk').is_file()
        shortcut=read_shortcut(menu/'Segunda Memoria (prototipo).lnk',env)
        runtime=Path(shortcut['target'])
        data=root/'Local/SeMem_Pub/Datos'
        database=data/'archivo.sqlite3'
        def script(code,*args):
            subprocess.run([runtime,'-X','utf8','-c',code,*args],env=env,cwd=shortcut['directory'],check=True)
        mail=EmailMessage()
        mail['Subject']='Entrega del presupuesto'
        mail['From']='Clara <clara@example.invalid>'
        mail['Message-ID']='<demo@example.invalid>'
        mail.set_content('Clara ya ha enviado por correo el presupuesto de ciento veinte euros.')
        server=mailbox(root,mail.as_bytes())
        proc,url=start_application(shortcut,env)
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                page=browser.new_page(locale='es-ES')
                page.goto(url)
                page.get_by_role('button',name='Transcribir grabación ficticia').click()
                budget_id=wait_for_rows(database,"SELECT id FROM tasks WHERE title LIKE '%presupuesto%'",1)[0][0]
                script("from credencial import store_password,password_for; store_password('demo','clave-ficticia'); assert password_for('demo')=='clave-ficticia'")
                with closing(sqlite3.connect(database)) as db,db:
                    opts=dict(host='localhost',port=server.server_address[1],user='demo',folders=['INBOX','Sent'])
                    db.execute('INSERT INTO channels(id,kind,label,options,since) VALUES(?,?,?,?,?)',('demo','Correo','Buzón de muestra',json.dumps(opts),0))
                updates=wait_for_rows(database,"SELECT task FROM evidence JOIN messages USING(digest) WHERE channel='Correo' AND kind='finalización comunicada'",1)
                assert updates==[(budget_id,)]
                with closing(sqlite3.connect(database)) as db,db:
                    assert db.execute("SELECT COUNT(*) FROM messages WHERE channel='Correo'").fetchone()[0]==1
                    db.execute("INSERT INTO channels(id,kind,label,options,since,enabled) VALUES('wa','WhatsApp','Chat de prueba','{}',0,0)")
                # Test at the linked device's documented read-only SQL boundary.
                store=root/'whatsapp-demo'
                store.mkdir()
                with closing(sqlite3.connect(store/'wacli.db')) as wa,wa:
                    wa.execute("""CREATE TABLE messages(chat_jid,msg_id,chat_name,sender_name,sender_jid,
                        from_me,ts,text,media_caption,revoked,deleted_for_me,media_type,mime_type,file_length,local_path)""")
                    wa.execute("INSERT INTO messages VALUES('demo@g.us','m1','Taller','Leo','demo@lid',0,1,?,NULL,0,0,NULL,NULL,NULL,NULL)",
                               ('Leo preparará los planos del almacén.',))
                ingest="""import sqlite3,sys; from pathlib import Path; from canales import whatsapp_index,voice_notes
db=sqlite3.connect(sys.argv[1]); db.row_factory=sqlite3.Row
wa=db.execute("SELECT * FROM channels WHERE id='wa'").fetchone()
whatsapp_index(db,wa,Path(sys.argv[2])); voice_notes(db,wa,Path(sys.argv[2])); db.close()"""
                script(ingest,str(database),str(store))
                plans=wait_for_rows(database,"SELECT task FROM evidence JOIN messages USING(digest) WHERE channel='WhatsApp' AND kind='compromiso'",1)
                assert len(plans)==1 and plans[0][0]!=budget_id
                with closing(sqlite3.connect(store/'wacli.db')) as wa,wa:
                    wa.execute("INSERT INTO messages VALUES('demo@g.us','m2','Taller','Leo','demo@lid',0,2,?,NULL,0,0,NULL,NULL,NULL,NULL)",('Ya los he preparado.',))
                script(ingest,str(database),str(store))
                script(ingest,str(database),str(store))
                assert wait_for_rows(database,"SELECT task FROM evidence JOIN messages USING(digest) WHERE channel='WhatsApp' AND kind='finalización comunicada'",1)==plans
                with closing(sqlite3.connect(store/'wacli.db')) as wa,wa:
                    wa.execute("INSERT INTO messages VALUES('compras@g.us','m3','Compras','Clara','demo@lid',0,3,?,NULL,0,0,NULL,NULL,NULL,NULL)",
                               ('Clara ya ha enviado el presupuesto definitivo al taller.',))
                script(ingest,str(database),str(store))
                together=wait_for_rows(database,"SELECT DISTINCT channel FROM analysis_sources JOIN evidence USING(digest) WHERE task="+str(budget_id),3)
                assert {r[0] for r in together}=={'Grabación','Correo','WhatsApp'}
                # A fixture stored by the paired device exercises the real Whisper pipeline.
                import shutil
                shutil.copyfile(pkg/'payload/ejemplo.wav',store/'voz.wav')
                with closing(sqlite3.connect(store/'wacli.db')) as wa,wa:
                    wa.execute("""INSERT INTO messages VALUES('audio@g.us','v1','Audio','Clara','demo@lid',
                               0,4,NULL,NULL,0,0,'audio','audio/wav',?,'voz.wav')""",((store/'voz.wav').stat().st_size,))
                script(ingest,str(database),str(store))
                wait_for_rows(database,"SELECT digest FROM messages JOIN analyses USING(digest) WHERE title LIKE 'Nota de voz%' AND transcript LIKE '%presupuesto%' AND summary<>''",1)
                page.goto(url+'tareas')
                for name in ['Correo · Buzón de muestra','WhatsApp · Chat de prueba']:
                    page.get_by_role('link',name=name,exact=False).first.click()
                    assert page.locator('article blockquote').is_visible()
                    page.go_back()
                with closing(sqlite3.connect(database)) as db:
                    assert db.execute('SELECT COUNT(*) FROM messages').fetchone()==(5,)
                    assert db.execute('SELECT COUNT(*) FROM tasks').fetchone()==(3,)
                browser.close()
            print('OK · audio → tarea → confirmación IMAP/TLS; WhatsApp → nueva tarea → actualización del mismo hilo; deduplicación y enlaces en la web.')
        finally:
            stop_application(proc)
            server.shutdown()
            server.server_close()


if __name__=='__main__':
    verify()
