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


def build_preview(password, delay=0):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
    sys.modules['api'] = types.SimpleNamespace(app=app, uvicorn=uvicorn, preview=True)
    import site_server as s
    s.password_record = s.verifier(password)
    now=datetime(2026,12,29)
    stock=[('P'+str(i),'Example product '+str(i),'VIAL','WH11','PACK',2,rate,1) for i,rate in enumerate([1,4,5,None]) if i != 2]
    sales=[('P'+str(i),'Example product '+str(i),'VIAL',datetime(2026,m,1),'VIAL',10,1,1,0,0) for i in range(4) for m in [9,10,11]]

    def snapshot():
        time.sleep(delay)
        return stock, sales, now, datetime(2026,11,28).date()

    import planning
    planning.install(app, s.authorize, sample_plan)
    s.snapshot = snapshot
    return s

if __name__ == '__main__':
    site = build_preview('demo', delay=1)
    print('Sample data only. Open http://127.0.0.1:8766 and sign in with demo', flush=True)
    uvicorn.run(site.app, host='127.0.0.1', port=8766)
