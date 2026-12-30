import sys, secrets, csv, io, os
from pathlib import Path
from contextlib import closing
from datetime import datetime, timedelta, timezone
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
from forecast import calculate, calculate_plan, build_plan_source
from excel import export_plan
from pydantic import BaseModel, Field, ConfigDict
from typing import Literal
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

def read(cur, *, planning=False):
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
    view = 'dbo.UITMPlanDemand1' if planning else 'dbo.UITMForecastDemand1'
    sales=cur.execute(f'SELECT ItemCode,label,base,PeriodStart,UOM,units,factor,BaseRate,Unclear,mismatch FROM {view}').fetchall()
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
                try:
                    cache['plan_ready'] = all(cur.execute(
                        "SELECT HAS_PERMS_BY_NAME('dbo.UITMPlanProducts1','OBJECT','SELECT'),"
                        "HAS_PERMS_BY_NAME('dbo.UITMPlanOrders1','OBJECT','SELECT'),"
                        "HAS_PERMS_BY_NAME('dbo.UITMPlanMap1','OBJECT','SELECT')").fetchone())
                except Exception:
                    cache['plan_ready'] = False
            cache.update(time=monotonic(),data=data)
        return cache['data']

class PlanRequest(BaseModel):
    lookback: int = Field(default=11, ge=1, le=12)
    buffer: Literal[1, 2, 3] = 2
    model_config = ConfigDict(extra="forbid")
    search: str = Field(default='', max_length=120)
    revision: str = ''


plan_cache = {}
plan_lock = Lock()


def planning_snapshot():
    with plan_lock:
        if monotonic()-plan_cache.get('time',-1000)>10:
            with closing(api.connect()) as db:
                db.timeout = 25
                cur = db.cursor()
                api.verify(cur)
                signed = cur.execute("SELECT HAS_PERMS_BY_NAME('dbo.UITMPlanDemand1','OBJECT','SELECT')").fetchone()[0] == 1
                inputs = read(cur, planning=signed)
                products = cur.execute('SELECT ItemCode,label,BaseUOM,BaseRate,supplier,UnitPrice,PriceRate,PriceSource,PriceDate FROM dbo.UITMPlanProducts1').fetchall()
                orders = cur.execute('SELECT ItemCode,kind,DueDate,SmallUnits,BadUnits FROM dbo.UITMPlanOrders1').fetchall()
                pairs = cur.execute('SELECT PurchaseCode,SalesCode FROM dbo.UITMPlanMap1').fetchall()
                source = build_plan_source(*inputs,products,orders,pairs)
                if signed:
                    source['label'] = 'AutoCount · Net of credit notes'
                else:
                    source['label'] = 'AutoCount · Previous method · Credit notes not deducted'
                    source['revision'] = 'legacy-' + source['revision']
            plan_cache.update(time=monotonic(),data=source)
        return plan_cache['data']


@app.post('/api/planning', dependencies=[Depends(authorize)])
def planning(options: PlanRequest, export: bool=False):
    try:
        source = planning_snapshot()
    except Exception as exc:
        print('Planning data unavailable:',type(exc).__name__,flush=True)
        raise HTTPException(503,'Check planning views and permissions.')
    if export and options.revision != source['revision']:
        raise HTTPException(409,'Snapshot changed')
    try:
        result = calculate_plan(source,options)
    except ValueError:
        raise HTTPException(422,'Check purchase item mapping and units.')
    if export:
        return Response(export_plan(result),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    return result


# Compensation is available only with separate server-side credentials.
# Older supervisors omit commission.py. Keep stock planning available in that case.
commission_preview = None
commission_dir = Path(r'C:\Program Files\UITM Uptime\private')


def commission_month():
    return datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')  # Malaysia


@app.post('/api/commission',dependencies=[Depends(authorize)])
def commission_report(period:str='', export:bool=False):
    stage=['initialization']
    try:
        return build_commission(period,export,stage)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503,f'Commission {stage[0]} failed ({type(exc).__name__}).') from exc


