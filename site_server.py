import sys, secrets, csv, io, os
from pathlib import Path
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from threading import Lock
from time import monotonic, time
import sqlite3
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
sys.path.insert(1,r'C:\AutoCount-Invoices')
import api
from passwords import matches,verifier
from collections import deque
from fastapi import Depends, HTTPException, Query, Response, Request
from fastapi.responses import FileResponse
from forecast import calculate, calculate_plan, build_plan_source, clean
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

def browser(request):
    return request.headers.get('x-uitm-client')=='portal'


def cookie_name(name):
    return name if is_demo() else '__Host-'+name


def cookie(response,name,value,seconds):
    response.set_cookie(cookie_name(name),value,max_age=seconds,secure=not is_demo(),
                        httponly=True,samesite='strict',path='/')


# Portal cookies contain only random tokens. The database holds their digests
# outside the versioned application and never stores a reusable credential.
PORTAL_TTL=24*60*60


@contextmanager
def portal_db():
    root=rules_directory()
    folder=root if is_demo() else root.parent
    try:
        folder.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(folder/'portal-sessions.sqlite3',timeout=5)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS portal_sessions (
                id BLOB PRIMARY KEY, expires REAL NOT NULL, grant_hash BLOB
            )""")
            yield db
    except (sqlite3.Error,OSError) as exc:
        raise HTTPException(503,'Session storage unavailable. Retry shortly.') from exc


def portal_id(token):
    return hashlib.sha256((password_record+'|'+token).encode()).digest()


def grant_hash(ticket,record):
    return hashlib.sha256((record+'|'+ticket).encode()).digest()


def portal_state(request,token):
    if not token or len(token)!=43:
        raise HTTPException(401,'Sign in again')
    with portal_db() as db:
        row=db.execute('SELECT expires,grant_hash FROM portal_sessions WHERE id=? AND expires>?',
                       (portal_id(token),time())).fetchone()
    if not row:
        raise HTTPException(401,'Sign in again')
    request.state.portal=row
    return token


@app.get('/api/session')
def session_state(request:Request):
    if not browser(request):
        raise HTTPException(403)
    try:
        token=authorize(request)
    except HTTPException as exc:
        if exc.status_code==401:
            return {'active':False}
        raise
    remaining=0
    try:
        authorize_commission(request,token)
        remaining=max(0,int(request.state.portal[0]-time()))
    except HTTPException as exc:
        if exc.status_code not in (403,503):
            raise
    return {'active':True,'seconds':remaining}


@app.post('/api/login')
def login(request: Request,response:Response):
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
                commission_sessions.pop(token,None)
        token=secrets.token_urlsafe(32)
        if browser(request):
            with portal_db() as db:
                db.execute('DELETE FROM portal_sessions WHERE expires<=? OR id=?',
                           (time(),portal_id(request.cookies.get(cookie_name('uitm'),''))))
                db.execute('INSERT INTO portal_sessions(id,expires) VALUES(?,?)',
                           (portal_id(token),time()+PORTAL_TTL))
            cookie(response,'uitm',token,PORTAL_TTL)
            cookie(response,'uitm-pay','',0)
            return {'active':True}
        sessions[token]=now+8*3600
        return {'token':token}

def authorize(request:Request):
    token=request.headers.get('authorization','').removeprefix('Bearer ')
    if browser(request):
        return portal_state(request,request.cookies.get(cookie_name('uitm'),''))
    if sessions.get(token,0)<=monotonic():
        raise HTTPException(401,'Sign in again')
    return token

@app.post('/api/logout')
def logout(request:Request,token=Depends(authorize)):
    sessions.pop(token,None)
    commission_sessions.pop(token,None)
    response=Response(status_code=204)
    if browser(request):
        with portal_db() as db:
            db.execute('DELETE FROM portal_sessions WHERE id=?',(portal_id(token),))
        cookie(response,'uitm','',0)
        cookie(response,'uitm-pay','',0)
    return response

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

def supplier_lookup(cur):
    # Use the same product view as Chee San, including items without stock.
    rows=cur.execute('SELECT ItemCode,supplier FROM dbo.UITMPlanProducts1').fetchall()
    return {clean(code).upper():clean(name) or 'Unassigned' for code,name in rows if clean(code)}


def snapshot(*,with_suppliers=False):
    with lock:
        if monotonic()-cache.get('time',-1000)>10:
            with closing(api.connect()) as db:
                db.timeout=25
                cur=db.cursor()
                api.verify(cur)
                data=read(cur)
                suppliers=None
                try:
                    access=cur.execute(
                        "SELECT HAS_PERMS_BY_NAME('dbo.UITMPlanProducts1','OBJECT','SELECT'),"
                        "HAS_PERMS_BY_NAME('dbo.UITMPlanOrders1','OBJECT','SELECT'),"
                        "HAS_PERMS_BY_NAME('dbo.UITMPlanMap1','OBJECT','SELECT')").fetchone()
                    cache['plan_ready']=all(access)
                    if access[0]:
                        suppliers=supplier_lookup(cur)
                except Exception as exc:
                    # Older installations can continue using the forecast alone.
                    cache['plan_ready']=False
                    print('Supplier lookup unavailable:',type(exc).__name__,flush=True)
            cache.update(time=monotonic(),data=data,suppliers=suppliers)
        if with_suppliers:
            return cache['data'],cache['suppliers']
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


# Older supervisors omit commission.py. Keep stock planning available in that case.
commission_preview = None
commission_dir = Path(r'C:\Program Files\UITM Uptime\private')


def commission_month():
    return datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')  # Malaysia


commission_sessions = {}
commission_attempts = deque()
commission_lock = Lock()
COMMISSION_TTL = 1800


def commission_record():
    try:
        if is_demo():
            return demo_commission_record
        return (commission_dir/'commission-access.auth').read_text('ascii').strip()
    except (OSError, UnicodeError):
        raise HTTPException(503,'Commission is locked. Ask the administrator to install the access file.')


@app.post('/api/commission/unlock')
def unlock_commission(request:Request,response:Response,token=Depends(authorize)):
    supplied=request.headers.get('x-commission-password','')
    with commission_lock:
        now=monotonic()
        while commission_attempts and commission_attempts[0]<=now-60:
            commission_attempts.popleft()
        if len(commission_attempts)>=8:
            raise HTTPException(429,'Wait one minute before trying again.')
        record=commission_record()
        try:
            valid=1<=len(supplied)<=256 and matches(supplied,record)
        except ValueError:
            raise HTTPException(503,'Commission access file is invalid.')
        if not valid:
            commission_attempts.append(now)
            raise HTTPException(403,'Check the Commission password.')
        ticket=secrets.token_urlsafe(32)
        if browser(request):
            # Give a new Commission unlock its full day even on an older login.
            with portal_db() as db:
                changed=db.execute('UPDATE portal_sessions SET grant_hash=?,expires=? WHERE id=? AND expires>?',
                    (grant_hash(ticket,record),time()+PORTAL_TTL,portal_id(token),time()))
                if not changed.rowcount:
                    raise HTTPException(401,'Sign in again')
            cookie(response,'uitm',token,PORTAL_TTL)
            cookie(response,'uitm-pay',ticket,PORTAL_TTL)
            return {'seconds':PORTAL_TTL}
        commission_sessions[token]=(ticket,now+COMMISSION_TTL,record)
        return {'ticket':ticket,'seconds':COMMISSION_TTL}


def commission_ticket(request):
    if browser(request):
        return request.cookies.get(cookie_name('uitm-pay'),'')
    return request.headers.get('x-commission-ticket','')


def authorize_commission(request:Request,token=Depends(authorize)):
    supplied=commission_ticket(request)
    if browser(request):
        expected=request.state.portal[1]
        if not expected or not supplied or not secrets.compare_digest(expected,grant_hash(supplied,commission_record())):
            raise HTTPException(403,'Unlock Commission to continue.')
        return token
    grant=commission_sessions.get(token)
    if (not grant or grant[1]<=monotonic() or not supplied.isascii()
            or not secrets.compare_digest(grant[0],supplied) or grant[2]!=commission_record()):
        raise HTTPException(403,'Unlock Commission to continue.')
    return token


@app.post('/api/commission/lock')
def lock_commission(request:Request,token=Depends(authorize)):
    if browser(request):
        with portal_db() as db:
            db.execute('UPDATE portal_sessions SET grant_hash=NULL WHERE id=?',(portal_id(token),))
    with commission_lock:
        grant=commission_sessions.get(token)
        if grant and grant[0]==commission_ticket(request):
            commission_sessions.pop(token,None)
    response=Response(status_code=204)
    if browser(request):
        cookie(response,'uitm-pay','',0)
    return response


@app.post('/api/commission',dependencies=[Depends(authorize_commission)])
def commission_report(period:str='', export:bool=False):
    stage=['initialization']
    try:
        return build_commission(period,export,stage)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503,f'Commission {stage[0]} failed ({type(exc).__name__}).') from exc


# The service can write to the restricted release state directory. Its
# non-versioned folders survive upgrades and rollbacks. Never write to SQL.
import json
import hashlib
import tempfile
from decimal import Decimal
from datetime import date
from threading import RLock

rules_lock=RLock()
preview_tokens={}
demo_storage=None


def is_demo():
    return getattr(api,'preview',False) and commission_preview is not None


def rules_directory():
    global demo_storage
    if is_demo():
        if demo_storage is None:
            demo_storage=tempfile.TemporaryDirectory()
        return Path(demo_storage.name)
    if commission_dir.name=='private':
        return commission_dir.parent/'releases'/'commission-rules'
    return commission_dir/'commission-rules'


def read_policy():
    if is_demo():
        return commission_preview()[0]
    try:
        policy=json.loads((commission_dir/'commission-policy.json').read_text('utf-8-sig'))
        schedule=commission_dir/'commission-targets.json'
        if schedule.is_file():
            policy['monthly_targets']=json.loads(schedule.read_text('utf-8-sig'))
        customers=commission_dir/'commission-customers.json'
        if customers.is_file():
            policy['increases']=json.loads(customers.read_text('utf-8-sig'))
        if 'targets_by_year' not in policy:
            policy['targets_by_year']={'2027':dict(targets=policy['targets'],group_target=policy.get('group_target'))}
        return policy
    except (OSError,ValueError,KeyError):
        raise HTTPException(503,'Commission policy or monthly targets unavailable.')


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,allow_nan=False).encode()).hexdigest()


def active_annual_rules(data):
    """Update untouched legacy sales filters without rewriting archived versions."""
    from commission import AnnualRules,TargetFilter
    plan=AnnualRules.model_validate(data)
    settings=plan.salesRules
    if 'repRulesVersion' not in settings.model_fields_set:
        for rule in settings.repRules:
            if rule.name in ('Coloplast','PT self-payment') and rule==TargetFilter(name=rule.name,categories=[rule.name]):
                rule.include=True
            elif rule==TargetFilter(name='Deposit',ledgers=['302-1500']):
                rule.enabled=False
            elif rule==TargetFilter(name='Outside sales ledger · 502-1000',ledgers=['502-1000']):
                rule.enabled=False
                rule.name='Ledger 502-1000'
    return plan


def rule_state():
    from commission import initial_rules
    policy=read_policy()
    plans=initial_rules(policy)
    store=rules_directory()
    history={}
    drafts={}
    try:
        for path in store.glob('[0-9][0-9][0-9][0-9].json'):
            year=int(path.stem)
            saved=json.loads(path.read_text('utf8'))
            # Older versions have no customer settings. Explicitly removing
            # every increase on a newer version leaves an empty list.
            def upgrade(data):
                data.setdefault('increases',policy.get('increases',[]))
            for entry in saved['versions']:
                upgrade(entry['rules'])
                if 'original' in entry:
                    upgrade(entry['original'])
            if saved.get('draft'):
                upgrade(saved['draft'])
            history[year]=saved['versions']
            if saved.get('draft'):
                drafts[year]=active_annual_rules(saved['draft']).model_dump(mode='json')
            if history[year]:
                plans[year]=active_annual_rules(history[year][-1]['rules'])
    except (OSError,ValueError,KeyError,TypeError):
        raise HTTPException(503,'Cannot read published commission rules. Check the server files.')
    revision=digest([policy,history,drafts])
    return policy,plans,history,drafts,revision


def persist_rules(year,versions,draft):
    store=rules_directory()
    try:
        store.mkdir(exist_ok=True,parents=True)
        with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=store,delete=False) as handle:
            path=Path(handle.name)
            json.dump(dict(versions=versions,draft=draft),handle,allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
        path.replace(store/f'{year}.json')
    except OSError:
        raise HTTPException(503,'Unable to save rules. Check the server storage permissions.')
    finally:
        if 'path' in locals():
            path.unlink(missing_ok=True)


def json_result(data):
    def number(value):
        if isinstance(value,Decimal):
            return float(value)
        raise TypeError('Unexpected value in commission result')
    return Response(json.dumps(data,default=number,allow_nan=False,separators=(',',':')),media_type='application/json')


def get_receipts(policy,period,current,stage,plans=None):
    from commission import live_source
    if is_demo():
        return commission_preview()[1],'Sample transactions'
    ledger=commission_dir/'commission-ledger.json'
    if ledger.is_file():
        try:
            return json.loads(ledger.read_text('utf-8-sig')),'Imported ledger'
        except (OSError,ValueError):
            raise HTTPException(503,'Cannot read the imported commission ledger.')
    stage[0]='connection'
    try:
        with closing(api.connect()) as db:
            db.timeout=40
            cur=db.cursor()
            api.verify(cur)
            stage[0]='query'
            extended=cur.execute("SELECT OBJECT_ID(N'dbo.UITMCommission2',N'V')").fetchone()[0]
            query="""SELECT DocNo,DocDate,DebtorCode,SalesAgent,DtlKey,ItemCode,ItemBrand,
                UOM,Qty,LocalSubTotalExTax,LocalTotalCost,PaidOn,Allocation,Applied,CreditDate,CheckLink"""
            classified=extended and cur.execute("SELECT OBJECT_ID(N'dbo.UITMCommissionClassified',N'V')").fetchone()[0]
            cur.execute(query+(',ReferenceNo,RecordKind,Ledger,ProjectCode,SalesCategory FROM dbo.UITMCommissionClassified' if classified else
                               ',ReferenceNo,RecordKind FROM dbo.UITMCommission2' if extended else
                               ' FROM dbo.UITMCommission1'))
            stage[0]='allocation'
            source=live_source(cur,policy,period,current,plans)
            if not classified:
                source['notes'].append('Ledger and project codes unavailable. Check sales classifications before payout.')
            if not extended:
                source['notes'].append('Server update required. OR numbers and credit amounts are unavailable. Credited invoices are held for review.')
            return source,'AutoCount (provisional)'
    except Exception as exc:
        raise HTTPException(503,f'Commission {stage[0]} failed ({type(exc).__name__}).') from exc


def build_commission(period,export,stage):
    from commission import report,workbook
    stage[0]='policy'
    with rules_lock:
        policy,plans,history,_,revision=rule_state()
    current=commission_month()
    calendar=[f'{year}-{month:02d}' for year in sorted(plans) for month in range(1,13)]
    if period and period not in calendar:
        raise HTTPException(422,'Select an available commission month.')
    future=bool(period and period>current)
    if future:
        source,label=dict(lines=[]),'Targets only'
    else:
        source,label=get_receipts(policy,period,current,stage,plans)
        candidates=[m for m in source['months'] if m<=current and m in calendar]
        period=period or max(candidates,default=max((m for m in calendar if m<=current),default=calendar[0]))
    stage[0]='calculation'
    year=int(period[:4])
    result=report(policy,source['lines'],period,source.get('adjustments',[]),plans=plans)
    result['notes'].extend(source.get('notes',[]))
    if future:
        result['notes'].append('Future collection month. Sales and commissions will update when the month begins.')
    if label.startswith('AutoCount'):
        result['notes'].append('Only linked receipts from January 2026 are included. Check unresolved allocations, prepayments and missing costs before payout.')
    if result['rows'][-1]['target'] is None:
        result['notes'].append('Manager override requires a confirmed group target.')
    version=len(history.get(year,[]))
    result.update(months=calendar,demo=is_demo(),source=label,future=future,revision=revision,version=version)
    if export:
        stage[0]='export'
        return Response(workbook(result,plans=plans,history=history),
                        media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    stage[0]='serialization'
    return json_result(result)


@app.get('/api/commission/rules',dependencies=[Depends(authorize_commission)])
def rule_catalog(year:int|None=None,version:int|None=None):
    from commission import AnnualRules,initial_rules
    with rules_lock:
        policy,plans,history,drafts,revision=rule_state()
        if version is not None:
            versions=history.get(year,[])
            if version==0 and year in initial_rules(policy):
                if versions and 'original' in versions[0]:
                    return AnnualRules.model_validate(versions[0]['original']).model_dump(mode="json")
                return initial_rules(policy)[year]
            if version<1 or version>len(versions):
                raise HTTPException(404,'Version unavailable.')
            return AnnualRules.model_validate(versions[version-1]['rules']).model_dump(mode="json")
        return dict(plans=plans,drafts=drafts,revision=revision,current=commission_month(),
                    history={y:[v['at'] for v in versions] for y,versions in history.items()},
                    originals=list(initial_rules(policy)))


class RulesAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['draft','preview','publish','discard','delete']
    year:int=Field(ge=2026,le=2199)
    revision:str=Field(max_length=64)
    rules:dict|None=None
    period:str=Field(default='',max_length=7)
    confirmation:str=Field(default='',max_length=100)


def preview_rules(policy,plans,candidate,period):
    from commission import report
    current=commission_month()
    if period>current or period not in [f'{y}-{m:02d}' for y in plans for m in range(1,13)]:
        raise HTTPException(422,'Choose a current or past month to compare.')
    year=int(period[:4])
    source,label=get_receipts(policy,period,current,['preview'],plans)
    def simulate(config):
        result=report(policy,source['lines'],period,source.get('adjustments',[]),plans=config)
        return dict(rows=[{k:row[k] for k in ('agent','name','target','rate','sales','total','pending','issues')}
                          for row in result['rows']],
                    otherSales=result['otherSales'],notes=result['notes']+source.get('notes',[]),pools=result['pools'])
    # Compare the same transactions. Older invoices keep their original plans.
    before=simulate(plans)
    after=simulate({**plans,year:candidate.model_copy(update={'year':year})})
    return dict(before=before,after=after,source=label,period=period)


@app.post('/api/commission/rules')
def edit_rules(change:RulesAction,token=Depends(authorize_commission)):
    from commission import AnnualRules
    from pydantic import ValidationError
    year=change.year
    if change.action not in ('discard','delete'):
        try:
            candidate=AnnualRules.model_validate(change.rules)
        except ValidationError as ex:
            error=ex.errors()[0]
            where=' › '.join(map(str,error['loc']))
            message=error['msg'].removeprefix('Value error, ')
            raise HTTPException(422,(where+' · ' if where else '')+message)
        if year!=candidate.year:
            raise HTTPException(422,'Rule year does not match.')
        data=candidate.model_dump(mode='json')
        if len(json.dumps(data))>500000:
            raise HTTPException(422,'This policy is too large.')
    with rules_lock:
        policy,plans,history,drafts,revision=rule_state()
        if revision!=change.revision:
            raise HTTPException(409,'Rules changed since you opened the editor. Reopen it to load the latest version.')
        versions=history.get(year,[])
        if change.action=='delete':
            if change.confirmation!=f'delete {year}':
                raise HTTPException(409,'Confirm the year to delete.')
            if year not in drafts and not versions:
                raise HTTPException(409,'Only added years can be deleted.')
            from commission import initial_rules
            if year in initial_rules(policy):
                raise HTTPException(409,'Original years cannot be deleted.')
            if versions and year<=int(commission_month()[:4]):
                raise HTTPException(409,'Published years that have started are kept for historical commissions.')
            # Remove the whole year atomically. Retain the file outside the
            # active YYYY.json catalog for recovery and allow reusing the year.
            store=rules_directory()
            try:
                archive=store/'deleted'
                archive.mkdir(exist_ok=True)
                (store/f'{year}.json').replace(archive/f'{year}-{secrets.token_hex(12)}.json')
            except OSError:
                raise HTTPException(503,'Could not delete the year. Check storage permissions.')
            preview_tokens.clear()
            return {'deleted':year}
        if change.action=='discard':
            if year not in drafts:
                raise HTTPException(409,'No saved draft for this year.')
            persist_rules(year,versions,None)
            return {'saved':True}
        if change.action=='draft':
            persist_rules(year,versions,data)
            return {'saved':True}
        if change.action=='publish':
            record=preview_tokens.get(token)
            if not record or record[:3]!=(change.confirmation,revision,digest(data)) or monotonic()>record[3]:
                raise HTTPException(409,'Preview these rules before publishing.')
            stamp=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
            record=dict(at=stamp,rules=data)
            if year in plans and not versions:
                record['original']=plans[year].model_dump(mode='json')
            persist_rules(year,versions+[record],None)
            preview_tokens.pop(token,None)
            return {'version':len(versions)+1}
    try:
        result=preview_rules(policy,plans,candidate,change.period)
    except (KeyError,ValueError,ArithmeticError,TypeError):
        raise HTTPException(422,'Check the roster, rates and adjustment assignments.')
    with rules_lock:
        for k,v in list(preview_tokens.items()):
            if v[3]<monotonic():
                preview_tokens.pop(k,None)
        ticket=secrets.token_urlsafe(32)
        preview_tokens[token]=(ticket,revision,digest(data),monotonic()+900)
    return json_result(dict(**result,confirmation=ticket))


# Probe once on startup. Health requests never query SQL or return report data.
commission_status='starting'

def check_commission():
    global commission_status
    stage=['initialization']
    try:
        build_commission('',False,stage)
        stage[0]='rule storage'
        store=rules_directory()
        store.mkdir(exist_ok=True,parents=True)
        with tempfile.NamedTemporaryFile(dir=store):
            pass
    except Exception:
        commission_status=stage[0]
    else:
        commission_status='ready'


def start_commission_check():
    from threading import Thread
    if not getattr(api,'preview',False):
        # Fail the supervisor's preflight before switching traffic if unwritable.
        with portal_db() as db:
            db.execute('DELETE FROM portal_sessions WHERE expires<=?',(time(),))
        Thread(target=check_commission,daemon=True).start()


app.router.add_event_handler('startup',start_commission_check)


@app.get('/health/commission',include_in_schema=False)
def commission_health():
    return {'startup':commission_status}


@app.get('/api/forecast',dependencies=[Depends(authorize)])
def forecast(lookback:int=Query(3,ge=1,le=12),fmt:str=Query('json',pattern='^(json|csv|xlsx)$'),search:str=Query('',max_length=120),review:bool=False):
    try:
        inputs,suppliers=snapshot(with_suppliers=True)
        data=calculate(*inputs,lookback)
    except Exception as exc:
        print('Forecast unavailable:',type(exc).__name__,flush=True)
        raise HTTPException(503,'Check SQL access and data.')
    # Add the display column after calculating so the forecast and the
    # deployment supervisor retain their original inputs and row format.
    data['headers'].insert(0,'Supplier / Principal')
    for row in data['rows']:
        supplier=suppliers.get(row[0].upper(),'Unassigned') if suppliers is not None else 'Unavailable'
        row.insert(0,supplier)
    if fmt=='json':
        data['issues']={r[1]:r[-1] for r in data['rows'] if r[-1]}
        data['rows']=[r[:-1] for r in data['rows']]
        data['source']='Sample data' if getattr(api,'preview',False) else 'AutoCount'
        data['planning_enabled']=bool(getattr(api,'preview',False) or cache.get('plan_ready'))
        return data
    rows=[r[:-1] for r in data['rows'] if search.strip().lower() in ' '.join(r[:3]).lower() and (not review or r[-1])]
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
