"""Recordatorios puntuales expresados en la hora local del servidor."""
import calendar
import re
import unicodedata
from datetime import datetime,timedelta,date,time

MONTHS='enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split()
WEEK='lunes martes miercoles jueves viernes sabado domingo'.split()


def due(text,now,holidays=()):
    s=''.join(c for c in unicodedata.normalize('NFD',text.casefold()) if not unicodedata.combining(c))
    if not re.search(r'\b(recuerdame|avisame|recordatorio|programa un aviso)\b',s):return None
    clock=re.search(r'\ba (?:la|las) (\d{1,2})(?::(\d{2}))?\b',s)
    h,m=(int(clock[1]),int(clock[2] or 0)) if clock else (9,0)
    day=None
    explicit=re.search(r'\b(20\d\d-\d\d-\d\d)\b',s)
    ordinal=re.search(r'(primer[oa]?|segund[oa]|tercer[oa]?|cuart[oa]|quint[oa]) dia (?:laborable|habil) de (?:(%s) (?:de )?)?(20\d\d)'%'|'.join(MONTHS),s)
    normal=re.search(r'\b(\d{1,2}) de ('+'|'.join(MONTHS)+r')(?: de (20\d\d))?\b',s)
    if ordinal:
        month=MONTHS.index(ordinal[2])+1 if ordinal[2] else 1
        year=int(ordinal[3])
        days=[date(year,month,i) for i in range(1,calendar.monthrange(year,month)[1]+1)]
        work=[d for d in days if d.weekday()<5 and d.isoformat() not in holidays]
        idx=['pri','seg','ter','cua','qui'].index(ordinal[1][:3])
        day=work[idx] if len(work)>idx else None
    elif explicit:day=date.fromisoformat(explicit[1])
    elif normal:day=date(int(normal[3] or now.year),MONTHS.index(normal[2])+1,int(normal[1]))
    elif 'pasado manana' in s:day=now.date()+timedelta(days=2)
    elif 'manana' in s:day=now.date()+timedelta(days=1)
    elif 'hoy' in s or clock:day=now.date()
    if not (ordinal or explicit or normal):
        for i,name in enumerate(WEEK):
            if re.search(r'\b'+name+r'\b',s):
                day=now.date()+timedelta(days=(i-now.weekday())%7 or 7)
                break
    if not day:raise ValueError('Indica la fecha del aviso.')
    result=datetime.combine(day,time(h,m))
    if result<=now:raise ValueError('El aviso necesita una fecha futura.')
    return int(result.timestamp())


def schedule(db,note_id,task,text):
    for action,pattern in [('fusionar',r'\b(fusiona|fusionar|une|unir)\b'),('vincular',r'\b(vincula|incorpora|añade)\b.*\b(llamada|grabación)\b'),('retirar',r'\b(retira|quita|elimina)\b.*\b(cronología|actualización|evolución)\b')]:
        if re.search(pattern,text,re.I):
            db.execute('INSERT OR IGNORE INTO note_plans(note,task,action) VALUES(?,?,?)',(note_id,task,action))
            db.execute('UPDATE task_notes SET review=? WHERE id=?',('Confirma la selección para '+action+'.',note_id))
            return
    holidays=[r[0] for r in db.execute('SELECT day FROM holidays')]
    try:when=due(text,datetime.now(),holidays)
    except ValueError:
        db.execute("UPDATE task_notes SET review=? WHERE id=?",('Por aclarar: indica la fecha y hora del aviso y guarda la nota.',note_id))
        return
    if when:
        db.execute('INSERT OR IGNORE INTO reminders(task,due) VALUES(?,?)',(task,when))
        db.execute('UPDATE task_notes SET review=? WHERE id=?',('Recordatorio programado para '+datetime.fromtimestamp(when).strftime('%d/%m/%Y %H:%M'),note_id))
