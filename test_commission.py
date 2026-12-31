from datetime import date
from unittest import TestCase
from commission import report, num, cutoff, rate


class CommissionTests(TestCase):
    def setUp(self):
        self.p=dict(names=['Rep','Manager'],agents=['A','M'],targets={'Demo':[100]},
                    rates=[[1.5,2.5]],units=[3],group_target=100,excluded=['X','Y'],
                    nil=['TENDER 999'],annual=[['Demo',100,10,20,100,25]])
        self.line=dict(invoice='IV',line=1,date='2026-12-01',item='item',agent='A',
                       principal='Demo',customer='B',net=100,cost=85,payments=[['2026-12-11',100]])

    def rows(self,month='2026-12',**kw):
        return report(self.p,[dict(self.line,**kw)],month)['rows']

    def test_invoice_year_drives_earned_rate(self):
        self.p['targets_by_year']={'2026':dict(targets={'Demo':[100]},group_target=100),
                                    '2027':dict(targets={'Demo':[500]},group_target=500)}
        rep,mgr=self.rows('2027-01',payments=[['2027-01-10',100]])
        self.assertEqual((rep['target'],rep['sales'],rep['total'],mgr['total']),(500,0,3,1))
        del self.p['targets_by_year']['2026']
        rep=self.rows()[0]
        self.assertIsNone(rep['target'])
        self.assertIsNone(rep['rate'])
        self.assertEqual(rep['total'],0)
        self.assertTrue(rep['issues'])

    def test_latest_target_applies_to_all_months(self):
        self.p['monthly_targets']={'2026-08':{'M':400,'A':100},'2026-09':{'A':200,'M':400}}
        rep,mgr=self.rows('2026-09',date='2026-08-31',payments=[['2026-09-10',100]])
        self.assertEqual((rep['target'],rep['total']),(200,0))
        self.assertEqual(mgr['total'],num('0.20'))
        self.assertEqual(mgr['target'],400)
        self.assertEqual(self.rows('2027-01')[0]['target'],100)

    def test_thresholds(self):
        self.assertEqual([rate(2026,n,100) for n in [64,65,84,85,100]],[0,1,1,2,3])
        self.assertEqual([rate(2027,n,100,[1.5,2.5]) for n in [84,85,100]],[0,num('1.5'),num('2.5')])
        self.assertEqual([rate(2027,n,100,manager=True) for n in [79,80,84,85,100]],
                         [0,None,None,num('.42'),num('.84')])
        self.assertEqual(self.rows()[0]['total'],3)
        self.assertEqual(self.rows(cost=85.01)[0]['total'],0)
        self.assertTrue(self.rows(cost=None)[0]['issues'])

    def test_payout_month(self):
        payments=[['2026-12-31',50],['2027-06-01',40],['2027-06-02',10]]
        dec=self.rows(payments=payments)[0]
        self.assertEqual(dec['pending'],3)
        self.assertEqual(dec['total'],0)
        june=self.rows('2027-06',payments=payments)[0]
        self.assertEqual(june['total'],0)
        self.assertEqual(june['excluded'],100)
        self.assertEqual(cutoff(date(2026,8,31)),date(2027,2,28))
        with self.assertRaises(ValueError):
            self.rows(payments=[['2026-12-31',101]])

    def test_special(self):
        rep,mgr=self.rows(item='REAGENT-T',tests=1)
        self.assertEqual((rep['total'],mgr['total']),(num('.15'),num('.08')))
        self.assertEqual(rep['sales'],0)
        self.assertEqual(self.rows(item='LS 001',units=6)[0]['total'],45000)
        self.assertTrue(self.rows(item='LS 001',units=7)[0]['issues'])
        self.assertEqual(self.rows(rental=True)[0]['total'],2)
        partial=self.rows(item='LS 001',units=1,payments=[['2026-12-11',50]])[0]
        self.assertEqual((partial['total'],partial['pending']),(0,5000))
        self.assertEqual(self.rows(agent='TENDER 999',customer='X')[1]['total'],num('.5'))
        self.assertEqual(self.rows(agent='TENDER 999',customer='Y')[1]['total'],0)
        opts=dict(date='2027-01-02',customer='Y',payments=[['2027-01-12',100]])
        self.assertEqual(self.rows('2027-01',**opts)[1]['total'],0)
        self.assertEqual(self.rows('2027-01',agent='TENDER 999',**opts)[1]['total'],num('.5'))

    def test_duplicate_and_adjustment(self):
        with self.assertRaises(ValueError):
            report(self.p,[self.line,self.line],'2026-12')
        result=report(self.p,[self.line],'2026-12',[dict(agent='A',period='2026-12',amount=-1,reason='Return',invoice='IV')])
        self.assertEqual(result['rows'][0]['total'],2)
        self.assertEqual(result['pools'][0][-1],20)

    def test_legacy_roster_reps_earn_and_keep_manager_override(self):
        self.p['inactive']=['Former']
        lines=[dict(self.line,agent='Former'),dict(self.line,agent='Former',line=2,item='REAGENT-T',tests=100)]
        adj=dict(period='2026-12',agent='Former',invoice='IV',reason='Correction',amount=40)
        result=report(self.p,lines,'2026-12',[adj])
        self.assertEqual(result['notes'],[])
        self.assertEqual([r['agent'] for r in result['rows']],['A','Former','M'])
        self.assertEqual([r['total'] for r in result['rows']],[0,55,num('8.50')])
        self.assertNotIn('inactive',result['policy'])
        self.assertIsNone(result['rows'][1]['target'])
        self.p['monthly_targets']={'2026-12':{'Former':100,'M':100}}
        self.assertEqual(report(self.p,lines,'2026-12')['rows'][1]['total'],18)
        self.p['inactive']=['Former','A']
        self.assertEqual(len(report(self.p,lines,'2026-12')['rows']),3)

