"""Rules, migrations and publication use synthetic data and temporary storage."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile
import json

from pydantic import ValidationError
from fastapi import HTTPException
from commission import AnnualRules,initial_rules,report,workbook,num
import site_server as server


class AnnualTests(TestCase):
    def setUp(self):
        self.policy=dict(names=['Rep','Manager'],agents=['A','M'],targets={'Demo':[100]},
                         group_target=100,rates=[[1.7,2.5]],units=[2],annual=[['Demo',100,5,10,100,20]],
                         nil=[],excluded=['C','D'])
        self.plans=initial_rules(self.policy)
        self.rules=self.plans[2026].model_dump(mode='json')
        self.invoice=dict(invoice='IV',line=1,agent='A',date='2026-12-01',item='Demo',
                          principal='Demo',customer='B',net=100,cost=70,payments=[['2026-12-15',100]])

    def calculate(self,month='2026-12',**changes):
        self.plans[self.rules['year']]=AnnualRules.model_validate(self.rules)
        return report(self.policy,[dict(self.invoice,**changes)],month,plans=self.plans)

    def test_optional_missing_cost_and_sales_only(self):
        self.assertEqual(self.calculate(cost=None)['rows'][0]['total'],0)
        self.rules['salesRules']['allowMissingCost']=True
        self.assertEqual(self.calculate(cost=None)['rows'][0]['total'],3)
        self.assertEqual(self.calculate(cost=99)['rows'][0]['total'],0)
        self.rules['ignored'].append('A')
        row=self.calculate()['rows'][0]
        self.assertEqual((row['sales'],row['total']),(100,0))

    def test_optional_replacement_sales(self):
        self.rules['specials']=[dict(name='Demo bonus',products=['Demo'],rep=dict(kind='percent',value=1))]
        self.assertEqual(self.calculate()['rows'][0]['sales'],0)
        self.rules['salesRules']['countReplacementSales']=True
        row=self.calculate()['rows'][0]
        self.assertEqual((row['sales'],row['total']),(100,1))

    def test_manual_sales_migration_and_later_edits(self):
        legacy=self.rules['salesRules']
        legacy.pop('repRulesVersion')
        for r in legacy['repRules']:
            r['include']=False
            r['enabled']=True
        legacy['repRules'][2]['name']='Outside sales ledger · 502-1000'
        updated=server.active_annual_rules(self.rules)
        self.assertEqual([r.include for r in updated.salesRules.repRules],[False,False,False,True,True])
        self.assertEqual([r.enabled for r in updated.salesRules.repRules],[True,False,False,True,True])
        updated.salesRules.repRules[1].enabled=True
        self.assertFalse(legacy['repRules'][-1]['include'])
        updated.salesRules.repRules[-1].include=False
        saved=updated.model_dump(mode='json')
        self.assertTrue(server.active_annual_rules(saved).salesRules.repRules[1].enabled)
        self.assertFalse(server.active_annual_rules(saved).salesRules.repRules[-1].include)
        legacy['repRules'][-1]['agents']=['A']
        self.assertFalse(server.active_annual_rules(self.rules).salesRules.repRules[-1].include)

    def test_migration_and_explicit_clearing(self):
        self.rules.pop('salesRules')
        self.rules['full']=False
        cfg=AnnualRules.model_validate(self.rules)
        self.assertTrue(cfg.full)
        self.assertTrue(cfg.salesRules.excludedCustomers)
        self.rules=cfg.model_dump(mode='json')
        self.rules['salesRules'].update(excludedCustomers=[],inactive=[],splits=[],repRules=[])
        self.assertEqual(self.calculate(customer='B-T001')['rows'][0]['total'],3)
        self.assertEqual(self.plans[2026].salesRules.splits,[])

    def test_invoice_number_exclusion(self):
        doc='XX-nPsI2604-004'
        line=dict(self.invoice,invoice=doc,credits=[['2026-12-21',10,'CN-1']])
        extra=dict(line,line=2,agent='TENDER 999',item='MS 001',customer='C')
        change=dict(invoice=doc,agent='A',period='2026-12',amount=11)
        result=report(self.policy,[line,extra],'2026-12',[change],plans=self.plans)
        for row in result['rows']:
            self.assertEqual((row['sales'],row['total'],row['pending'],row['details']),(0,0,0,[]))
            self.assertTrue(row['salesLines'])
            self.assertTrue(all(x[-2:]==['Excluded invoice · NPSI',0] for x in row['salesLines']))
        self.assertEqual(dict(result['otherSales'])['Sea Snake'],0)
        self.assertEqual(result['pools'][0][2],0)
        self.assertEqual(self.calculate(invoice='NPS-2',item='NPSI')['rows'][0]['total'],3)
        self.assertEqual(self.calculate(invoice='',creditOnly='CN-1',payments=[])['rows'][0]['sales'],-100)
        self.rules['salesRules']['excludedInvoiceText']=[]
        self.assertEqual(self.calculate(invoice=doc)['rows'][0]['total'],3)
        self.rules['salesRules']['excludedInvoiceText']=['custom']
        self.assertEqual(self.calculate(invoice='CUSTOM-1')['rows'][0]['sales'],0)

    def test_configurable_credit_exclusion(self):
        self.rules['salesRules'].pop('excludedCreditText')
        data=dict(invoice='',creditOnly='X-nPsCn-01',payments=[],live=True)
        result=self.calculate(**data)
        for row in result['rows']:
            self.assertEqual((row['sales'],row['total'],row['details']),(0,0,[]))
            self.assertEqual(row['salesLines'][0][-2:],['Excluded credit note · NPSCN',0])
        self.assertFalse(result['notes'])
        self.assertEqual(dict(self.calculate(agent='UI 888',**data)['otherSales'])['UI 888'],0)
        self.rules['salesRules']['excludedCreditText']=[]
        self.assertEqual(self.calculate(**data)['rows'][0]['sales'],-100)
        self.rules['salesRules']['excludedCreditText']=['new','CN-01']
        self.assertEqual(self.calculate(**data)['rows'][0]['sales'],0)
        self.assertEqual(self.calculate(invoice='NEW',creditOnly='CN-02',payments=[])['rows'][0]['sales'],-100)

    def test_live_credit_reference_and_preview(self):
        from datetime import date
        from commission import live_source
        record=('',date(2026,12,1),'B','A',None,'Demo','Demo',None,None,None,None,
                None,123,40,None,0,'NPSCN-1','CN')
        source=live_source([record],self.policy,'2026-12','2026-12',self.plans)
        def simulate():
            return report(self.policy,source['lines'],'2026-12',plans=self.plans)
        self.assertFalse(source['notes'] or simulate()['notes'])
        self.assertEqual(simulate()['rows'][0]['sales'],0)
        self.plans[2026].salesRules.excludedCreditText=[]
        self.assertEqual(simulate()['rows'][0]['sales'],-40)
        self.assertTrue(simulate()['notes'])

    def test_excluded_linked_credit_does_not_pay_or_reverse(self):
        credits=[['2026-12-20',10,'NPSCN-1'],['2026-12-21',5,'CN-2']]
        result=self.calculate(credits=credits)
        self.assertEqual(result['rows'][0]['rate'],2)  # RM95 on a RM100 target
        self.assertEqual(result['rows'][0]['total'],num('1.90'))
        self.assertEqual(result['pools'][0][2],95)
        for row in result['rows']:
            self.assertEqual(row['sales'],95)
            self.assertEqual(sum(x[-1] for x in row['salesLines']),95)
        partial=dict(credits=credits,payments=[['2026-12-15',85]])
        self.assertEqual(self.calculate(**partial)['rows'][0]['total'],0)
        self.rules['salesRules']['excludedCreditText']=[]
        self.assertEqual(self.calculate(**partial)['rows'][0]['total'],num('1.70'))

    def test_sales_split_does_not_change_commission(self):
        tender=dict(agent='TENDER 999',customer='C',item='MS 001')
        first=self.calculate(**tender)
        self.assertEqual(dict(first['otherSales']),{'Sea Snake':100})
        self.rules['salesRules']['splits']=[]
        second=self.calculate(**tender)
        self.assertEqual(dict(second['otherSales']),{'TENDER 999':100})
        self.assertEqual(first['rows'],second['rows'])
        self.rules['salesRules']['excludedProducts']=['ms 001']
        self.assertEqual(self.calculate(**tender)['rows'][-1]['total'],0)

    def test_workbook_categories_keep_the_source_agent(self):
        for code,customer,brand,item,name in [
            ('TENDER 999','S-R025','DIAGAST','X','Chee San Diagast (Pharmaniaga Tender)'),
            ('TENDER 999','KL-D003','','X','Chee San Diagast (PDN PK Range Tender)'),
            ('TENDER 999','S-R025','DIAGAST','MS 001','Sea Snake'),
            ('TENDER 999','Other','DIAGAST','X','Other tender'),
            ('UI 888','KL-M011','BARD','X','MAKNA'),
            ('UI 888','Other','Other','X','UI'),
            ('NOT USED 000','Other','DIAGAST','90870','Qwalys equipment'),
            ('SA 001','Other','','X','Sales Admin')]:
            result=self.calculate(agent=code,customer=customer,principal=brand,item=item)
            row,=[r for r in result['otherRows'] if r['sales']]
            self.assertEqual((row['name'],row['agent'],row['sales']),(name,code,100))
        self.rules['salesRules']['agentLabels']['SA 001']='Office'
        self.assertIn('Office',[r['name'] for r in self.calculate(agent='SA 001')['otherRows']])

    def test_rebilled_bard_products(self):
        data=dict(agent='UI 888',customer='B-C006',principal='Bard',item='8808060')
        self.assertEqual(dict(self.calculate(**data)['otherSales']),{'MAKNA':100})
        for field in ('agent','principal','item'):
            self.assertNotIn('MAKNA',dict(self.calculate(**dict(data,**{field:'OTHER'}))['otherSales']))
        self.rules['salesRules']['splits'][0]['matchPairedAcrossCustomers']=False
        self.assertEqual(dict(self.calculate(**data)['otherSales']),{'UI 888':100})

    def test_excluded_product_still_required_for_settlement(self):
        self.rules['salesRules']['excludedProducts']=['Other']
        self.calculate()
        extra=dict(self.invoice,item='Other',line=2,payments=[])
        result=report(self.policy,[self.invoice,extra],'2026-12',plans=self.plans)
        self.assertEqual([(r['sales'],r['total']) for r in result['rows']],[(100,0),(100,0)])

    def test_target_filters_and_credit_exception(self):
        sr=self.rules['salesRules']
        sr.update(groupByPrincipal=True,groupPrincipals=[],groupRules=[
            dict(name='Selected',agents=['A'],ledgers=['GL'],projects=['SUR'],include=True)])
        sr['repRules']=[dict(name='Delivery',products=['Demo'],countCredits=True)]
        result=self.calculate(ledger='GL',project='SUR',credits=[['2026-12-22',10,'CN']])
        self.assertEqual([r['sales'] for r in result['rows']],[-10,90])
        self.assertEqual(self.calculate(project='SUR')['rows'][-1]['sales'],0)
        sr['repRules'][0]['enabled']=False
        self.assertEqual(self.calculate()['rows'][0]['sales'],100)
        sr['splits']=[dict(name='Unscoped')]
        with self.assertRaises(ValidationError):self.calculate()

    def test_receipt_timing_and_advance_review(self):
        sr=self.rules['salesRules']
        sr['reviewAdvances']=True
        self.assertTrue(self.calculate(payments=[['2026-11-30',100]])['rows'][0]['issues'])
        sr.update(reviewAdvances=False,settlement='receipts')
        changes=dict(payments=[['2026-11-30',40],['2027-01-10',60]],credits=[['2027-02-10',10,'CN']])
        rows=[self.calculate(m,**changes)['rows'][0] for m in ('2026-12','2027-01','2027-02')]
        self.assertEqual([float(r['total']) for r in rows],[1.2,1.8,-0.3])
        self.assertEqual(float(rows[0]['pending']),1.8)

    def test_personal_steps_and_later_collection(self):
        self.rules['people'][0]['bands']=[[0,0],[60,5],[120,8]]
        self.rules['people'][0]['targets'][11]=150
        r=self.calculate('2027-01',payments=[['2027-01-02',100]])['rows'][0]
        self.assertEqual((r['rate'],r['target'],r['total']),(0,100,5))
        self.rules['people'][0]['targets'][11]=200
        self.assertEqual(self.calculate()['rows'][0]['total'],0)
        self.rules['people'][0]['bands'][0][1]=None
        self.assertTrue(self.calculate()['rows'][0]['issues'])

    def test_next_year_and_pools(self):
        self.rules.update(year=2031,repBands=[[0,0],[100,9]],managerBands=[[0,2]])
        self.rules['pools'][0]['steps']=[[50,100],[95,300],[120,500]]
        res=self.calculate('2031-01',date='2031-01-03',payments=[['2031-01-15',100]])
        self.assertEqual([r['total'] for r in res['rows']],[9,2])
        self.assertEqual(res['pools'][0][-1],300)

    def test_bonus_and_replacement(self):
        self.rules['specials'].insert(0,dict(name='Spring bonus',products=['demo'],agents=['a'],
            principals=['DEMO'],exceptCustomers=['Z'],mode='add',rep=dict(kind='unit',uom='Box',value=.25),
            manager=dict(kind='percent',value=2)))
        res=self.calculate(qty=10,uom='BOX')
        self.assertEqual([r['total'] for r in res['rows']],[5.5,3])
        self.assertEqual(self.calculate(customer='Z')['rows'][0]['total'],3)
        self.assertIn('Spring bonus',res['head'])
        res.update(source='Test',version=1)
        with ZipFile(BytesIO(workbook(res))) as book:
            self.assertIn(b'Spring bonus',book.read('xl/worksheets/sheet1.xml'))
        self.rules['specials'][0]['mode']='replace'
        res=self.calculate(qty=10,uom='BOX')
        self.assertEqual([r['total'] for r in res['rows']],[2.5,2])
        self.assertEqual(res['rows'][0]['sales'],0)
        self.assertTrue(self.calculate(qty=10,uom='PCS')['rows'][0]['issues'])
        self.rules['specials'][0]['enabled']=False
        self.assertNotIn('Spring bonus',self.calculate()['head'])

    def test_stacked_bonus_counts_excluded_receipt_only_once(self):
        self.rules['specials'].append(dict(name='Bonus',products=['Demo'],mode='add',
            rep=dict(kind='percent',value=1),manager=dict(kind='percent',value=2)))
        result=self.calculate(cost=95,payments=[['2026-12-15',40],['2026-12-16',60]])
        self.assertEqual([r['excluded'] for r in result['rows']],[100,100])
        self.assertEqual(result['standardCollections'],0)
        result=self.calculate()
        self.assertEqual(result['standardCollections'],100)
        self.assertEqual([r['total'] for r in result['rows']],[4,3])

    def test_product_tiers_use_only_matched_sales(self):
        self.rules['specials'].append(dict(name='Product',products=['Demo'],mode='add',
            rep=dict(kind='tier',target=200,bands=[[0,0],[50,2],[100,5]])))
        cfg=AnnualRules.model_validate(self.rules)
        for item,bonus in [('Other',2),('Demo',10)]:
            lines=[self.invoice,dict(self.invoice,line=2,item=item)]
            result=report(self.policy,lines,'2026-12',plans={2026:cfg})
            self.assertEqual(result['rows'][0]['parts']['Product'],bonus)

    def test_full_payment_and_margin(self):
        self.rules.update(gp=31,window=1)
        self.assertEqual(self.calculate()['rows'][0]['excluded'],100)
        self.rules.update(gp=30,full=True)
        r=self.calculate(payments=[['2026-12-03',50]])['rows'][0]
        self.assertEqual(r['total'],0)
        self.assertEqual(r['pending'],3)
        self.assertEqual(self.calculate('2027-01',payments=[['2027-01-02',100]])['rows'][0]['excluded'],100)

    def test_roster_change_does_not_reassign_prior_payments(self):
        self.rules['year']=2027
        self.rules['people'][0]['code']='NEW'
        r=self.calculate('2027-01',payments=[['2027-01-01',100]])['rows']
        self.assertEqual([(x['agent'],x['total']) for x in r],[('NEW',0),('A',3),('M',1)])

    def test_validation(self):
        for key,value in [('repBands',[[0,0],[75,1],[75,2]]),('window',-1),
                          ('people',self.rules['people']*2),('gp',101),
                          ('specials',[dict(name='Everything')]),
                          ('specials',[dict(name='Override',products=['Q'])])]:
            with self.subTest(key=key),self.assertRaises(ValidationError):
                AnnualRules.model_validate(dict(self.rules,**{key:value}))

    def test_preserve_original_schedule_across_reloads(self):
        with TemporaryDirectory() as d,patch.object(server,'commission_dir',Path(d)),patch.object(server.api,'preview',False,create=True):
            path=Path(d)/'commission-policy.json'
            path.write_text(json.dumps(self.policy))
            (Path(d)/'commission-ledger.json').write_text(json.dumps(dict(months=['2026-12'],lines=[self.invoice])))
            catalog=server.rule_catalog()
            updated=catalog['plans'][2027].model_dump(mode='json')
            updated['people'][0]['targets'][0]=300
            params=dict(year=2027,revision=catalog['revision'],rules=updated,period='2026-12')
            with patch.object(server,'commission_month',return_value='2026-12'):
                proof=json.loads(server.edit_rules(server.RulesAction(action='preview',**params),'test').body)['confirmation']
                server.edit_rules(server.RulesAction(action='publish',confirmation=proof,**params),'test')
            path.write_text(json.dumps(dict(self.policy,targets={'Demo':[400]})))
            self.assertEqual(server.rule_catalog(2027,0)['targets']['Demo'],[100])
            self.assertEqual(server.rule_catalog()['plans'][2027].people[0].targets[0],300)

    def test_publication(self):
        with TemporaryDirectory() as d,patch.object(server,'commission_dir',Path(d)),patch.object(server.api,'preview',False,create=True):
            (Path(d)/'commission-policy.json').write_text(json.dumps(self.policy))
            (Path(d)/'commission-ledger.json').write_text(json.dumps(dict(months=['2026-12'],lines=[self.invoice])))
            catalog=server.rule_catalog()
            rules=deepcopy(self.rules)
            rules.update(year=2028,repBands=[[0,10]])
            def change(action,token='one',**kw):
                return server.edit_rules(server.RulesAction(action=action,year=2028,revision=catalog['revision'],
                            rules=rules,period='2026-12',**kw),token)
            def reject(action,**kw):
                with self.assertRaises(HTTPException) as err:
                    change(action,**kw)
                self.assertEqual(err.exception.status_code,409)
            with patch.object(server,'commission_month',return_value='2026-12'):
                change('draft')
                reject('draft')
                catalog=server.rule_catalog()
                self.assertIn(2028,catalog['drafts'])
                self.assertNotIn(2028,catalog['plans'])
                reject('publish')
                result=json.loads(change('preview').body)
                self.assertEqual(result['after']['rows'][0]['total'],10)
                proof=result['confirmation']
                reject('publish',token='two',confirmation=proof)
                rules['gp']=50
                reject('publish',confirmation=proof)
                rules['gp']=15
                change('publish',confirmation=proof)
                reject('publish',confirmation=proof)
                catalog=server.rule_catalog()
                self.assertNotIn(2028,catalog['drafts'])
                self.assertEqual(server.rule_catalog(2028,1)['repBands'][0][1],10)
                result=json.loads(server.commission_report('2028-02').body)
                self.assertEqual((result['version'],result['rows'][0]['sales']),(1,0))
                self.assertEqual(result['rows'][0]['rate'],10)
                rules['gp']=30
                proof=json.loads(change('preview').body)['confirmation']
                change('publish',confirmation=proof)
                self.assertEqual(server.rule_catalog(2028,1)['gp'],15)
                self.assertEqual(server.rule_catalog(2028,2)['gp'],30)

    def test_delete_added_year_requires_confirmation_and_current_revision(self):
        with TemporaryDirectory() as d,patch.object(server,'commission_dir',Path(d)),patch.object(server.api,'preview',False,create=True):
            (Path(d)/'commission-policy.json').write_text(json.dumps(self.policy))
            original=server.rule_catalog()
            def delete(y,revision,confirmation=''):
                action=server.RulesAction(action='delete',year=y,revision=revision,confirmation=confirmation)
                return server.edit_rules(action,'test')
            def blocked(*args):
                with self.assertRaises(HTTPException) as caught:
                    delete(*args)
                self.assertEqual(caught.exception.status_code,409)
            added=dict(self.rules,year=2028)
            server.persist_rules(2028,[],added)
            draft=server.rule_catalog()
            blocked(2028,original['revision'],'delete 2028')
            blocked(2028,draft['revision'])
            blocked(2028,draft['revision'],'delete 2029')
            self.assertEqual(delete(2028,draft['revision'],'delete 2028'),{'deleted':2028})
            self.assertEqual(server.rule_catalog()['drafts'],{})
            server.persist_rules(2027,[],dict(self.rules,year=2027))
            blocked(2027,server.rule_catalog()['revision'],'delete 2027')
            server.persist_rules(2028,[dict(at='now',rules=added)],added)
            published=server.rule_catalog()
            with patch.object(server,'commission_month',return_value='2028-01'):
                blocked(2028,published['revision'],'delete 2028')
            with patch.object(server,'commission_month',return_value='2027-12'):
                delete(2028,published['revision'],'delete 2028')
                final=server.rule_catalog()
                self.assertEqual(final['plans'],original['plans'])
                self.assertNotIn(2028,final['drafts'])
                self.assertNotIn(2028,final['history'])
                self.assertIn(2027,final['drafts'])
                with self.assertRaises(HTTPException) as err:
                    server.commission_report('2028-06')
                self.assertEqual(err.exception.status_code,422)
            backups=list((server.rules_directory()/'deleted').glob('2028-*.json'))
            self.assertEqual(len(backups),2)
            self.assertTrue(any(json.loads(f.read_text())['versions'] for f in backups))
