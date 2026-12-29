from pathlib import Path
import sys
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
sys.path.insert(1,r'C:\AutoCount-Invoices')
from site_server import api,read,calculate
import pyodbc
print('This will create two reporting views in AED_UITSB and give DB-SERVER\\readonly SELECT on them.')
print('No invoice or stock rows will be changed. Existing views will not be overwritten.')
if input('Type YES to install, or press Enter to cancel: ').strip()!='YES':
    sys.exit('Cancelled.')
with pyodbc.connect(api.DSN,timeout=8,autocommit=False) as db:
    db.timeout=40
    cur=db.cursor()
    cur.execute('SET XACT_ABORT ON')
    if cur.execute("SELECT USER_ID(N'DB-SERVER\\readonly')").fetchone()[0] is None:
        raise RuntimeError('Missing mapped reader. No changes made.')
    for file,name in [('stock','UITMForecastStock1'),('demand','UITMForecastDemand1')]:
        cur.execute((root/(file+'.sql')).read_text(encoding='utf-8'))
        cur.execute('GRANT SELECT ON OBJECT::dbo.'+name+' TO [DB-SERVER\\readonly]')
    data=calculate(*read(cur),3)
    print('Products:',len(data['rows']),'  Need review:',sum(bool(r[-1]) for r in data['rows']))
    print('Period:',data['period'],'  Missing months:',data['missing'])
    if not data['rows'] or all(r[-1] for r in data['rows']):
        raise RuntimeError('No usable forecasts. Setup cancelled.')
    db.commit()
print('Setup complete. Launch as readonly.')
