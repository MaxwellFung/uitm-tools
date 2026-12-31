"""Mac preview and browser-test fixture. No SQL or invoice API routes."""
from datetime import datetime
import sys
import types
import time
import uvicorn
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

def sample_plan():
    from datetime import date
    from forecast import month
    anchor = date(2026,12,28)
    def item(code, name, price, stock, sales, incoming, pending, supplier='Demo Diagnostics', increment=1):
        return dict(code=code, name=name, price=price, stock=stock, unit='VIAL', supplier=supplier,
                    sales={month(anchor,-i):v for i,v in enumerate(sales,1)},
                    incoming={month(anchor,k) if k else None:v for k,v in incoming.items()},
                    pending={month(anchor,k):v for k,v in pending.items()}, increment=increment)
    # Delivery dates, pack constraints and timing are illustrative, not supplier commitments.
    return dict(invoice=anchor, asof=date(2026,12,29), label='Sample data', revision='demo-1', items=[
        item('LAB-101','Sample reagent A',12.50,38,[16,18,20,8,9,12,13,11,9,10,10,12],{1:10},{-1:6}),
        item('LAB-102','Sample reagent B',24.75,5,[8]*12,{2:30},{-1:12}),
        item('LAB-103','Bulk test medium',5.25,110,[30]*12,{},{},increment=100),
        item('LAB-104','Control solution',31.20,0,[12]*12,{1:60},{-1:24}),
        item('LAB-105','Reference standard',18.50,21,[14]*12,{1:12,2:15},{1:20}),
        item('DEMO-01','Unconfirmed shipment',28,0,[10]*12,{None:20},{2:25},'Example supplier'),
        item('DEMO-02','Missing balance',None,None,[5]*12,{}, {},'Example supplier'),
        item('DEMO-03','No recent demand',10,0,[0]*12,{}, {-1:5},'Example supplier')
    ])


def sample_commission(*, synthetic=False):
    import json
    from pathlib import Path
    path=Path.home()/'uitm-tools-local'/'commission-policy.json'
    if not synthetic and path.is_file():
        p=json.loads(path.read_text(encoding='utf8'))
    else:
        p=dict(names=[f'Rep {n}' for n in range(1,7)]+['Manager'],agents=list('ABCDEFI'),inactive=['G','H'],
               targets={'Demo':[100000]*6},rates=[[1.5,2.5]]*6,units=[3]*5,
               excluded=['Tender A','Tender B'],nil=['TENDER 999'],annual=[['Demo',1000000,1000,2000,1200000,2500]])
    targets=list(map(sum,zip(*p['targets'].values())))
    p['group_target']=sum(targets)
    p['targets_by_year']={year:dict(targets=p['targets'],group_target=sum(targets)) for year in ('2026','2027')}
    lines=[]
    for m in range(24):
        period=f'{2026+m//12}-{m%12+1:02}'
        def add(i,net,item='Product',paid=None,margin=.32,**kwargs):
            principal=next((k for k,v in p['targets'].items() if i<len(v) and v[i]),next(iter(p['targets'])))
            lines.append(dict(invoice=f'DEMO-{len(lines)+1:04}',line=1,date=period+'-02',
                agent=p['agents'][i] if i>=0 else 'TENDER 999',customer='Sample '+str(i+1) if i>=0 else p['excluded'][0],
                net=net,cost=round(net*(1-margin),2),principal=principal,item=item,
                payments=paid if paid is not None else [[period+'-15',net]],**kwargs))
        for i,target in enumerate(targets):
            value=round(target*([1.05,.92,1.12,.78,.97,1.03][i]+(m%3-1)*.04))
            now=round(value*.78)
            payments=[[period+'-11',now]]
            if m<23:
                payments.append([f'{2026+(m+1)//12}-{(m+1)%12+1:02}-18',value-now])
            add(i,value,paid=payments)
        add(0,2500,margin=.1)
        add(5,6000,'REAGENT-T',tests=1100+m*10)
        add(1,7500,'LS 002-L',rental=True)
        add(-1,50000,'Tender')
        if m%3==2:
            add(0,200000,'LS 001',units=1)
        if m==5:
            add(2,4000,paid=[['2026-12-10',4000]])
    for line in lines:
        line['payments']=[[day,value,f'OR-{line["invoice"]}-{n}'] for n,(day,value) in enumerate(line['payments'],1)]
    return p,dict(lines=lines,months=[f'{2026+m//12}-{m%12+1:02}' for m in range(24)])


def build_preview(password, delay=0):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
    sys.modules['api'] = types.SimpleNamespace(app=app, uvicorn=uvicorn, preview=True)
    import site_server as s
    s.password_record = s.verifier(password)
    from pathlib import Path
    access = Path.home()/'uitm-tools-local'/'commission-access.auth'
    s.demo_commission_record = access.read_text('ascii').strip() if access.exists() else s.verifier('demo-commission')
    now=datetime(2026,12,29)
    stock=[('P'+str(i),'Example product '+str(i),'VIAL','WH11','PACK',2,rate,1) for i,rate in enumerate([1,4,5,None]) if i != 2]
    sales=[('P'+str(i),'Example product '+str(i),'VIAL',datetime(2026,m,1),'VIAL',10,1,1,0,0) for i in range(4) for m in [9,10,11]]

    def snapshot(*,with_suppliers=False):
        time.sleep(delay)
        inputs=stock,sales,now,datetime(2026,11,28).date()
        suppliers={'P0':'Example supplier','P1':'Demo Diagnostics','P2':'Demo Diagnostics'}
        return (inputs,suppliers) if with_suppliers else inputs

    s.planning_snapshot = sample_plan
    s.commission_preview = sample_commission
    s.snapshot = snapshot
    return s

if __name__ == '__main__':
    site = build_preview('demo', delay=1)
    print('Sample data only. Open http://127.0.0.1:8766 and sign in with demo', flush=True)
    uvicorn.run(site.app, host='127.0.0.1', port=8766)
