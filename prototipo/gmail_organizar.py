"""Organización local de Gmail: estados por hilo, etiquetas temáticas y archivo opcional."""
import argparse
import base64
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from google_tasks import authorize, pages, service
from inteligencia import clean, generate, object_schema
from plataforma import config_path, lock

ROOT = 'https://gmail.googleapis.com/gmail/v1/'
SCOPE = 'https://www.googleapis.com/auth/gmail.modify'
STATES = ('01 Pendiente de mí', '02 En espera (de otros)', '03 Trabajos finalizados')
WAIT = (STATES[1], '02 En espera')
TOPICS = ('Presupuestos', 'Presupuestos/A clientes', 'Presupuestos/De proveedores',
          'Compras y pedidos', 'Administración', 'Administración/Facturas y abonos',
          'Administración/Laboral', 'Operaciones', 'Avisos e informes',
          'Avisos e informes/Estado rutinario', 'Avisos e informes/Alarmas', 'Avisos e informes/Informes')
EXCLUDED = {'SPAM', 'TRASH', 'DRAFT'}
KEEP_INBOX = {'UNREAD', 'STARRED', 'IMPORTANT'}


def credential(address):
    return 'gmail-' + hashlib.sha256(address.casefold().encode()).hexdigest()[:32]


def body(part):
    mime = part.get('mimeType')
    if part.get('filename'):
        return ''
    if mime in ('text/plain', 'text/html'):
        data = part.get('body', {}).get('data', '')
        text = base64.urlsafe_b64decode(data + '=' * (-len(data) % 4)).decode('utf-8', 'replace')
        if mime == 'text/html':
            from canales import MailText
            parser = MailText()
            parser.feed(text)
            text = ''.join(parser.parts)
        return re.split(r'(?im)^\s*(?:On .+ wrote:|El .+ escribió:|[- ]+Original Message|[- ]+Mensaje original)|^\s*>', text)[0].strip()
    values = [body(child) for child in part.get('parts', [])]
    if mime == 'multipart/alternative':
        return next((v for v in values if v), '')
    return '\n'.join(filter(None, values))


def thread(api, ident):
    from urllib.error import URLError
    for attempt in range(3):
        try:return read_thread(api,ident)
        except (URLError,TimeoutError):
            if attempt==2:raise
            time.sleep(attempt+1)


def read_thread(api, ident):
    return api('users/me/threads/' + quote(ident, safe='') + '?format=full')


def fingerprint(info):
    snapshot = [(m['id'], sorted(m.get('labelIds', []))) for m in info['messages']]
    return hashlib.sha256(json.dumps([info['historyId'], snapshot]).encode()).hexdigest()


def inspect(info):
    chronology = []
    labels = set()
    for message in sorted(info['messages'], key=lambda m: int(m['internalDate'])):
        current = set(message.get('labelIds', []))
        labels.update(current)
        payload = message['payload']
        headers = {h['name'].lower():h['value'] for h in payload.get('headers', [])}
        text = body(payload)
        chronology.append({'id':message['id'], 'fecha':message['internalDate'],
                           'dirección':'enviado' if 'SENT' in current else 'recibido',
                           'de':headers.get('from',''), 'para':headers.get('to',''),
                           'asunto':headers.get('subject',''), 'texto':text,
                           'automático':headers.get('auto-submitted','no').lower()!='no'})
    return chronology, labels


