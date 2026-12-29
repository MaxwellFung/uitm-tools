import secrets
import sys
from contextlib import closing
from datetime import date
import uvicorn
from fastapi import FastAPI, Depends, HTTPException, Query, Response
from fastapi.security import APIKeyHeader
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel

# Local Windows shared memory only. Never substitute a network address.
DSN = (r'DRIVER={ODBC Driver 18 for SQL Server};SERVER=lpc:.\A2006;'
       'DATABASE=AED_UITSB;Trusted_Connection=Yes;Encrypt=Yes;TrustServerCertificate=Yes;')
FIELDS = 'DocKey, DocNo, DocDate, CurrencyCode, NetTotal, Tax, FinalTotal, Cancelled, DocStatus'
SOURCE = 'dbo.AppInvoiceHeaders_v1'
ROLE = 'AppInvoiceReader_v1'
app = FastAPI(title='Local invoice pilot', version='2', docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1'])
key = APIKeyHeader(name='X-API-Key', auto_error=False)
secret = secrets.token_urlsafe(32)

class Header(BaseModel):
    id: str
    number: str | None
    date: date | None
    currency: str | None
    net_total: str | None
    tax: str | None
    final_total: str | None
    cancelled_raw: str | None
    status_raw: str | None

def auth(value: str | None = Depends(key)):
    if not value or not secrets.compare_digest(value.encode(), secret.encode()):
        raise HTTPException(401, 'Session key required')

def connect():
    import pyodbc
    db = pyodbc.connect(DSN, timeout=5, readonly=True, autocommit=True)
    db.timeout = 10
    return db

def verify(cur):
    checks = cur.execute(f"""SELECT CONNECTIONPROPERTY('net_transport'),
        IS_SRVROLEMEMBER('sysadmin'), IS_MEMBER('db_owner'), IS_MEMBER('{ROLE}'),
        HAS_PERMS_BY_NAME('dbo.IV','OBJECT','SELECT'),
        HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CONTROL')""").fetchone()
    if tuple(checks) not in [('Shared memory',0,0,1,0,0),('Shared memory',0,0,1,None,0)]:
        raise PermissionError('Use the dedicated invoice reader account. See README.txt.')
    cur.execute(f'SELECT TOP (0) {FIELDS} FROM {SOURCE}')

def text_value(v):
    return None if v is None else str(v)

@app.get('/health')
def health():
    return {'api':'running'}

@app.get('/v1/invoices', dependencies=[Depends(auth)])
def invoices(response: Response, limit: int = Query(10, ge=1, le=100),
             before_key: int | None = Query(None, ge=1, le=9223372036854775807)) -> list[Header]:
    """All statuses, descending DocKey. Use the last id as before_key for the next page."""
    response.headers['Cache-Control'] = 'no-store'
    clause = '' if before_key is None else ' WHERE DocKey < ?'
    params = (limit,) if before_key is None else (limit,before_key)
    try:
        with closing(connect()) as db:
            cur = db.cursor()
            verify(cur)
            rows = cur.execute(f'SELECT TOP (?) {FIELDS} FROM {SOURCE}{clause} ORDER BY DocKey DESC',
                               *params).fetchall()
            return [Header(id=str(k),number=text_value(n),date=d.date() if hasattr(d,"date") else d,currency=text_value(c),
                           net_total=text_value(net),tax=text_value(t),final_total=text_value(f),
                           cancelled_raw=text_value(x),status_raw=text_value(s))
                    for k,n,d,c,net,t,f,x,s in rows]
    except Exception as exc:
        print('Invoice request failed:',type(exc).__name__)
        raise HTTPException(503,'Invoice source unavailable') from None

if __name__ == '__main__':
    with closing(connect()) as db:
        cur = db.cursor()
        if sys.argv[1:] == ['check']:
            cur.execute(f'SELECT TOP (0) {FIELDS} FROM dbo.IV')
            print('PASS: SQL connection and nine invoice columns verified. No invoice rows returned.')
            sys.exit(0)
        verify(cur)
    print('Private X-API-Key (do not share):',secret)
    print('Run Test.cmd in a separate window. Ctrl+C stops the API.')
    uvicorn.run(app,host='127.0.0.1',port=8766,access_log=False,proxy_headers=False)
