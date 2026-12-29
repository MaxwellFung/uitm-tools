"""Initialise missing reporting objects only, in a single transaction."""
from pathlib import Path
import sys

# Windows embedded Python uses python313._pth and omits the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pyodbc
from api import DSN,FIELDS

def provision(cur):
    cur.execute('SET XACT_ABORT ON')
    cur.execute(r"""
    IF SUSER_ID(N'DB-SERVER\readonly') IS NULL
        CREATE LOGIN [DB-SERVER\readonly] FROM WINDOWS;
    IF USER_ID(N'DB-SERVER\readonly') IS NULL
        CREATE USER [DB-SERVER\readonly] FOR LOGIN [DB-SERVER\readonly];
    IF NOT EXISTS(SELECT 1 FROM sys.database_principals
        WHERE name=N'DB-SERVER\readonly' AND type='U' AND sid=SUSER_SID(N'DB-SERVER\readonly'))
        THROW 51000,'Unexpected reader mapping',1;
    IF EXISTS(SELECT 1 FROM sys.database_role_members m
        WHERE m.member_principal_id=USER_ID(N'DB-SERVER\readonly') AND
        USER_NAME(m.role_principal_id)<>'AppInvoiceReader_v1')
        THROW 51001,'Use a dedicated reader without other database roles',1;
    IF DATABASE_PRINCIPAL_ID(N'AppInvoiceReader_v1') IS NULL
        CREATE ROLE AppInvoiceReader_v1 AUTHORIZATION dbo;
    """)
    for name,sql in [('AppInvoiceHeaders_v1',f'CREATE VIEW dbo.AppInvoiceHeaders_v1 AS SELECT {FIELDS} FROM dbo.IV'),
                     ('UITMForecastStock1',Path(__file__).with_name('stock.sql').read_text()),
                     ('UITMForecastDemand1',Path(__file__).with_name('demand.sql').read_text())]:
        if cur.execute("SELECT OBJECT_ID(?, 'V')",'dbo.'+name).fetchone()[0] is None:
            cur.execute(sql)
        cur.execute('GRANT SELECT ON OBJECT::dbo.'+name+r' TO [DB-SERVER\readonly]')
    cur.execute(r"""IF NOT EXISTS(SELECT 1 FROM sys.database_role_members
       WHERE member_principal_id=USER_ID(N'DB-SERVER\readonly')
       AND role_principal_id=DATABASE_PRINCIPAL_ID('AppInvoiceReader_v1'))
       ALTER ROLE AppInvoiceReader_v1 ADD MEMBER [DB-SERVER\readonly]""")

if __name__=='__main__':
    from site_server import calculate,read
    with pyodbc.connect(DSN,timeout=8,autocommit=False) as db:
        db.timeout=60
        cur=db.cursor()
        ready=cur.execute(r"""SELECT CASE WHEN OBJECT_ID('dbo.AppInvoiceHeaders_v1','V') IS NOT NULL
           AND OBJECT_ID('dbo.UITMForecastStock1','V') IS NOT NULL
           AND OBJECT_ID('dbo.UITMForecastDemand1','V') IS NOT NULL
           AND IS_ROLEMEMBER('AppInvoiceReader_v1',N'DB-SERVER\readonly')=1 THEN 1 ELSE 0 END""").fetchone()[0]
        if not ready:
            print('Create missing SQL login, user, reporting role and views. Grant readonly SELECT on three reporting views in AED_UITSB.')
            if input('Type YES to continue: ').strip()!='YES':
                raise SystemExit('Database setup cancelled')
            provision(cur)
        rows=calculate(*read(cur),3)['rows']
        if not rows or all(row[-1] for row in rows):
            raise SystemExit('No usable forecast. Uncommitted SQL setup rolled back.')
        db.commit()
        print('Reporting views ready. Products:',len(rows))