class LiveCommissionTests(TestCase):
    def test_live_receipts(self):
        from commission import live_source
        policy=CommissionTests()
        policy.setUp()
        p=policy.p
        def tx(key,allocation,day,value,credit=None,cost=70,flag=0):
            return ('INV',date(2026,11,5),'B','A',key,'item','DEMO','UNIT',1,100,cost,
                    day,allocation,value,credit,flag)
        dec=date(2026,12,1)
        records=[tx(1,1,date(2026,11,6),40),tx(1,2,dec,60),
                 tx(2,3,date(2026,10,1),100),tx(3,4,dec,100,credit=dec),
                 tx(4,5,dec,100,cost=0),tx(5,6,dec,100,flag=1)]
        data=live_source(records,p,'','2026-12')
        self.assertEqual(len(data['lines']),5)
        row=report(p,data['lines'],'2026-12')['rows'][0]
        self.assertEqual(row['total'],0)  # Other lines have unresolved allocations.
        self.assertIn('Verify payment or credit on another invoice line',row['issues'])
        self.assertEqual(data['lines'][0]['principal'],'Demo')
        prior=live_source(records,p,'2026-11','2026-12')
        self.assertNotIn('review',prior['lines'][2])
        with self.assertRaises(ValueError):
            live_source(records+records,p,'','2026-12')

    def test_view(self):
        import sqlite3
        from pathlib import Path
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.create_function('GETDATE',0,lambda:'20261230')
        db.executescript("""
        CREATE TABLE IV(DocKey,DocNo,DocDate,DebtorCode,SalesAgent,Cancelled,DocStatus);
        CREATE TABLE IVDTL(DocKey,DtlKey,ItemCode,UOM,Qty,LocalSubTotalExTax,LocalTotalCost);
        CREATE TABLE Item(ItemCode,ItemBrand);
        CREATE TABLE ARInvoice(DocKey,SourceKey,SourceType,DocNo,Cancelled);
        CREATE TABLE ARInvoiceDTL(DocKey,DtlKey,SourceDtlKey,LocalNetAmount);
        CREATE TABLE ARPayment(DocKey,DocDate,DebtorCode,Cancelled,DocStatus);
        CREATE TABLE ARPaymentKnockOff(DocKey,KnockOffDocType,KnockOffDocKey,KnockOffKey,DiscountAmt);
        CREATE TABLE ARPaymentKnockOffDetail(KnockOffKey,KnockOffDtlKey,AutoKey,LocalInvoiceAmt);
        CREATE TABLE ARCN(DocKey,DocDate,Cancelled);
        CREATE TABLE ARCNKnockOff(DocKey,KnockOffDocType,KnockOffDocKey);
        INSERT INTO IV VALUES(1,'I','20260102','A','B','F','A');
        INSERT INTO IVDTL VALUES(1,2,'S','UNIT',1,120,40),(1,3,'T','UNIT',1,100,50);
        INSERT INTO ARInvoice VALUES(8,1,'IV','I','F');
        INSERT INTO ARInvoiceDTL VALUES(8,9,2,120);
        INSERT INTO ARPayment VALUES(11,'20260202','A','F','A'),(12,'20260302','A','T','A');
        INSERT INTO ARPaymentKnockOff VALUES(11,'RI',8,13,0),(12,'RI',8,14,0);
        INSERT INTO ARPaymentKnockOffDetail VALUES(13,9,15,80),(14,9,16,40);
        INSERT INTO ARCN VALUES(16,'20260402','F'),(17,'20260502','F');
        INSERT INTO ARCNKnockOff VALUES(16,'RI',8),(17,'RI',8);
        """)
        db.execute(Path(__file__).with_name('commission-view.sql').read_text().replace('dbo.',''))
        self.assertEqual(db.execute('SELECT DtlKey,Applied,CreditDate,CheckLink FROM UITMCommission1 ORDER BY DtlKey').fetchall(),
                         [(2,80,'20260402',0),(3,None,'20260402',0)])


