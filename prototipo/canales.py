import os
"""Fuentes de texto de la edición pública. Cada cuenta tiene su propio cursor."""
import email
import hashlib
import imaplib
import json
import re
import sqlite3
import ssl
import subprocess
import time
from contextlib import closing
from datetime import datetime, timezone
from email import policy
from html.parser import HTMLParser
from pathlib import Path
from threading import Event, Lock, Thread
from tempfile import TemporaryDirectory

WACLI = (Path(__file__).with_name("wacli.exe") if os.name=="nt" else "wacli")
MAX_MAIL = 16 * 1024 * 1024


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS channels(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT NOT NULL, options TEXT NOT NULL,
            since INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1, checked INTEGER, error TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS channel_cursor(
            account TEXT, folder TEXT, epoch TEXT, position INTEGER, PRIMARY KEY(account,folder));
        CREATE TABLE IF NOT EXISTS messages(
            digest TEXT PRIMARY KEY, channel TEXT NOT NULL, account TEXT NOT NULL, thread TEXT NOT NULL,
            title TEXT NOT NULL, author TEXT NOT NULL, sent INTEGER NOT NULL, transcript TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS voice_queue(
            account TEXT, chat TEXT, mid TEXT, title TEXT, author TEXT, sent INTEGER,
            extension TEXT, path TEXT, retry INTEGER DEFAULT 0, error TEXT DEFAULT '',
            PRIMARY KEY(account,chat,mid));
        CREATE VIEW IF NOT EXISTS analysis_sources AS
            SELECT digest,title,transcript,status,'Grabación' AS channel,rowid AS seq FROM recordings
            UNION ALL SELECT digest,title,transcript,'done',channel,rowid FROM messages;
    """)


class MailText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('style','script'):
            self.hidden += 1
        if tag in ('p','div','br','tr'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('style','script') and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def mail_message(raw, fallback):
    message = email.message_from_bytes(raw, policy=policy.default)
    part = message.get_body(preferencelist=('plain','html'))
    if part is None:
        return None
    content = part.get_content()
    if part.get_content_subtype() == 'html':
        parser = MailText()
        parser.feed(content)
        content = ''.join(parser.parts)
    # Quoted replies are evidence of an earlier message, not a fresh commitment.
    lines = []
    for line in content.splitlines():
        if re.match(r'^\s*(-- $|On .+ wrote:|El .+ escribió:|-{2,}\s*(Original Message|Mensaje original))',line,re.I):
            break
        if not line.lstrip().startswith('>'):
            lines.append(line)
    body = '\n'.join(lines).strip()
    if not body:
        return None
    subject = str(message.get('subject','(Sin asunto)'))
    address = str(message.get('from','(Remitente desconocido)'))
    name, mailbox = email.utils.parseaddr(address)
    author = name or mailbox or address
    msgid = str(message.get('message-id') or fallback)
    thread = str(message.get('references') or message.get('in-reply-to') or msgid).split()[0]
    try:
        sent = int(email.utils.parsedate_to_datetime(str(message['date'])).timestamp())
    except (TypeError, ValueError, OverflowError):
        sent = 0
    return (msgid,thread,subject,author,sent,body)


def save(db, account, item):
    if not item:
        return
    key,thread,title,author,sent,body = item
    digest = hashlib.sha256(json.dumps([account['id'],key],ensure_ascii=False).encode()).hexdigest()
    db.execute("""INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(digest) DO UPDATE SET transcript=excluded.transcript,title=excluded.title,
         author=excluded.author,sent=excluded.sent WHERE transcript<>excluded.transcript OR title<>excluded.title""",
        (digest,account['kind'],account['id'],thread,title,author,sent,f"{author}: {body}"))


def position(db, account, folder, epoch):
    row = db.execute("SELECT position FROM channel_cursor WHERE account=? AND folder=? AND epoch=?",
                     (account,folder,epoch)).fetchone()
    return row[0] if row else 0


def advance(db, account, folder, epoch, uid):
    db.execute("INSERT OR REPLACE INTO channel_cursor VALUES(?,?,?,?)",(account,folder,epoch,uid))


def ok(response):
    status,data = response
    if status != 'OK':
        raise ValueError("El servidor IMAP rechazó la operación")
    return data


def imap_sync(db, account, options, client):
    for folder in options['folders']:
        # Quoted, escaped mailbox name (modified UTF-7 can be entered for legacy servers).
        mailbox = '"' + folder.replace('\\','\\\\').replace('"','\\"') + '"'
        ok(client.select(mailbox, readonly=True))
        epoch = client.response('UIDVALIDITY')[1][0].decode('ascii')
        cursor = position(db,account['id'],folder,epoch)
        since = datetime.fromtimestamp(account['since'],timezone.utc)
        month = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()[since.month-1]
        date = f'{since.day:02}-{month}-{since.year}'
        data = ok(client.uid('SEARCH',None,'SINCE',date,'UID',f'{cursor+1}:*'))
        for uid in sorted(int(v) for v in data[0].split() if int(v)>cursor)[:100]:
            meta = ok(client.uid('FETCH',str(uid),'(RFC822.SIZE)'))
            sizes = re.findall(rb'RFC822.SIZE (\d+)', b' '.join(x for x in meta if isinstance(x,bytes)))
            with db:
                if not sizes and any(meta):
                    raise ValueError('Respuesta IMAP sin tamaño')
                if sizes and int(sizes[0]) <= MAX_MAIL:
                    response = ok(client.uid('FETCH',str(uid),'(BODY.PEEK[])'))
                    raw = next((v[1] for v in response if isinstance(v,tuple)),None)
                    if raw:
                        fallback = hashlib.sha256(raw).hexdigest()
                        save(db,account,mail_message(raw,fallback))
                advance(db,account['id'],folder,epoch,uid)


def whatsapp_index(db, account, store):
    uri = (store/'wacli.db').resolve().as_uri()+'?mode=ro'
    with closing(sqlite3.connect(uri,uri=True,timeout=10)) as index:
        cursor = position(db,account['id'],'messages','1')
        rows = index.execute("""SELECT rowid,chat_jid,msg_id,chat_name,sender_name,sender_jid,
            from_me,ts,COALESCE(NULLIF(text,''),media_caption),media_type,mime_type,file_length,local_path
            FROM messages WHERE rowid>? AND ts>=? AND revoked=0 AND deleted_for_me=0
            AND (chat_jid LIKE '%@s.whatsapp.net' OR chat_jid LIKE '%@lid' OR chat_jid LIKE '%@g.us')
            ORDER BY rowid LIMIT 500""",(cursor,account['since'])).fetchall()
        with db:
            for seq,chat,mid,title,sender,jid,mine,ts,body,media,mime,size,path in rows:
                author = ('Yo ('+account['label']+')') if mine else sender or jid or chat
                if body and body.strip():
                    save(db,account,(chat+'/'+mid,chat,title or chat,author,ts,body.strip()))
                if media=='audio':
                    types = {'audio/ogg':'.ogg','audio/opus':'.opus','audio/mpeg':'.mp3','audio/mp4':'.m4a',
                             'audio/wav':'.wav','audio/x-wav':'.wav','audio/aac':'.aac','audio/flac':'.flac'}
                    extension = types.get((mime or '').split(';')[0].strip().lower())
                    if extension and (size or 0)<=64*1024*1024:
                        db.execute("""INSERT OR IGNORE INTO voice_queue
                            (account,chat,mid,title,author,sent,extension,path) VALUES(?,?,?,?,?,?,?,?)""",
                            (account['id'],chat,mid,title or chat,author,ts,extension,path or ''))
                advance(db,account['id'],'messages','1',seq)


def voice_notes(db, account, store):
    from transcripcion import MAX_BYTES, transcribe
    jobs = db.execute("""SELECT * FROM voice_queue WHERE account=? AND retry<=?
        ORDER BY sent LIMIT 8""",(account['id'],int(time.time()))).fetchall()
    for job in jobs:
        key = (account['id'],job['chat'],job['mid'])
        try:
            path = (store/job['path']).resolve()
            with TemporaryDirectory(dir=store) as tmp:
                if not (path.is_relative_to(store.resolve()) and path.is_file()):
                    path = Path(tmp)/('voz'+job['extension'])
                    subprocess.run([WACLI,'--store',store,'media','download','--chat',job['chat'],
                                    '--id',job['mid'],'--output',path],check=True,timeout=90,
                                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                if not 0<path.stat().st_size<=MAX_BYTES:
                    raise ValueError('Tamaño de audio no admitido')
                text = transcribe(path.read_bytes(),job['extension'],'auto')
            with db:
                save(db,account,(job['chat']+'/'+job['mid'],job['chat'],'Nota de voz · '+job['title'],
                                 job['author'],job['sent'],text))
                db.execute('DELETE FROM voice_queue WHERE account=? AND chat=? AND mid=?',key)
        except Exception as exc:
            with db:
                db.execute('UPDATE voice_queue SET retry=?,error=? WHERE account=? AND chat=? AND mid=?',
                           (int(time.time())+1800,type(exc).__name__,*key))



def sync_account(db, account, directory):
    options = json.loads(account['options'])
    if account['kind']=='Teams':
        from teams import Graph, sync, token
        sync(db,account,Graph(token(account['id'],options)))
    elif account['kind']=='Correo':
        from credencial import password_for
        with imaplib.IMAP4_SSL(options['host'],options['port'],ssl_context=ssl.create_default_context(),timeout=30) as client:
            ok(client.login(options['user'],password_for(account['id'])))
            imap_sync(db,account,options,client)
    else:
        store = directory/'whatsapp'/account['id']
        # A previous sync may have saved messages even if the network is now offline.
        if (store/'wacli.db').exists():
            whatsapp_index(db,account,store)
            voice_notes(db,account,store)
        subprocess.run([WACLI,'--store',store,'sync','--once','--idle-exit','5s','--presence-mode','quiet'],
                       check=True,timeout=90,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        whatsapp_index(db,account,store)
        voice_notes(db,account,store)


def start_channels(connect, directory):
    signals={}
    guard=Lock()
    def event(account_id):
        with guard:
            return signals.setdefault(account_id,Event())
    def wake():
        with closing(connect()) as db:
            for (identifier,) in db.execute('SELECT id FROM channels WHERE enabled=1'):
                event(identifier).set()
    def run(account_id):
        requested=False
        while True:
            with closing(connect()) as db:
                account = db.execute('SELECT * FROM channels WHERE enabled=1 AND id=?',(account_id,)).fetchone()
                if not account:
                    return
                scheduled=account['kind']=='Correo' and db.execute('SELECT 1 FROM office_hours WHERE account=?',(account_id,)).fetchone()
                now=datetime.now()
                if scheduled and not requested and (now.weekday()>4 or not 7<=now.hour<=18 or (account['checked'] or 0)>time.time()-3600):
                    signal=event(account_id)
                    requested=signal.wait(60)
                    signal.clear()
                    continue
                try:
                    sync_account(db,account,directory)
                    error = ''
                except Exception as exc:
                    from teams import TeamsError
                    error = str(exc) if isinstance(exc,TeamsError) else 'Revisa la conexión y la autorización de la cuenta. '+type(exc).__name__
                with db:
                    db.execute('UPDATE channels SET checked=?,error=? WHERE id=?',(int(time.time()),error,account_id))
            signal=event(account_id)
            requested=signal.wait(300 if account['kind']=='Teams' else 60)
            signal.clear()

    def supervise():
        workers = {}
        while True:
            with closing(connect()) as db:
                ids = db.execute('SELECT id FROM channels WHERE enabled=1').fetchall()
            for (identifier,) in ids:
                if identifier not in workers or not workers[identifier].is_alive():
                    workers[identifier] = Thread(target=run,args=(identifier,),daemon=True)
                    workers[identifier].start()
            time.sleep(10)
    Thread(target=supervise,daemon=True,name='cuentas').start()
    return wake
