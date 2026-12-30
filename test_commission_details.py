"""Receipt references, net sales and monthly commission adjustments."""
from datetime import date
from io import BytesIO
from pathlib import Path
import json
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from pydantic import ValidationError

from commission import AnnualRules, initial_rules, live_source, num, report, workbook
import site_server as server


class DetailsTests(TestCase):
    def setUp(self):
        self.policy=dict(names=['Rep','Manager'],agents=['A','M'],targets={'Demo':[100]},
                         group_target=100,rates=[[1.7,2.5]],units=[2],annual=[['Demo',100,5,10,100,20]],
                         nil=[],excluded=['C','D'],increases=[dict(customer='AC-01',name='Agency',percent=3)])
        self.invoice=dict(invoice='IV-1',line=1,agent='A',date='2026-11-01',item='Item',
                          principal='Demo',customer='ac-01',net=100,cost=70,
                          payments=[['2026-11-15',100,'OR-1']])

    def result(self,period='2026-11',**kw):
        return report(self.policy,[dict(self.invoice,**kw)],period)

    def sheet(self,result):
        result.update(source='Test',version=1)
        with ZipFile(BytesIO(workbook(result))) as book:
            return book.read('xl/worksheets/sheet1.xml').decode()

    def test_increase_applies_to_commission_only(self):
        result=self.result()
        rep,mgr=result['rows']
        self.assertEqual([rep['total'],mgr['total']],[num('3.09'),num('1.03')])
        self.assertEqual([rep['sales'],mgr['sales'],rep['pct'],rep['base']],[100]*4)
        self.assertIn('1.03',rep['details'][0][9])
        self.assertIn('OR-1',self.sheet(result))
        self.assertEqual(self.result(customer='AC-012')['rows'][0]['total'],3)
        self.assertEqual(self.result(item='REAGENT-T',tests=100)['rows'][0]['total'],num('15.45'))
        self.assertEqual(self.result(cost=90)['rows'][0]['total'],0)
        plans=initial_rules(self.policy)
        plans[2027].increases=[]
        late=dict(self.invoice,payments=[['2027-01-20',100,'OR-2']])
        self.assertEqual(report({},[late],'2027-01',plans=plans)['rows'][0]['total'],num('3.09'))
        settings=plans[2026].model_dump(mode='json')
        settings['increases'].append(dict(customer='ac-01',name='Duplicate',percent=3))
        with self.assertRaises(ValidationError):
            AnnualRules.model_validate(settings)

    def test_partial_receipts_and_credit_against_unpaid_balance(self):
        payments=[['2026-11-03',40,'OR-2'],['2026-11-10',40,'OR-3']]
        credits=[['2026-12-10',20,'CN-A']]
        prior=self.result(payments=payments,credits=credits)['rows'][0]
        self.assertEqual((prior['sales'],prior['total'],prior['pending']),(100,num('2.47'),num('.62')))
        self.assertEqual([d[1] for d in prior['details']],['OR-2','OR-3',''])
        after=self.result('2026-12',payments=payments,credits=credits)
        rep,mgr=after['rows']
        self.assertEqual([rep['sales'],mgr['sales'],after['pools'][0][2]],[-20,-20,80])
        self.assertEqual([rep['total'],rep['pending'],mgr['total']],[0,0,0])
        self.assertEqual(rep['details'][0][-1],'CN-A')
        self.assertIn('CN-A',self.sheet(after))

    def test_credit_reverses_excess_once_at_original_rate(self):
        credits=[['2026-12-01',25,'CN-1'],['2027-01-02',75,'CN-2']]
        periods=['2026-11','2026-12','2027-01','2027-02']
        monthly=[self.result(m,credits=credits) for m in periods]
        self.assertEqual([r['rows'][0]['sales'] for r in monthly],[100,-25,-75,0])
        self.assertEqual([r['rows'][0]['total'] for r in monthly],list(map(num,['3.09','-.77','-2.32','0'])))
        self.assertEqual([r['standardCollections'] for r in monthly],[100,-25,-75,0])
        self.assertEqual(sum(r['rows'][1]['total'] for r in monthly),0)
        self.assertEqual(monthly[2]['pools'][0][2],-75)
        self.assertEqual(monthly[1]['rows'][0]['details'][0][10],'Credit')

    def test_same_month_credits_and_full_payment(self):
        kw=dict(payments=[['2026-11-08',80,'OR-4']],credits=[['2026-11-10',20,'CN-1']])
        rep=self.result(**kw)['rows'][0]
        self.assertEqual((rep['sales'],rep['rate'],rep['total'],rep['pending']),(80,1,num('.82'),0))
        plans=initial_rules(self.policy)
        plans[2026].full=True
        r=report({},[dict(self.invoice,**kw)],'2026-11',plans=plans)['rows'][0]
        self.assertEqual((r['total'],r['pending']),(num('.82'),0))
        self.assertEqual([d[10] for d in r['details']],['Part paid','Credit'])
        self.assertEqual(self.result(credits=[['2026-11-07',100,'CN-1']])['rows'][0]['total'],0)
        self.assertTrue(self.result(credits=[['2026-11-08',101,'CN-X']])['rows'][0]['issues'])

    def test_sm_hidden_including_adjustment_but_still_contributes(self):
        sm=dict(self.invoice,invoice='SM2601-001',payments=[['2026-11-03',100,'OR-HIDE']])
        other=dict(self.invoice,invoice='CS2601-002')
        adj=dict(invoice=sm['invoice'],period='2026-11',amount=1,agent='A',reason='Example')
        result=report(self.policy,[sm,other],'2026-11',[adj])
        for row in result['rows']:
            self.assertEqual(row['sales'],200)
            self.assertTrue(row['hiddenSM'])
            self.assertEqual(len(row['details']),1)
            self.assertEqual(len(row['details'][0]),len(result['detailHead']))
        self.assertEqual(result['rows'][0]['total'],num('7.18'))
        xml=self.sheet(result)
        self.assertNotIn('SM2601-001',xml)
        self.assertNotIn('OR-HIDE',xml)
        self.assertIn('CS2601-002',xml)

    def test_customer_settings_for_prior_versions(self):
        with TemporaryDirectory() as d,patch.object(server,'commission_dir',Path(d)),patch.object(server.api,'preview',False,create=True):
            policy=dict(self.policy)
            inc=policy.pop('increases')
            root=Path(d)
            (root/'commission-policy.json').write_text(json.dumps(policy))
            (root/'commission-customers.json').write_text(json.dumps(inc))
            old=initial_rules(policy)[2026].model_dump(mode='json')
            del old['increases']
            versions=[dict(at='old',rules=old)]
            server.persist_rules(2026,versions,old)
            catalog=server.rule_catalog()
            self.assertEqual(catalog['drafts'][2026]['increases'],inc)
            for plan in catalog['plans'].values():
                self.assertEqual(plan.increases[0].percent,3)
            server.persist_rules(2026,versions+[dict(at='new',rules=dict(old,increases=[]))],None)
            self.assertFalse(server.rule_catalog()['plans'][2026].increases)

    def test_extended_view_and_linked_credits(self):
        # Exercise the actual installer SQL. Two ORs, a direct return and
        # another allocated one must never multiply one another's rows.
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.create_function('GETDATE',0,lambda:'20261230')
        db.executescript("""
        CREATE TABLE UITMCommission1(DocNo,DocDate,DebtorCode,SalesAgent,DtlKey,ItemCode,ItemBrand,UOM,Qty,
          LocalSubTotalExTax,LocalTotalCost,PaidOn,Allocation,Applied,CreditDate,CheckLink);
        CREATE TABLE IV(DocKey,DocNo,DocDate,DebtorCode,SalesAgent,Cancelled,DocStatus);
        CREATE TABLE IVDTL(DocKey,DtlKey,ItemCode,LocalSubTotalExTax);
        CREATE TABLE Item(ItemCode,ItemBrand);
        CREATE TABLE ARInvoice(DocKey,SourceKey,SourceType,DocNo,Cancelled,DebtorCode);
        CREATE TABLE ARInvoiceDTL(DocKey,DtlKey,SourceDtlKey,LocalNetAmount);
        CREATE TABLE ARPayment(DocKey,DocNo,DocDate,Cancelled,DocStatus);
        CREATE TABLE ARPaymentKnockOff(DocKey,KnockOffDocType,KnockOffKey);
        CREATE TABLE ARPaymentKnockOffDetail(KnockOffKey,AutoKey);
        CREATE TABLE CN(DocKey,DocNo,DocDate,DebtorCode,SalesAgent,Cancelled,DocStatus);
        CREATE TABLE CNDTL(DocKey,DtlKey,FromDocType,FromDocNo,FromDocDtlKey,ItemCode,LocalSubTotalExTax);
        CREATE TABLE ARCN(DocKey,DocNo,DocDate,DebtorCode,Cancelled,DocStatus,SourceType,SourceKey);
        CREATE TABLE ARCNKnockOff(DocKey,KnockOffDocType,KnockOffDocKey,KnockOffKey);
        CREATE TABLE ARCNKnockOffDetail(KnockOffKey,AutoKey,LocalInvoiceAmt,KnockOffDtlKey);
        INSERT INTO UITMCommission1 VALUES
        ('I','20261102','B','A',2,'S','Demo','UNIT',1,100,70,'20261109',15,40,'20261201',0),
        ('I','20261102','B','A',2,'S','Demo','UNIT',1,100,70,'20261110',16,60,'20261201',0);
        INSERT INTO IV VALUES(1,'I','20261102','B','A','F','A');
        INSERT INTO IVDTL VALUES(1,2,'S',100);
        INSERT INTO ARInvoice VALUES(8,1,'IV','I','F','B');
        INSERT INTO ARInvoiceDTL VALUES(8,9,2,100);
        INSERT INTO ARPayment VALUES(11,'OR11','20261109','F','A'),(12,'OR12','20261110','F','A');
        INSERT INTO ARPaymentKnockOff VALUES(11,'RI',13),(12,'RI',14);
        INSERT INTO ARPaymentKnockOffDetail VALUES(13,15),(14,16);
        INSERT INTO CN VALUES(21,'CN21','20261201','B','A','F','A'),(22,'CN22','20261202','B','A','F','A'),
           (23,'CN23','20261203','B','A','T','A'),(24,'CN24','20261204','B','A','F','A');
        INSERT INTO CNDTL VALUES(21,51,'IV','I',2,'S',10),(22,52,NULL,NULL,NULL,'S',-15),
           (23,53,'IV','I',2,'S',30),(24,54,NULL,NULL,NULL,'S',5);
        INSERT INTO ARCN VALUES(31,'CN21','20261201','B','F','A','CN',21),(32,'CN22','20261202','B','F','A','CN',22);
        INSERT INTO ARCNKnockOff VALUES(31,'RI',8,41),(32,'RI',8,42);
        INSERT INTO ARCNKnockOffDetail VALUES(41,15,10,9),(42,16,15,9);
        """)
        sql=Path(__file__).with_name('Enable-CommissionDetails.ps1').read_text().split("$definition=@'")[1].split("'@")[0]
        db.execute(sql.replace('dbo.',''))
        records=[]
        for row in db.execute("SELECT * FROM UITMCommission2"):
            values=list(row)
            for i in (1,11,14):
                if values[i]:
                    values[i]=date.fromisoformat(values[i])
            records.append(values)
        self.assertEqual([x[-1] for x in records],['IV','IV','AR','CN','CN'])
        source=live_source(reversed(records),self.policy,'','2026-12')
        before=report(self.policy,source['lines'],'2026-11')['rows'][0]
        self.assertEqual([e[1] for e in before['details']],['OR11','OR12'])
        self.assertEqual(before['total'],3)
        after=report(self.policy,source['lines'],'2026-12')['rows'][0]
        self.assertEqual((after['sales'],after['total']),(-30,num('-.75')))
        self.assertIn('CN24',after['issues'][0])
        self.assertEqual({e[-1] for e in after['details']},{'CN21','CN22','CN24'})
        with self.assertRaises(ValueError):
            live_source(records+[records[-1]],self.policy,'','2026-12')