class InvoiceSettlementTests(TestCase):
    def setUp(self):
        CommissionTests.setUp(self)
        self.p['targets']={'Demo':[11000]}
        self.p['group_target']=11000
        self.sale=dict(self.line,net=10000,cost=7000,date='2026-06-01',
                       payments=[['2026-06-15',3000,'OR1'],['2026-07-10',5000,'OR2'],['2026-08-20',2000,'OR3']])

    def test_split_months(self):
        for month in ('2026-06','2026-07'):
            r=report(self.p,[self.sale],month)['rows'][0]
            self.assertEqual((r['total'],r['pending'],r['base']),(0,200,0))
            self.assertTrue(all(d[11]==0 for d in r['details']))
        r=report(self.p,[self.sale],'2026-08')['rows'][0]
        self.assertEqual((r['total'],r['pending'],r['base']),(200,0,10000))
        self.assertEqual(r['details'][0][1],'OR3')
        self.assertEqual(report(self.p,[self.sale],'2026-09')['rows'][0]['total'],0)

    def test_9000_paid_1000_credit(self):
        for credit_day,pay_day in [('2026-07-12','2026-08-20'),('2026-08-20','2026-07-12')]:
            line=dict(self.sale,credits=[[credit_day,1000,'CN']],payments=[[pay_day,9000,'OR']])
            self.assertEqual(report(self.p,[line],'2026-07')['rows'][0]['total'],0)
            result=report(self.p,[line],'2026-08')
            self.assertEqual(result['standardCollections'],9000)
            r=result['rows'][0]
            self.assertEqual((r['total'],r['base'],r['pending']),(180,9000,0))
            self.assertEqual(r['details'][0][7],'2026-08-20')

    def test_whole_invoice_including_low_margin(self):
        a=dict(self.sale,net=6000,cost=3000,payments=[['2026-06-05',6000,'OR1']])
        b=dict(self.sale,line=2,net=4000,cost=3800,payments=[['2026-08-01',4000,'OR2']])
        for month in ('2026-06','2026-07'):
            self.assertEqual(report(self.p,[a,b],month)['rows'][0]['total'],0)
        result=report(self.p,[b,a],'2026-08')
        self.assertEqual([r['total'] for r in result['rows']],[120,30])
        self.assertEqual(result['rows'][0]['details'][0][1],'OR2')
        self.assertEqual(result['rows'][0]['excluded'],4000)
        self.assertEqual(report(self.p,[a,dict(b,cost=2000)],'2026-08')['rows'][0]['total'],200)

    def test_deadline_and_credit_only(self):
        for day,expected in [('2026-12-01',200),('2026-12-02',0)]:
            sale=dict(self.sale,payments=[['2026-07-01',9999,'OR1'],[day,1,'OR2']])
            self.assertEqual(report(self.p,[sale],'2026-12')['rows'][0]['total'],expected)
        credited=dict(self.sale,payments=[],credits=[['2026-07-01',10000,'CN']])
        self.assertEqual(report(self.p,[credited],'2026-07')['rows'][0]['total'],0)

