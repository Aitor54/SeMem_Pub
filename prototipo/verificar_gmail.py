"""Comprueba la organización con un Gmail ficticio y el modelo local."""
import base64
import copy
import sqlite3
from urllib.parse import parse_qs,urlsplit
from gmail_organizar import STATES, apply, classify, prepare, schema

NOW=1800000000
ADDRESS='titular@example.invalid'


def message(key,text,labels,automatic=False):
    headers=[{'name':'Subject','value':'Asunto '+key},{'name':'From','value':ADDRESS if 'SENT' in labels else 'otro@example.invalid'}]
    if automatic:headers.append({'name':'Auto-Submitted','value':'auto-replied'})
    return {'id':key,'internalDate':str((NOW-20)*1000),'labelIds':labels,
            'payload':{'mimeType':'text/plain','headers':headers,'body':{'data':base64.urlsafe_b64encode(text.encode()).decode()}}}


class Gmail:
    def __init__(self):
        self.labels={STATES[0]:'L1','02 En espera':'L2','Proveedor':'L9'}
        self.threads={}
        self.calls=[]
        self.pages=set()

    def add(self,key,text,labels,*args):
        self.threads[key]={'id':key,'historyId':'1','messages':[message(key+'m',text,labels,*args)]}

    def api(self,path,method='GET',data=None):
        endpoint=urlsplit(path)
        fields=parse_qs(endpoint.query)
        if endpoint.path=='users/me/labels':
            if method=='POST':
                key='N'+str(len(self.labels))
                self.labels[data['name']]=key
                return {'id':key}
            return {'labels':[{'name':name,'id':key} for name,key in self.labels.items()]}
        if endpoint.path=='users/me/messages':
            q=fields['q'][0]
            sent=q.startswith('in:sent ')
            ids=[(k,m['id']) for k,t in self.threads.items() for m in t['messages'] if ('SENT' in m['labelIds'])==sent]
            self.pages.add((sent,'pageToken' in fields))
            start=2 if 'pageToken' in fields else 0
            values=ids[start:] if start else ids[:2]
            return {'messages':[{'threadId':k,'id':i} for k,i in values]}|({'nextPageToken':'2'} if not start and len(ids)>2 else {})
        ident=endpoint.path.split('/')[3]
        item=self.threads[ident]
        if method=='POST':
            assert endpoint.path.endswith('/modify')
            for m in item['messages']:
                m['labelIds']=sorted((set(m['labelIds'])|set(data['addLabelIds']))-set(data['removeLabelIds']))
            self.calls.append(ident)
        return copy.deepcopy(item)


def test():
    g=Gmail()
    g.add('finish','Confirmo: la instalación ha sido completada y entregada al cliente.',['INBOX','L9'])
    g.add('unread','La intervención está finalizada.',['INBOX','UNREAD'])
    g.add('manual','La intervención está finalizada.',['INBOX','L1'])
    g.add('wait','Por favor, envíame el presupuesto antes del viernes.',['SENT'])
    g.add('received','Por favor revisa y aprueba nuestra factura adjunta.',['INBOX'])
    g.add('vacation','Estoy de vacaciones. Gracias.',['INBOX','L2'],True)
    g.add('draft','La intervención está finalizada.',['INBOX','DRAFT'])
    g.add('inbox_closed','La reparación está completada.',['INBOX','L1'])
    g.add('routine','Informe diario. Todos los equipos funcionan correctamente.',['INBOX'],True)
    g.add('ambiguous','Gracias. Pedido recibido; queda pendiente la entrega final.',['INBOX'])
    desired={'finish':('finalizado',[]),'unread':('finalizado',[]),'manual':('finalizado',[]),
             'inbox_closed':('finalizado',[]),'wait':('espera',['Presupuestos/De proveedores']),
             'received':('mio',['Administración/Facturas y abonos']),
             'routine':('conservar',['Avisos e informes/Estado rutinario'])}
    def model(chronology, _):
        key=chronology[-1]['id'][:-1]
        decision,topics=desired.get(key,('conservar',[]))
        return {'state':decision,'topics':topics,'routine':key=='routine'}
    with sqlite3.connect(':memory:') as db:
        schema(db)
        db.execute('INSERT INTO gmail_owned VALUES(?,?,?)',(ADDRESS,'inbox_closed','["L1"]'))
        plans,end,total=prepare(db,g.api,ADDRESS,NOW,True,model)
        assert not g.calls and total==10 and {(x['thread']) for x in plans if x['archive']}=={'finish','inbox_closed','routine'}
        assert (False,True) in g.pages and (True,False) in g.pages
        apply(db,g.api,ADDRESS,plans,end)
        l=lambda key:set(g.threads[key]['messages'][0]['labelIds'])
        assert l('finish')=={'L9',g.labels[STATES[2]]}
        assert l('wait')=={'SENT','L2',g.labels['Presupuestos/De proveedores']}
        assert l('received') >= {'INBOX','L1'}
        assert l('manual')=={'INBOX','L1'} and l('vacation')=={'INBOX','L2'}
        assert l('unread') >= {'INBOX','UNREAD'} and l('draft')=={'INBOX','DRAFT'}
        assert l('ambiguous')=={'INBOX'}
        assert db.execute('SELECT stamp FROM gmail_cut').fetchone()==(NOW,)
        plans,_,_=prepare(db,g.api,ADDRESS,NOW+10,True,model)
        assert not plans,plans
        g.threads['received']['messages'][0]['labelIds'].remove('L1')
        plans,_,_=prepare(db,g.api,ADDRESS,NOW+10,True,model)
        assert not plans,plans
        g.add('late','Actualizar factura.',['INBOX'])
        desired['late']=('mio',[])
        plans,end,_=prepare(db,g.api,ADDRESS,NOW+10,False,model)
        g.threads['late']['historyId']='2'
        try:apply(db,g.api,ADDRESS,plans,end)
        except ValueError:pass
        else:raise AssertionError('Se aceptó un plan obsoleto.')
        assert db.execute('SELECT stamp FROM gmail_cut').fetchone()==(NOW,)
    for key,expected in [('finish','finalizado'),('ambiguous','conservar'),('vacation','conservar')]:
        from gmail_organizar import inspect
        result=classify(inspect(g.threads[key])[0],ADDRESS)
        assert result['state']==expected,(key,result)
    print('Gmail ficticio: Recibidos, Enviados, temas, estado único, archivo, etiquetas manuales, idempotencia y corte comprobados.')


if __name__=='__main__':test()
