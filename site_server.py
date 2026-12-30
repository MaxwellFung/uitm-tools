import sys, secrets, csv, io, os
from pathlib import Path
from contextlib import closing
from datetime import datetime
from threading import Lock
from time import monotonic
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.path.insert(1,r'C:\AutoCount-Invoices')
import api
from passwords import matches,verifier
from collections import deque
from fastapi import Depends, HTTPException, Query, Response, Request
from fastapi.responses import FileResponse
from forecast import calculate
from excel import stock_xlsx

app=api.app
app.title='UITM Forecast'
webkey=secrets.token_urlsafe(24)
lock=Lock()
cache={}
password_record = verifier(webkey)
sessions = {}
attempts = deque()
login_lock = Lock()

@app.post('/api/login')
def login(request: Request):
    supplied = request.headers.get('x-website-password','')
    with login_lock:
        now = monotonic()
        while attempts and attempts[0] <= now-60:
            attempts.popleft()
        if len(attempts)>=12:
            raise HTTPException(429,'Wait one minute')
        if not 1<=len(supplied)<=256 or not matches(supplied,password_record):
            attempts.append(now)
            raise HTTPException(401,'Invalid password')
        for token in list(sessions):
            if sessions[token]<=now:
                sessions.pop(token,None)
        token=secrets.token_urlsafe(32)
        sessions[token]=now+8*3600
        return {'token':token}

def authorize(request:Request):
    token=request.headers.get('authorization','').removeprefix('Bearer ')
    if sessions.get(token,0)<=monotonic():
        raise HTTPException(401,'Sign in again')
    return token

@app.post('/api/logout')
def logout(token=Depends(authorize)):
    sessions.pop(token,None)
    return Response(status_code=204)

@app.middleware('http')
async def headers(request,call_next):
    r=await call_next(request)
    r.headers['Cache-Control']='no-store'
    r.headers['Content-Security-Policy']="default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    r.headers['X-Content-Type-Options']='nosniff'
    r.headers['Referrer-Policy']='no-referrer'
    return r

@app.get('/',include_in_schema=False)
def home():return FileResponse(ROOT/'index.html')
@app.get('/assets/{name}',include_in_schema=False)
def asset(name:str):
    if name not in ('app.css','portal.js','uitm-logo.png'):raise HTTPException(404)
    return FileResponse(ROOT/name)

def read(cur):
    # The demand view omits partial months, so read the anchor from invoice headers.
    now, latest = cur.execute("""
        SELECT GETDATE(), MAX(DocDate)
        FROM dbo.AppInvoiceHeaders_v1
        WHERE UPPER(LTRIM(RTRIM(CONVERT(nvarchar(16), Cancelled))))
              IN ('F','FALSE','0','N','NO')
    """).fetchone()
    if latest is None:
        raise ValueError('No dated, non-cancelled invoices')
    latest = latest.date() if isinstance(latest, datetime) else latest
    stock=cur.execute('SELECT ItemCode,label,base,Location,UOM,BalQty,factor,BaseRate FROM dbo.UITMForecastStock1').fetchall()
    sales=cur.execute('SELECT ItemCode,label,base,PeriodStart,UOM,units,factor,BaseRate,Unclear,mismatch FROM dbo.UITMForecastDemand1').fetchall()
    if not stock or not sales: raise ValueError('Missing stock or sales rows')
    return stock,sales,now,latest

def snapshot():
    with lock:
        if monotonic()-cache.get('time',-1000)>10:
            with closing(api.connect()) as db:
                db.timeout=25
                cur=db.cursor()
                api.verify(cur)
                data=read(cur)
            cache.update(time=monotonic(),data=data)
        return cache['data']

@app.get('/api/forecast',dependencies=[Depends(authorize)])
def forecast(lookback:int=Query(3,ge=1,le=12),fmt:str=Query('json',pattern='^(json|csv|xlsx)$'),search:str=Query('',max_length=120),review:bool=False):
    try: data=calculate(*snapshot(),lookback)
    except Exception as exc:
        print('Forecast unavailable:',type(exc).__name__,flush=True)
        raise HTTPException(503,'Check SQL access and data.')
    if fmt=='json':
        data['issues']={r[0]:r[-1] for r in data['rows'] if r[-1]}
        data['rows']=[r[:-1] for r in data['rows']]
        data['source']='Sample data' if getattr(api,'preview',False) else 'AutoCount'
        data['planning_enabled']=getattr(app.state,'planning_enabled',False)
        return data
    rows=[r[:-1] for r in data['rows'] if search.strip().lower() in ' '.join(r[:2]).lower() and (not review or r[-1])]
    if fmt=='xlsx':
        body=stock_xlsx(data['headers'],rows)
        mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        s=io.StringIO(newline='')
        w=csv.writer(s)
        w.writerow(data['headers'])
        for row in rows:
            w.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in row])
        body=s.getvalue().encode('utf-8-sig')
        mime='text/csv'
    return Response(body,media_type=mime,headers={'Content-Disposition':'attachment; filename="UITM-forecast.'+fmt+'"'})

if __name__=='__main__':
    data=calculate(*snapshot(),3)
    print('SQL connected. Products:',len(data['rows']),' Review:',sum(bool(r[-1]) for r in data['rows']))
    print('Website https://192.168.1.13:8443/')
    print('Private website key:',webkey)
    print('Separate invoice API key:',api.secret)
    api.uvicorn.run(app,host='127.0.0.1',port=8766,access_log=False,proxy_headers=False)