class ReconciliationTests(TestCase):
    def setUp(self):
        self.p=dict(names=['Rep','Manager'],agents=['A','CHEE SAN 181'],targets={'Demo':[120]},
                    group_target=100,rates=[[1,2]],units=[1],excluded=['S-R025'],nil=['UI'],annual=[])
        self.line=dict(invoice='SALE',line=1,date='2026-10-07',item='item',agent='A',
                       principal='BARD',customer='B',net=90,cost=40,payments=[['2026-10-06',90,'OR']])

    def test_customer_exclusion_before_all_commission_rules(self):
        self.p['annual']=[['BARD',100,10,20,100,25]]
        lines=[dict(self.line,customer=' b-t001 '),
               dict(self.line,customer='B-T001',invoice='UNPAID',payments=[]),
               dict(self.line,customer='B-T001',invoice='TENDER',agent='TENDER 999'),
               dict(self.line,customer='B-T001',invoice='RETURN',payments=[],creditOnly='CN')]
        adj=dict(period='2026-10',invoice='SALE',agent='A',amount=12,reason='Test')
        result=report(self.p,lines,'2026-10',[adj])
        for row in result['rows']:
            self.assertEqual((row['sales'],row['total'],row['pending'],row['details']),(0,0,0,[]))
            self.assertTrue(row['salesLines'])
            for entry in row['salesLines']:
                self.assertEqual(entry[-2:],['Excluded customer · B-T001',0])
        self.assertEqual(result['standardCollections'],0)
        self.assertEqual(result['pools'][0][2],0)
        other=dict(self.line,customer='B-T001A',invoice='OTHER')
        self.assertEqual(report(self.p,lines+[other],'2026-10')['rows'][0]['sales'],90)

    def test_customer_exclusion_changes_rate(self):
        self.p['targets']={'Demo':[1000]}
        lines=[dict(self.line,net=600,payments=[]),
               dict(self.line,invoice='EXCLUDED',customer='B-T001',net=100,payments=[])]
        rep=report(self.p,lines,'2026-10')['rows'][0]
        self.assertEqual((rep['sales'],rep['rate']),(600,0))

    def test_advance_courier_once(self):
        from commission import live_source
        rows=[('SALE',date(2026,10,7),'B','A',key,item,'BARD','U',1,n,cost,
               date(2026,10,6),key,n,None,0,'OR','IV')
              for key,item,n,cost in [(1,'item',90,40),(2,'COURIER',10,0)]]
        lines=live_source(rows,self.p,'','2026-11')['lines']
        rep=report(self.p,lines,'2026-10')['rows'][0]
        self.assertEqual((rep['sales'],rep['total'],rep['details'][1][6]),(90,1,100))
        self.assertEqual(report(self.p,lines,'2026-11')['rows'][0]['total'],0)

    def test_mixed_advance(self):
        self.p['targets']={'Demo':[25000]}
        lines=[dict(self.line,net=8500,payments=[['2026-10-06',3900,'A'],['2026-10-27',4600,'B']]),
               dict(self.line,line=2,net=10400,payments=[['2026-10-27',3900,'B'],['2026-11-04',6500,'C']])]
        trail=report(self.p,lines,'2026-11')['rows'][0]['settlements']['SALE · B']
        self.assertEqual([entry[-1] for entry in trail],[15000,6500,0])
        self.assertEqual([report(self.p,lines,'2026-'+m)['rows'][0]['total'] for m in ['10','11','12']],[0,189,0])

    def test_ui_makna_reporting_and_credits(self):
        self.p['nil'].append('UI 888')
        port=dict(self.line,agent='UI 888',customer='KL-M011',item='8808060',
                  payments=[],credits=[['2026-11-01',20,'CN']])
        note=dict(port,line=2,item='',principal='',ledger='501-2000',project='SUR',credits=[])
        other=dict(note,invoice='OTHER',customer='OTHER')
        for lines in ([port,note,other],[other,note,port]):
            result=report(self.p,lines,'2026-10')
            self.assertEqual(dict(result['otherSales']),{'UI 888':90,'MAKNA':90})
            self.assertEqual(result['rows'][-1]['sales'],90)
            self.assertEqual(result['standardCollections'],0)
            self.assertEqual(dict(report(self.p,lines,'2026-11')['otherSales']),{'MAKNA':-20})
        for extra in (dict(note,line=3),dict(note,line=3,invoice='DIFFERENT'),
                      dict(note,line=3,ledger='OTHER'),dict(note,line=3,project='OTHER')):
            self.assertEqual(dict(report(self.p,[port,note,extra],'2026-10')['otherSales'])['MAKNA'],180)
        self.assertEqual(dict(report(self.p,[note],'2026-10')['otherSales'])['MAKNA'],90)

    def test_sales_only_reconciliation_dates_and_subtotal(self):
        line=dict(self.line,agent='UI',credits=[['2026-10-20',15,'CN']],payments=[])
        result=report(self.p,[line],'2026-10')
        extra={r['agent']:r for r in result['otherRows']}
        self.assertEqual(extra['TENDER 999']['sales'],0)
        lines=extra['UI']['salesLines']
        self.assertEqual([row[0] for row in lines],['2026-10-07','2026-10-20'])
        self.assertEqual(sum(row[-1] for row in lines),75)
        self.assertEqual(extra['UI']['sales'],75)
        self.assertEqual(result['standardCollections'],0)

    def test_group_target_is_separate_from_payment(self):
        lines=[dict(self.line,invoice=customer,customer=customer,agent='UI',principal='DIAGAST')
               for customer in ['S-R025','KL-D003']]
        result=report(self.p,lines,'2026-10')
        manager=result['rows'][-1]
        self.assertEqual((manager['sales'],manager['total']),(90,0))
        self.assertEqual(sum(r[-1] for r in manager['salesLines']),90)
        self.assertEqual(result['otherSales'],[('UI',180)])

    def test_resigned_reps_keep_sales_without_pending_or_payments(self):
        self.p['inactive']=['LELIA 379','MAISARA']
        lines=[dict(self.line,agent=code,invoice=code) for code in self.p['inactive']]
        result=report(self.p,lines,'2026-10',[dict(agent='MAISARA',period='2026-10',invoice='IV',amount=50)])
        for row in result['rows'][1:-1]:
            self.assertTrue(row['inactive'])
            self.assertEqual((row['sales'],row['total'],row['pending'],row['issues']),(90,0,0,[]))
        self.assertEqual(result['rows'][-1]['sales'],180)
        self.assertTrue(result['notes'])

    def test_classified_target_credit_is_independent_of_receipts(self):
        from commission import live_source
        rows=[('IV',date(2026,10,7),'B','A',1,None,None,'U',1,90,40,
               date(2026,10,7),1,90,None,0,'OR','IV','501-2000','ASD','Coloplast')]
        lines=live_source(rows,self.p,'','2026-10')['lines']
        rep,boss=report(self.p,lines,'2026-10')['rows']
        self.assertEqual((rep['sales'],boss['sales']),(90,90))
        self.assertEqual(rep['salesLines'][0][-2:],['Included',90])
        self.assertEqual(rep['details'][0][10],'Payable')

    def test_classification_boundaries(self):
        from commission import group_reason,individual_reason
        for category in ['PT self-payment','Coloplast']:
            self.assertFalse(individual_reason(dict(self.line,date=date(2026,10,7),ledger='501-2000',category=category),[]))
        for ledger,category in [('302-1500',''),('502-1000','')]:
            line=dict(self.line,date=date(2026,10,7),ledger=ledger,category=category)
            self.assertFalse(individual_reason(line,[]))
            self.assertEqual(individual_reason(dict(line,item='COURIER'),[]),'Courier')
            self.assertFalse(individual_reason(dict(line,date=date(2027,1,1)),[]))
        self.assertTrue(group_reason(dict(self.line,principal='DIAGAST',item='90870')))
        self.assertFalse(group_reason(dict(self.line,principal='DIAGAST',item='OTHER')))
        self.assertFalse(group_reason(dict(self.line,principal='',project='HEM',ledger='501-2000')))
        self.assertTrue(group_reason(dict(self.line,principal='',project='OFF',ledger='673-1000')))