def classify(chronology, address):
    if not chronology or any(not m['texto'] for m in chronology):
        return {}
    if sum(len(json.dumps(m,ensure_ascii=False)) for m in chronology)>12000:
        return {}
    last = chronology[-1]
    result = generate(
        'Clasifica la conversación completa desde la perspectiva de la cuenta indicada. Un solo estado: '
        'mio si hay una acción concreta pendiente de la cuenta, espera si otro debe actuar, finalizado si hay '
        'confirmación explícita de que se terminó la intervención real, entrega final o resolución. Elige conservar '
        'si es dudoso. Una orden, WT, aviso Jira, alarma recuperada, entrega parcial, palabra cerrado aislada, '
        'respuesta de vacaciones o gracias nunca prueba finalización. Acuses, avisos automáticos y dudas no reabren. '
        'Los enviados pueden quedar en espera. Para cambiar el estado cita literalmente del último mensaje una frase '
        'que lo demuestre. rutinario solo para informes automáticos informativos sin alarma, incidencia o acción. '
        'Los temas son independientes del estado. Devuelve solo temas inequívocos.',
        {'cuenta':address,'mensajes':chronology},
        object_schema(estado={'type':'string','enum':['mio','espera','finalizado','conservar']},
                      cita={'type':'string'}, rutinario={'type':'boolean'},
                      temas={'type':'array','items':{'type':'string','enum':list(TOPICS)},'maxItems':4}))
    state = result['estado']
    evidence = result['cita'].strip()
    recent = last['texto']
    valid = not last['automático'] and len(evidence)>=12 and clean(evidence) in clean(recent)
    if state=='finalizado':
        # Literal evidence and a concrete action matter, even when the model is confident.
        valid = valid and bool(re.search(r'\b(?:intervenci[oó]n|trabajos?|instalaci[oó]n|reparaci[oó]n|entrega|servicio|incidencia)\b',evidence,re.I))
        valid = valid and bool(re.search(r'\b(?:finalizad[oa]s?|completad[oa]s?|realizad[oa]s?|entregad[oa]s?|resuelt[oa]s?)\b',evidence,re.I))
        valid = valid and not re.search(r'\b(?:no|parcial|pendientes?|previst[oa]|estimad[oa]|programad[oa]|falta)\b|[¿?]',evidence,re.I)
        valid = valid and not re.search(r'\b(?:aún|todavía) (?:queda|falta)|\b(?:queda|quedan) pendiente',recent,re.I)
    routine = (last['automático'] and result['rutinario'] and 'Avisos e informes/Estado rutinario' in result['temas']
               and not re.search(r'\b(alarma|alerta|fall[oó]|pendiente|error|incidencia|urgente)\b',recent,re.I))
    return {'state':state if valid else 'conservar','topics':result['temas'],'routine':routine}


def classify_change(info, address, labels, owned, archiving, model=classify):
    chronology, current = inspect(info)
    if current & EXCLUDED:
        return None
    result = model(chronology,address)
    if not result:
        return None
    state_ids = {labels[name] for name in (*STATES,*WAIT) if name in labels}
    previous = current & state_ids
    selected = {'mio':STATES[0], 'espera':next((s for s in WAIT if s in labels),WAIT[0]),
                'finalizado':STATES[2]}.get(result['state'])
    manual = previous != set(owned)
    if len(previous)>1 or manual:
        selected=None
    remove = sorted(previous - {labels.get(selected)}) if selected else []
    additions = set(result['topics']) - {name for name, ident in labels.items() if ident in current}
    if selected and labels.get(selected) not in current:
        additions.add(selected)
    archive = (archiving and not manual and 'INBOX' in current and not current & KEEP_INBOX
               and (selected==STATES[2] or (not previous and selected is None and result['routine'])))
    if archive:
        remove.append('INBOX')
    if not (additions or remove):
        return None
    return {'thread':info['id'],'fingerprint':fingerprint(info),
            'subject':chronology[-1]['asunto'],'add':sorted(additions),'remove':remove,
            'selected':selected,'archive':archive}


def label_map(api):
    return {item['name']:item['id'] for item in api('users/me/labels')['labels']}


