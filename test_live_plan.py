"""Run reporting projections against synthetic input, independently of AutoCount."""
from datetime import date, datetime
from decimal import Decimal as D
from unittest import TestCase
import sqlite3
import re
from prepare_planning import render
from forecast import build_plan_source, calculate_plan
from planning import PlanRequest


class LivePlan(TestCase):
    def test_reporting_inputs(self):
        pairs={f'~0000000{i}':f'~0000001{i}' for i in range(3)}
        script=render(pairs)
        self.assertNotIn('-- PRIVATE_PAIRS',script)
        self.assertIn('REVERT;',script)
        sql=script.split("$views = @'\n")[1].split("\n'@")[0]
        self.assertEqual(len(re.split(r'(?m)^GO$',sql)),4)
        # SQLite fixture exercises window ranking, grouping and line filters.
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
        CREATE TABLE Item(ItemCode,Description,BaseUOM,MainSupplier);
        CREATE TABLE ItemUOM(ItemCode,UOM,Rate);
        CREATE TABLE Creditor(AccNo,CompanyName);
        INSERT INTO Creditor VALUES(1,'Demo');
        INSERT INTO Item VALUES('bulk','Bulk','VIAL',1),('retail','Retail','VIAL',1);
        INSERT INTO ItemUOM VALUES('bulk','VIAL',1),('retail','VIAL',1);
        """)
        for kind in ['PO','SO','PI']:
            db.execute(f'CREATE TABLE {kind}(DocKey,CreditorCode,DocDate,CurrencyCode,Cancelled,DocStatus,Transferable)')
            db.execute(f'CREATE TABLE {kind}DTL(DocKey,DtlKey,ItemCode,UnitPrice,Rate,Qty,TransferedQty,SmallestQty,FOCQty,FOCTransferedQty,EstimatedDeliveryDate,DeliveryDate,Transferable)')
            db.execute(f"INSERT INTO {kind} VALUES(1,1,'2026-11-01','AUD','F','A','T'),(2,1,'2026-12-01','AUD','T','A','T')")
        db.executescript("""
        INSERT INTO PODTL VALUES(1,1,'bulk',15,1,100,40,100,0,0,NULL,'2027-01-10','T'),
         (2,2,'bulk',19,1,200,0,200,0,0,NULL,'2027-01-10','T'),
         (1,3,'retail',18,1,5,5,5,0,0,NULL,'2027-01-10','T');
        INSERT INTO PIDTL VALUES(1,1,'retail',50,5,3,3,15,0,0,NULL,NULL,'T');
        INSERT INTO SODTL VALUES(1,1,'retail',0,5,10,4,50,0,0,NULL,'2026-12-01','T');
        """)
        for view in sql.split('\nGO\n')[:2]:
            db.execute(view.replace('dbo.','').replace('CONVERT(date,due)','date(due)'))
        products=db.execute('SELECT * FROM UITMPlanProducts1').fetchall()
        orders=db.execute('SELECT * FROM UITMPlanOrders1').fetchall()
        self.assertEqual(len(orders),2)
        orders=[(sku,k,date.fromisoformat(day),D(q),bad) for sku,k,day,q,bad in orders]
        sales=[('retail','Retail','VIAL',date(2026,11,1),'VIAL',D(20),1,1,0,0)]
        args=([],sales,datetime(2026,12,29),date(2026,12,28),products,orders,[('bulk','retail')])
        snapshot=build_plan_source(*args)
        result=calculate_plan(snapshot,PlanRequest(lookback=1))
        quiet=calculate_plan(snapshot,PlanRequest(lookback=2))['rows'][0]
        self.assertEqual(quiet['average'],10)
        self.assertEqual(len(result['rows']),1)
        r=result['rows'][0]
        from site_server import supplier_lookup
        db.execute("ATTACH DATABASE ':memory:' AS dbo")
        db.execute('CREATE TABLE dbo.UITMPlanProducts1 AS SELECT * FROM main.UITMPlanProducts1')
        db.execute("INSERT INTO dbo.UITMPlanProducts1(ItemCode,supplier) VALUES (' Unassigned1 ',NULL)")
        suppliers=supplier_lookup(db.cursor())
        self.assertEqual(suppliers['RETAIL'],r['supplier'])
        self.assertEqual(suppliers['UNASSIGNED1'],'Unassigned')
        self.assertEqual((r['price'],r['stock'],r['incoming'],r['pending'],r['balance']),(10,0,60,30,30))
        self.assertEqual(r['schedule'][0]['qty'],30)
        self.assertEqual(r['cost'],1300)
        self.assertEqual(r['price_source'],'PI 2026-11-01')
        self.assertEqual(build_plan_source(*args)['revision'],snapshot['revision'])
        orders.append(('retail','SO',None,None,1))
        bad=build_plan_source(*args)
        self.assertNotEqual(bad['revision'],snapshot['revision'])
        self.assertIsNone(calculate_plan(bad,PlanRequest(lookback=1))['rows'][0]['units'])

    def test_signed_planning_demand(self):
        pairs={f'~0000000{i}':f'~0000001{i}' for i in range(3)}
        sql=render(pairs).split("$views = @'\n")[1].split("\n'@")[0].split('\nGO\n')[-1]
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.executescript("""
        CREATE TABLE UITMPlanProducts1(ItemCode,label,BaseUOM,BaseRate);
        INSERT INTO UITMPlanProducts1 VALUES ('A','Demo','VIAL',1);
        """)
        for table in ('IV','CN'):
            db.execute(f'CREATE TABLE {table}(DocKey,DocDate,Cancelled)')
            db.execute(f'CREATE TABLE {table}DTL(DocKey,ItemCode,UOM,Rate,Qty,SmallestQty,LocalSubTotal)')
            db.execute(f"INSERT INTO {table} VALUES(1,'2026-10-12','F'),(2,'2026-11-01','F'),(3,'2026-11-10','T'),(4,'2026-12-02','F')")
        db.executescript("""
        INSERT INTO IVDTL VALUES (1,'A','VIAL',1,10,10,100),(1,'A','VIAL',1,2,2,0),
        (1,'A','VIAL',1,-1,-1,-10),(2,'A','VIAL',1,5,5,50),
        (3,'A','VIAL',1,20,20,100),(4,'A','VIAL',1,7,7,70);
        INSERT INTO CNDTL VALUES (1,'A','VIAL',1,-3,-3,-30),(2,'A','VIAL',1,5,5,50),
        (3,'A','VIAL',1,40,40,400);
        """)
        sql=sql.replace('dbo.','').replace('CONVERT(nvarchar(16),Cancelled)','Cancelled')
        sql=sql.replace('DATEADD(month,DATEDIFF(month,0,DocDate),0)',"date(DocDate,'start of month')")
        sql=sql.replace('DATEADD(month,DATEDIFF(month,0,GETDATE())-12,0)',"'2025-12-01'")
        sql=sql.replace('DATEADD(month,DATEDIFF(month,0,GETDATE()),0)',"'2026-12-01'")
        db.execute(sql)
        rows=db.execute('SELECT PeriodStart,units,Unclear,mismatch FROM UITMPlanDemand1 ORDER BY PeriodStart').fetchall()
        self.assertEqual(rows,[('2026-10-01',8,0,0),('2026-11-01',0,0,0)])