def build_commission(period,export,stage):
    import json
    demo = getattr(api,'preview',False) and commission_preview is not None
    stage[0]='policy'
    current=commission_month()
    live=False
    if demo:
        policy, source = commission_preview()
    else:
        try:
            policy=json.loads((commission_dir/'commission-policy.json').read_text('utf-8-sig'))
            schedule=commission_dir/'commission-targets.json'
            if schedule.is_file():
                policy['monthly_targets']=json.loads(schedule.read_text('utf-8-sig'))
        except (OSError,ValueError):
            raise HTTPException(503,'Commission policy or monthly targets unavailable.')
    stage[0]="module"
    try:
        from commission import report,workbook,live_source
    except ImportError:
        raise HTTPException(503,'Commission module missing. Run the server update.')
    # The original private file contains the 2027 monthly schedule only.
    if 'targets_by_year' not in policy:
        policy['targets_by_year']={'2027':dict(targets=policy['targets'],group_target=policy.get('group_target'))}
    calendar=[f'{year}-{month:02d}' for year in ('2026','2027') for month in range(1,13)]
    future=period in calendar and period>current
    if future:
        source=dict(months=[],lines=[])
    elif not demo:
        ledger=commission_dir/'commission-ledger.json'
        if ledger.is_file():
            try:
                source=json.loads(ledger.read_text('utf-8-sig'))
            except (OSError,ValueError):
                raise HTTPException(503,'Cannot read the imported commission ledger.')
        else:
            live=True
            stage[0]="connection"
            try:
                with closing(api.connect()) as db:
                    db.timeout=40
                    cur=db.cursor()
                    api.verify(cur)
                    stage[0]="query"
                    cur.execute("""SELECT DocNo,DocDate,DebtorCode,SalesAgent,DtlKey,ItemCode,ItemBrand,
                        UOM,Qty,LocalSubTotalExTax,LocalTotalCost,PaidOn,Allocation,Applied,CreditDate,CheckLink
                        FROM dbo.UITMCommission1""")
                    stage[0]="allocation"
                    source=live_source(cur,policy,period,current)
            except Exception as exc:
                raise HTTPException(503,f'Commission {stage[0]} failed ({type(exc).__name__}).') from exc
    try:
        stage[0]='period'
        months=sorted({m for m in source['months'] if m <= current and m[:4] in ('2026','2027')
                       and len(m)==7 and m[4]=='-' and '01'<=m[5:]<='12' and m[5:].isdigit()})
        period=period or (months[-1] if months else current)
        months=calendar
        if period not in months:
            raise HTTPException(422,'Select an available commission month.')
        stage[0]="calculation"
        result=report(policy,source['lines'],period,source.get('adjustments',[]))
        label='Sample transactions' if demo else 'Imported ledger'
        if future:
            label='Targets only'
            result['notes'].append('Future collection month. Sales and commissions will update when the month begins.')
        if live:
            label='AutoCount (provisional)'
            result['notes'].append('From January 2026. Only receipts linked to sales invoice lines are included. Check older balances, credits, missing costs and prepayments before payout.')
            if not result['policy'].get('group_target'):
                result['notes'].append('Manager override requires a confirmed group target.')
            result['notes'].append('Annual pools use matching item brands only. Sales targets include invoiced amounts before credit adjustments.')
        result.update(months=months,demo=demo,source=label,future=future)
        if export:
            stage[0]='export'
            return Response(workbook(result),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        stage[0]='serialization'
        from decimal import Decimal
        def number(value):
            if isinstance(value, Decimal):
                return float(value)
            raise TypeError('Unsupported commission value')
        return Response(json.dumps(result,default=number,allow_nan=False,separators=(',',':')),
                        media_type='application/json')
    except (ImportError,KeyError,ValueError,IndexError,TypeError,ArithmeticError) as exc:
        raise HTTPException(503,f'Commission {stage[0]} failed ({type(exc).__name__}).') from exc


# Probe once on startup. Health requests never query SQL or return report data.
commission_status='starting'

def check_commission():
    global commission_status
    stage=['initialization']
    try:
        build_commission('',False,stage)
    except Exception:
        commission_status=stage[0]
    else:
        commission_status='ready'


def start_commission_check():
    from threading import Thread
    if not getattr(api,'preview',False):
        Thread(target=check_commission,daemon=True).start()


app.router.add_event_handler('startup',start_commission_check)


@app.get('/health/commission',include_in_schema=False)
def commission_health():
    return {'startup':commission_status}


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
        data['planning_enabled']=bool(getattr(api,'preview',False) or cache.get('plan_ready'))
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