def prepare(db,api,address,end,archive,model=classify,days=None):
    since = db.execute('SELECT stamp FROM gmail_cut WHERE address=?',(address,)).fetchone()
    after = end-days*86400 if days else max(0,since[0]-1800) if since else end-30*86400
    labels=label_map(api)
    plans=[]
    seen={}
    for direction in ('in:sent','-in:sent'):
        query = f'{direction} after:{after} before:{end+1} -in:spam -in:trash -in:drafts'
        for item in pages(api,'users/me/messages?'+urlencode({'q':query,'maxResults':100}),'messages'):
            ident=item['threadId']
            if ident in seen:
                if item['id'] not in seen[ident]:raise ValueError('Gmail devolvió un mensaje fuera de la lectura del hilo.')
                continue
            info=thread(api,ident)
            if info['id']!=ident or not info.get('messages') or item['id'] not in {m['id'] for m in info['messages']}:
                raise ValueError('Gmail no devolvió el hilo completo.')
            seen[ident]={m['id'] for m in info['messages']}
            if any(int(m['internalDate'])//1000>end for m in info['messages']):
                continue
            row=db.execute('SELECT labels FROM gmail_owned WHERE address=? AND thread=?',(address,ident)).fetchone()
            change=classify_change(info,address,labels,json.loads(row[0]) if row else [],archive,model)
            if change:
                plans.append(change)
    return plans,end,len(seen)


def apply(db,api,address,plans,end):
    labels=label_map(api)
    for plan in plans:
        ident=plan['thread']
        info=thread(api,ident)
        if fingerprint(info)!=plan['fingerprint']:
            raise ValueError('El hilo cambió. Vuelve a preparar la revisión.')
        for name in plan['add']:
            if name not in labels:
                labels[name]=api('users/me/labels','POST',{'name':name})['id']
        additions=[labels[n] for n in plan['add']]
        removals=plan['remove']
        path='users/me/threads/'+quote(ident,safe='')+'/modify'
        # Retry can verify the exact outcome independently of the modify response.
        api(path,'POST',{'addLabelIds':additions,'removeLabelIds':removals})
        actual=thread(api,ident)
        before={m['id']:set(m.get('labelIds',[])) for m in info['messages']}
        after={m['id']:set(m.get('labelIds',[])) for m in actual['messages']}
        if set(before)!=set(after) or any((before[i]|set(additions))-set(removals)!=after[i] for i in before):
            raise ValueError('Gmail no confirmó las etiquetas esperadas. Se conserva el corte previo.')
        if plan['selected']:
            with db:
                db.execute('INSERT OR REPLACE INTO gmail_owned VALUES(?,?,?)',
                           (address,ident,json.dumps([labels[plan['selected']]])))
    with db:
        db.execute('INSERT OR REPLACE INTO gmail_cut VALUES(?,?)',(address,end))


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS gmail_cut(address TEXT PRIMARY KEY,stamp INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS gmail_owned(address TEXT,thread TEXT,labels TEXT,PRIMARY KEY(address,thread));
    """)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cuenta',required=True)
    parser.add_argument('--autorizar',type=Path)
    parser.add_argument('--aplicar',action='store_true',help='Escribe las etiquetas propuestas y confirma el corte')
    parser.add_argument('--archivar',action='store_true',help='Incluye archivo de hilos seguros; sin --aplicar muestra la vista previa')
    parser.add_argument('--dias',type=int,help='Revisa de nuevo este número de días (máximo 90)')
    args=parser.parse_args()
    if args.dias is not None and not 1<=args.dias<=90:parser.error('Indica entre 1 y 90 días.')
    address=args.cuenta.strip().casefold()
    key=credential(address)
    if args.autorizar:
        authorize(args.autorizar,key,SCOPE)
        return
    config=config_path()
    directory=Path(json.loads(config.read_text('utf-8'))['data_dir'])
    with (directory/'gmail-organizar.lock').open('a+b') as handle,closing(sqlite3.connect(directory/'archivo.sqlite3',timeout=30)) as db:
        lock(handle)
        api=service(key,ROOT)
        if api('users/me/profile')['emailAddress'].casefold()!=address:
            raise SystemExit('La cuenta autenticada difiere de la que solicitaste.')
        schema(db)
        plans,end,total=prepare(db,api,address,int(time.time()),args.archivar,days=args.dias)
        print(f'{total} hilos revisados; {len(plans)} propuestas.')
        for p in plans:
            print(f"{p['subject']} | Añadir: {', '.join(p['add']) or '—'} | Quitar: {', '.join(p['remove']) or '—'}")
        if args.aplicar:
            apply(db,api,address,plans,end)
            print('Corte confirmado:',datetime.fromtimestamp(end).astimezone().isoformat())
        else:
            print('Vista previa. Ejecuta con --aplicar para guardar los cambios.')


if __name__=='__main__':
    main()
