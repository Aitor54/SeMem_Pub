"""Instrumentación Android: APK público y servidor local, ambos con datos ficticios."""
import base64
import http.client
import json
import re
import socketserver
import sqlite3
import ssl
import subprocess
import threading
import time
from contextlib import closing
from datetime import datetime,timedelta,timezone
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

import requests
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


def check_android(root,url,db_path,adb,port,serial,reboot=False):
    if not serial.startswith('emulator-'):raise ValueError('Esta prueba requiere un emulador aislado.')
    def device(*args):
        return subprocess.check_output([adb,'-P',str(port),'-s',serial,*args],text=True,timeout=110)
    assert device('shell','getprop','ro.kernel.qemu').strip()=='1'
    page=requests.get(url+'movil/avisos').text
    token=re.search(r'name="token" value="([^"]+)',page)[1]
    result=requests.post(url+'movil/avisos',data={'token':token})
    code=re.search(r'<strong>([^<]+)</strong>',result.text)[1]
    assert requests.post(url+'api/movil/enlazar',json={'code':'invalido'}).status_code==403
    assert requests.get(url+'api/movil/avisos').status_code==401
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'demo.prueba.ts.net')])
    now=datetime.now(timezone.utc)
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(7)
          .not_valid_before(now-timedelta(days=365)).not_valid_after(now+timedelta(days=365))
          .add_extension(x509.SubjectAlternativeName([x509.DNSName('demo.prueba.ts.net')]),False)
          .add_extension(x509.BasicConstraints(ca=True,path_length=None),True).sign(key,hashes.SHA256()))
    (root/'fixture-cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (root/'fixture-key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(root/'fixture-cert.pem',root/'fixture-key.pem')
    endpoint=urlsplit(url)
    class Proxy(socketserver.BaseRequestHandler):
        def handle(self):
            self.request.settimeout(30)
            h=b''
            while b'\r\n\r\n' not in h and len(h)<8192:
                packet=self.request.recv(1024)
                if not packet:return
                h+=packet
            if not h.startswith(b'CONNECT demo.prueba.ts.net:8443 '):return
            self.request.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
            with tls.wrap_socket(self.request,server_side=True) as secure:Handler(secure,self.client_address,self.server)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def forward(self):
            assert self.path.startswith('/api/movil/')
            content=self.rfile.read(int(self.headers.get('Content-Length',0)))
            conn=http.client.HTTPConnection('127.0.0.1',endpoint.port,timeout=15)
            headers={k:self.headers[k] for k in ('Content-Type','Authorization') if k in self.headers}
            conn.request(self.command,self.path,body=content,headers=headers)
            response=conn.getresponse();body=response.read();conn.close()
            if response.status==201:
                with closing(sqlite3.connect(db_path,timeout=30)) as db,db:
                    ident=db.execute("INSERT INTO tasks(title) VALUES('Entrega ficticia del taller')").lastrowid
                    rec=db.execute("SELECT digest,transcript FROM recordings WHERE status='done' LIMIT 1").fetchone()
                    db.execute("INSERT OR REPLACE INTO analyses VALUES(?,?,?,'')",(*rec,'Resumen ficticio para el emulador.'))
                due=datetime.fromtimestamp(time.time()+7).isoformat(timespec='seconds')
                requests.post(url+f'tareas/{ident}/recordatorio',data={'token':token,'due':due}).raise_for_status()
                if reboot:
                    later=datetime.fromtimestamp(time.time()+85).isoformat(timespec='seconds')
                    requests.post(url+f'tareas/{ident}/recordatorio',data={'token':token,'due':later}).raise_for_status()
            self.send_response(response.status);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
        do_GET=do_POST=forward
    with socketserver.ThreadingTCPServer(('127.0.0.1',0),Proxy) as proxy:
        threading.Thread(target=proxy.serve_forever,daemon=True).start()
        try:
            output=device('shell','am','instrument','-w','-e','cert',base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode(),
                          '-e','proxy',str(proxy.server_address[1]),'-e','code',code,
                          'es.semem.publica.pruebas/es.semem.publica.EnsayoAvisos')
            if 'resultado=OK:' not in output:raise AssertionError(output)
            print('Android 14: emparejamiento HTTPS, resumen y recordatorio publicados, cursor y trabajo persistente.',flush=True)
        finally:proxy.shutdown()
    assert requests.post(url+'api/movil/enlazar',json={'code':code}).status_code==403
    if reboot:
        with closing(sqlite3.connect(db_path)) as db:
            rid=db.execute('SELECT id FROM reminders ORDER BY due DESC LIMIT 1').fetchone()[0]
        device('shell','svc','wifi','disable');device('shell','svc','data','disable')
        try:
            boot=device('shell','cat','/proc/sys/kernel/random/boot_id').strip()
            device('reboot')
            device('wait-for-device')
            limit=time.monotonic()+210
            while time.monotonic()<limit:
                try:
                    ready=device('shell','getprop','sys.boot_completed').strip()=='1' and device('shell','cat','/proc/sys/kernel/random/boot_id').strip()!=boot
                except subprocess.CalledProcessError:
                    ready=False
                if ready:
                    device('shell','wm','dismiss-keyguard')
                    dump=device('shell','dumpsys','notification','--noredact')
                    if f'tag=tarea-{rid}' in dump or f'|tarea-{rid}|' in dump:break
                time.sleep(2)
            else:raise AssertionError('No apareció el recordatorio tras reiniciar sin red')
            print('Android 14: recordatorio entregado después de reiniciar sin red.',flush=True)
        finally:
            device('shell','svc','wifi','enable');device('shell','svc','data','enable')
