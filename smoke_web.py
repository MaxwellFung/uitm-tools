import time, threading
from zipfile import ZipFile
import re
from playwright.sync_api import sync_playwright, expect
from preview import build_preview, sample_commission
from commission import INACTIVE_REPS

# Use the same synthetic roster in CI and on machines with private policy files.
def synthetic_commission():
 policy,ledger=sample_commission(synthetic=True)
 policy['inactive']=sorted(INACTIVE_REPS)
 return policy,ledger

s = build_preview('fake')
s.commission_preview=synthetic_commission
s.demo_commission_record=s.verifier('test-commission')
s.commission_month=lambda: '2026-12'
server=s.api.uvicorn.Server(s.api.uvicorn.Config(s.app,host='127.0.0.1',port=18769,log_level='error'))
threading.Thread(target=server.run,daemon=True).start()
for i in range(100):
 if server.started:break
 time.sleep(.05)
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome')
 page=b.new_page()
 page.set_default_timeout(3500)
 page.on('pageerror',lambda e:print(e))
 page.goto('http://127.0.0.1:18769/')
 assert page.request.get('http://127.0.0.1:18769/api/forecast').status==401
 commission_url='http://127.0.0.1:18769/api/commission'
 assert page.request.post(commission_url).status==401
 auth=page.request.post('http://127.0.0.1:18769/api/login',headers={'X-Website-Password':'fake'})
 headers={'Authorization':'Bearer '+auth.json()['token']}
 assert page.request.get('http://127.0.0.1:18769/api/forecast',headers=headers).status==200
 from tempfile import TemporaryDirectory
 from pathlib import Path
 from unittest.mock import patch
 import json
 with TemporaryDirectory() as tmp, patch.object(s.api,'preview',False), patch.object(s,'commission_dir',Path(tmp)):
  assert page.request.post(commission_url,headers=headers).status==403
  assert page.request.post(commission_url+'?export=true',headers=headers).status==403
  assert page.request.get(commission_url+'/rules',headers=headers).status==403
  assert page.request.post(commission_url+'/rules',headers=headers,data={'action':'publish','year':2028,'revision':'x'}).status==403
  unlock=commission_url+'/unlock'
  authfile=Path(tmp)/'commission-access.auth'
  assert page.request.post(unlock,headers=headers).status==503
  authfile.write_text(s.demo_commission_record)
  assert page.request.post(unlock,headers={**headers,'X-Commission-Password':'fake'}).status==403
  def unlock_headers():
   response=page.request.post(unlock,headers={**headers,'X-Commission-Password':'test-commission'})
   assert response.status==200
   return {**headers,'X-Commission-Ticket':response.json()['ticket']}
  first=unlock_headers()
  assert page.request.post(commission_url+'/lock',headers=first).status==204
  assert page.request.post(commission_url,headers=first).status==403
  headers=unlock_headers()
  assert page.request.post(commission_url,headers=headers).status==503
  policy,ledger=s.commission_preview()
  for name,payload in [('policy',policy),('ledger',ledger)]:
   (Path(tmp)/('commission-'+name+'.json')).write_text(json.dumps(payload))
  loaded=page.request.post(commission_url,headers=headers)
  assert page.request.post(commission_url+'?export=true').status==401
  exported=page.request.post(commission_url+'?export=true',headers=headers)
  assert exported.status==200 and exported.body().startswith(b'PK')
  assert loaded.status==200 and loaded.json()['demo'] is False
  assert loaded.json()['period']=='2026-12'
  assert loaded.json()['months'][-1]=='2027-12'
  legacy=dict(policy)
  del legacy['targets_by_year']
  (Path(tmp)/'commission-policy.json').write_text(json.dumps(legacy))
  old=page.request.post(commission_url,headers=headers).json()
  assert old['rows'][0]['target'] is None and old['rows'][0]['rate'] is None
  assert not old['policy']['targets']
  planned=page.request.post(commission_url+'?period=2027-06',headers=headers).json()
  assert planned['rows'][0]['target']==loaded.json()['rows'][0]['target']
  assert planned['rows'][0]['sales']==0 and planned['policy']['targets']==policy['targets']
  (Path(tmp)/'commission-targets.json').write_text(json.dumps({'2026-12':{policy['agents'][0]:12345}}))
  scheduled=page.request.post(commission_url,headers=headers).json()
  assert scheduled['rows'][0]['target']==12345 and scheduled['rows'][1]['target'] is None
  assert 'monthly_targets' not in scheduled['policy']
  assert page.request.post(commission_url+'?period=2027-01',headers=headers).json()['rows'][0]['target']==planned['rows'][0]['target']
  (Path(tmp)/'commission-ledger.json').unlink()
  from datetime import date
  with patch.object(s.api,'connect',create=True) as connect,patch.object(s.api,'verify',create=True):
   cur=connect.return_value.cursor.return_value
   cur.__iter__.return_value=[('INV',date(2026,12,1),'C',policy['agents'][0],1,'Demo','Demo',
                              'UNIT',1,100,50,date(2026,12,2),2,100,None,0)]
   live=page.request.post(commission_url,headers=headers)
   assert live.status==200 and live.json()['source']=='AutoCount (provisional)'
   assert live.json()['rows'][0]['sales']==100
   assert page.request.post(commission_url+'?export=true',headers=headers).body().startswith(b'PK')
 for month in range(1,13):
  upcoming=page.request.post(commission_url+f'?period=2027-{month:02d}',headers=headers).json()
  assert upcoming['future'] and upcoming['rows'][0]['target']>0
  assert all(not r['sales'] and not r['total'] and not r['pending'] and not r['details'] for r in upcoming['rows'])
 assert page.request.post(commission_url+'?period=2027-13',headers=headers).status==422
 with patch.object(s,'commission_month',return_value='2027-01'):
  assert page.request.post(commission_url,headers=headers).json()['period']=='2027-01'
 assert page.request.post('http://127.0.0.1:18769/api/logout',headers=headers).status==204
 assert page.request.get('http://127.0.0.1:18769/api/forecast',headers=headers).status==401
 assert page.request.post(commission_url,headers=headers).status==401
 page.fill('#key','bad');page.click('#login .primary');page.wait_for_selector('#error:not(:empty)')
 expect(page.locator('#login .primary')).to_have_text('Sign in')
 assert page.locator('#key').is_enabled()
 original = s.snapshot
 release = threading.Event()
 def pending_snapshot(**kwargs):
  release.wait(5)
  return original(**kwargs)
 s.snapshot = pending_snapshot
 try:
  page.fill('#key','fake');page.press('#key','Enter')
  expect(page.locator('#login .primary')).to_have_text('Loading forecast…')
  assert page.locator('#login .primary').is_disabled() and page.locator('#key').is_disabled()
 finally:
  release.set()
  s.snapshot = original
 page.wait_for_selector('#rows tr')
 assert page.locator('#sidebar').is_visible()
 page.click('.source-file summary')
 assert page.inner_text('#source-products')=='4'
 assert page.inner_text('#source-date') in page.inner_text('#period')
 page.click('#navigation-toggle')
 assert not page.locator('#sidebar').is_visible()
 page.click('#navigation-toggle')
 assert page.locator('#sidebar').is_visible()
 labels=page.locator('#head button').all_text_contents()
 assert labels[:3]==['Supplier / Principal','Catalogue','Product']
 assert labels[9:13]==['Dec 2026','Jan 2027','Feb 2027','Mar 2027']
 assert labels[-1]=='4-mo total ↓' and len(labels)==14
 assert page.locator('#rows tr').first.locator('td').all_text_contents()[4:]==['10','0','0','0','0','10','10','10','10','40']
 assert page.locator('#rows tr').count()==4
 page.locator('#head button').first.click()
 expect(page.locator('#rows tr td:first-child')).to_have_text(['Demo Diagnostics','Demo Diagnostics','Example supplier','Unassigned'])
 page.fill('#search','diagnostics')
 expect(page.locator('#rows tr td:nth-child(2)')).to_have_text(['P1','P2'])
 with page.expect_download() as d:page.click('[data-format=csv]')
 import csv
 filtered=list(csv.reader(d.value.path().read_text(encoding='utf-8-sig').splitlines()))
 assert filtered[0][:3]==['Supplier / Principal','Catalogue','Product']
 assert sorted(row[:2] for row in filtered[1:])==[['Demo Diagnostics','P1'],['Demo Diagnostics','P2']]
 page.fill('#search','P1')
 assert page.locator('#rows tr').count()==1
 for ext in ['xlsx','csv']:
  with page.expect_download() as d:page.click('[data-format='+ext+']')
  path=d.value.path()
  output=ZipFile(path).read('xl/worksheets/sheet1.xml').decode() if ext=='xlsx' else path.read_text()
  assert 'Mar 2027' in output and '4-mo total' in output and 'Review' not in output
  assert 'P1' in output and 'P2' not in output
  assert output.index('Supplier / Principal')<output.index('Catalogue')
  assert output.index('Demo Diagnostics')<output.index('P1')
 page.fill('#search','');page.check('#review')
 expect(page.locator('#rows td:nth-child(2)')).to_have_text('P3')
 assert page.locator('#rows tr').count()==1
 assert page.request.post('http://127.0.0.1:18769/api/planning',data={}).status==401
 page.click('[href="#planning"]')
 expect(page.locator('#title')).to_have_text('Chee San Stock Planning')
 expect(page.locator('.product-link')).to_have_count(8)
 assert page.locator('#plan-head th').all_text_contents()[:2]==['Supplier / Principal','Product / code']
 expect(page.locator('#plan-body > tr:not(.breakdown) > td:first-child').first).to_have_text('Demo Diagnostics')
 missing=page.locator('#plan-body tr').filter(has_text='DEMO-02')
 expect(missing.locator('td.receipt')).to_have_text(['15','5','5','5','5','5'])
 expect(missing).to_contain_text('treated as zero')
 assert page.locator('#supplier').count()==0
 assert page.locator('#buffer option').all_text_contents()==['1 month','2 months','3 months']
 assert page.locator('#history option').count()==12
 page.fill('#plan-search','demo diagnostics')
 expect(page.locator('.product-link')).to_have_count(5)
 page.fill('#plan-search','LAB-101')
 expect(page.locator('.product-link')).to_have_count(1)
 page.click('.product-link')
 expect(page.locator('.breakdown article')).to_be_visible()
 receipts=page.locator('#plan-body td.receipt')
 assert not page.locator('#plan-body input, #plan-body [contenteditable]').count()
 expect(receipts).to_have_text(['0','8','12','13','12','12'])
 page.select_option('#buffer','1')
 expect(receipts).to_have_text(['0','0','8','12','13','12'])
 page.select_option('#buffer','3')
 expect(receipts).to_have_text(['8','12','13','12','12','13'])
 page.select_option('#history','3')
 expect(receipts).to_have_text(['30','18','18','18','18','18'])
 expect(page.locator('#plan-count')).to_contain_text('1,500.00')
 with page.expect_download() as d:page.click('#plan-export')
 output=ZipFile(d.value.path()).read('xl/worksheets/sheet1.xml').decode()
 assert output.index('Supplier / Principal')<output.index('Code') and output.index('Demo Diagnostics')<output.index('LAB-101')
 assert '1500' in output and 'Manual months' not in output and 'Jan 2027' in output and 'LAB-102' not in output
 assert page.locator('.mode-button').nth(2).inner_text()=='Commission'
 page.click('[href="#commission"]')
 expect(page.locator('#title')).to_have_text('Commission')
 expect(page.locator('#commission')).to_be_visible()
 expect(page.locator('#pay-lock')).to_be_visible()
 expect(page.locator('#manage-rules')).to_be_hidden()
 page.fill('#pay-secret','test-commission')
 page.press('#pay-secret','Enter')
 expect(page.locator('.pay-main tbody tr')).to_have_count(10)
 def check_agent_width():
  assert page.locator('.pay-main button').last.evaluate('''btn=>{
   const original=[...btn.childNodes], height=btn.offsetHeight;
   btn.textContent='NOT USED 000';
   const fits=btn.offsetHeight<=height && btn.scrollWidth<=btn.clientWidth &&
    btn.getBoundingClientRect().right<=btn.parentElement.getBoundingClientRect().right;
   btn.replaceChildren(...original);
   return fits;
  }''')
 check_agent_width()
 expect(page.locator('.pay-banner')).to_contain_text('Sample transactions')
 assert page.locator('.pay-main th').all_text_contents()[:5]==['Sales rep','Sales / target (RM)','Achieved','Commission rate','Total RM']
 expect(page.locator('.pay-main tbody td:nth-child(4)')).to_have_text(['3%','2%','3%','1%','3%','3%','—','—','1%','—'])
 cells=page.locator('.pay-main tbody tr').first.locator('td')
 actual,target=[float(v.replace(',','')) for v in cells.nth(1).inner_text().split(' / ')]
 assert cells.nth(2).inner_text().strip()==f'{actual/target*100:.2f}'.rstrip('0').rstrip('.')+'%'
 expect(page.locator('.pay-metrics')).to_contain_text('0 of 9')
 expect(page.locator('.pay-main tbody tr').filter(has_text='Inactive')).to_have_count(2)
 page.locator('#commission').evaluate('(el)=>el.scrollTop=75')
 def position():
  return page.evaluate("() => [document.querySelector('#commission').scrollTop,document.querySelector('.pay-main').scrollLeft,document.querySelector('.pay-main button').getBoundingClientRect().top]")
 initial=position()
 for i in (0,1,1,0):
  page.locator('.pay-main button').nth(i).click()
  assert position()==initial
 expect(page.locator('.pay-detail')).to_contain_text('OR no.')
 expect(page.locator('.pay-detail')).to_contain_text('OR-DEMO-')
 page.locator('.pay-detail select[aria-label="Filter invoice details"]').select_option(label='Pending')
 pending_cells=page.locator('.pay-detail table:visible tbody tr').first.locator('td')
 expect(pending_cells.nth(11)).to_have_text('0.00')
 assert float(pending_cells.nth(12).inner_text().replace(',',''))>0
 page.locator('.pay-detail select[aria-label="Filter invoice details"]').select_option(label='Part paid')
 expect(pending_cells.nth(11)).to_have_text('0.00')
 page.locator('.pay-detail select[aria-label="Filter invoice details"]').select_option(label='Payable')
 expect(page.locator('.pay-detail')).to_contain_text('OR-DEMO-')
 expect(page.locator('#pay-month')).to_have_value('2026-12')
 expect(page.locator('#pay-month option')).to_have_count(24)
 page.select_option('#pay-month','2027-12')
 expect(page.locator('.pay-banner')).to_contain_text('Targets only')
 expect(page.locator('.pay-main tbody tr').first.locator('td').nth(1)).to_contain_text('0.00 / ')
 with page.expect_download() as download:page.click('#pay-export')
 sheet=ZipFile(download.value.path()).read('xl/worksheets/sheet1.xml').decode()
 assert '2027-12' in sheet and 'Targets only' in sheet and 'DEMO-' not in sheet
 eligibility=page.locator('.pay-rules details').filter(has_text='Payment eligibility and timing')
 expect(eligibility).to_have_js_property('open',False)
 eligibility.locator('summary').click()
 expect(eligibility).to_have_js_property('open',True)
 page.select_option('#pay-month','2026-11')
 expect(eligibility).to_have_js_property('open',False)
 expect(page.locator('.pay-main tbody tr')).to_have_count(10)
 with page.expect_download() as download:page.click('#pay-export')
 with ZipFile(download.value.path()) as book:
  summary=book.read('xl/worksheets/sheet1.xml').decode()
  assert '2026-11' in summary and 'Sample transactions' in summary and 'Calculated commission' in summary
  assert b'OR-DEMO-' in book.read('xl/worksheets/sheet2.xml')
  assert b'Annual checkpoints' in book.read('xl/worksheets/sheet3.xml')
 # Shared drafts, preview locking and publication exercise only the temporary demo store.
 assert page.request.get(commission_url+'/rules').status==401
 assert page.request.post(commission_url+'/rules',data={'action':'publish','year':2028,'revision':'x'}).status==401
 page.click('#manage-rules')
 editor=page.locator('#rules-editor')
 expect(editor).to_be_visible()
 expect(page.locator('#rules-nav button')).to_have_text(['Targets & rates','Other rules'])
 expect(page.locator('#rules-nav')).to_be_visible()
 def rule_click(name):
  editor.get_by_role('button',name=name,exact=True).click()
 def back_to_rules():
  page.locator('#rules-nav .re-back').click()
 def add_year():
  page.click('#rules-copy')
  editor.get_by_label('New year',exact=True).fill('2028')
  rule_click('Create draft')
  expect(page.locator('#rules-year')).to_have_value('2028')
 def delete_year():
  page.locator('#year-options summary').click()
  rule_click('Delete year')
  rule_click('Delete 2028')
  expect(page.locator('#rules-year option[value="2028"]')).to_have_count(0)
 page.locator('#year-options summary').click()
 expect(editor.get_by_role('button',name='Delete year')).to_have_count(0)
 page.keyboard.press('Escape')
 expect(editor).to_be_visible()
 add_year()
 delete_year()
 add_year()
 rule_click('Save draft')
 expect(page.locator('#rule-state')).to_have_text('Shared draft')
 delete_year()
 add_year()
 name=policy['names'][0]
 target=editor.get_by_label('Monthly target for '+name,exact=True)
 target.fill('150000')
 rule_click('Edit '+name)
 expect(editor.locator('.re-sales-at').last).to_have_text('150,000')
 assert editor.locator('.re-months').count()==0

 rule_click('Done')
 expect(target).to_be_enabled()
 expect(target).to_have_value('150,000')
 target.fill('654321')
 rule_click('Edit '+name)
 assert editor.locator('.re-months').count()==0
 expect(editor.locator('.re-sales-at').last).to_have_text('654,321')
 editor.get_by_label('Sales payout 4',exact=True).fill('4.25')
 expect(editor.get_by_role('button',name='Use shared rates')).to_be_visible()
 rule_click('+ Add checkpoint')
 editor.get_by_label('Sales minimum 5',exact=True).fill('120')
 editor.get_by_label('Sales payout 5',exact=True).fill('5')
 rule_click('Done')
 expect(editor.locator('.re-person').first).to_contain_text('4.25%')
 expect(editor.locator('.re-person').nth(1)).not_to_contain_text('4.25%')
 rule_click('Other rules')
 rule_click('Exclusions & agent status')
 markers=editor.get_by_label('Exclude invoice numbers containing',exact=True)
 expect(markers).to_have_value('NPSI')
 markers.fill('NPSI, TEST-INV')
 credit_markers=editor.get_by_label('Exclude credit note numbers containing',exact=True)
 expect(credit_markers).to_have_value('NPSCN')
 credit_markers.fill('NPSCN, TEST-CN')
 editor.get_by_label('Excluded product codes',exact=True).fill('TEST-EX')
 back_to_rules()
 rule_click('Sales-only categories')
 editor.locator('summary').filter(has_text='Sea Snake').click()
 expect(editor.locator('details[open]').get_by_label('Product codes',exact=True)).to_have_value('MS 001')
 rule_click('+ Add category')
 editor.locator('#rules-pane > details').last.get_by_label(re.compile(r'^Name [0-9]+$')).fill('Sample category')
 editor.locator('#rules-pane > details').last.get_by_label('Product codes',exact=True).fill('TEST-X')
 back_to_rules()
 rule_click('Manager sales rules')
 expect(editor.get_by_label('Included principals')).to_be_visible()
 back_to_rules()
 rule_click('Individual sales rules')
 rule_click('+ Add sales rule')
 editor.locator('#rules-pane > details').last.locator('input').first.fill('Sample target rule')
 editor.locator('#rules-pane > details').last.get_by_label('Product codes',exact=True).fill('TEST-Z')
 back_to_rules()
 rule_click('Payment eligibility')
 editor.get_by_label('Minimum gross margin',exact=True).fill('12')
 back_to_rules()
 rule_click('Customer increases')
 rule_click('+ Add customer')
 editor.get_by_label('Customer name 1',exact=True).fill('Demo Agency')
 editor.get_by_label('Customer code 1',exact=True).fill('Sample 1')
 editor.get_by_label('Increase percentage 1',exact=True).fill('3')
 expect(editor.locator('.re-table')).to_contain_text('1.03×')
 back_to_rules()
 rule_click('+ Add rule')
 editor.get_by_label('Rule name',exact=True).fill('Equipment incentive')
 editor.get_by_label('Product codes',exact=True).fill('EQ-1, EQ-2')
 editor.get_by_label('Sales rep calculation',exact=True).select_option('unit')
 editor.get_by_label('Sales rep amount',exact=True).fill('2.25')
 rule_click('Save draft')
 expect(page.locator('#rule-state')).to_have_text('Shared draft')
 page.click('#rules-close')
 expect(page.locator('#pay-month option')).to_have_count(24)
 page.click('#manage-rules')
 page.select_option('#rules-year','2028')
 rule_click('Other rules')
 rule_click('Exclusions & agent status')
 expect(markers).to_have_value('NPSI, TEST-INV')
 expect(credit_markers).to_have_value('NPSCN, TEST-CN')
 expect(editor.get_by_label('Excluded product codes',exact=True)).to_have_value('TEST-EX')
 back_to_rules()
 rule_click('Equipment incentive')
 expect(editor.get_by_label('Sales rep amount',exact=True)).to_have_value('2.25')
 rule_click('Preview changes')
 pub=editor.get_by_role('button',name='Publish 2028',exact=True)
 expect(pub).to_be_disabled()
 expect(editor.locator('.re-totals')).to_be_visible()
 editor.get_by_role('checkbox').check()
 pub.click()
 expect(editor).to_be_hidden()
 expect(page.locator('#pay-month option')).to_have_count(36)
 expect(page.locator('#pay-month')).to_have_value('2028-01')
 expect(page.locator('.pay-main')).to_contain_text('Equipment incentive')
 expect(page.locator('.pay-rules')).to_contain_text('Demo Agency')
 expect(page.locator('.pay-main')).to_contain_text('654,321.00')
 with page.expect_download() as download:page.click('#pay-export')
 published=ZipFile(download.value.path()).read('xl/worksheets/sheet1.xml').decode()
 assert 'Equipment incentive' in published and '654321' in published
 page.select_option('#pay-month','2028-12')
 expect(page.locator('.pay-main')).to_contain_text('654,321.00')
 page.click('#manage-rules')
 page.locator('#year-options summary').click()
 rule_click('Delete year')
 rule_click('Cancel')
 expect(page.locator('#rules-year')).to_have_value('2028')
 delete_year()
 expect(page.locator('#pay-month option')).to_have_count(24)
 page.click('#rules-close')
 page.select_option('#pay-month','2026-11')
 expect(page.locator('.pay-main tbody tr')).to_have_count(10)
 expect(page.locator('.pay-main')).not_to_contain_text('Equipment incentive')
 page.locator('.pay-rules summary').last.click()
 expect(page.locator('.pay-rules details').last).to_have_attribute('open','')
 assert not page.locator('#planning:visible,#forecast:visible,#refresh:visible,.source-section:visible,#stamp:visible').count()
 page.click('[href="#forecast"]')
 expect(page.locator('#title')).to_have_text('Nina Stock Planning')
 assert not page.locator('#pay-content tr').count()
 assert page.is_checked('#review')
 page.click('[href="#planning"]')
 expect(receipts).to_have_text(['30','18','18','18','18','18'])
 page.set_viewport_size({'width':390,'height':844})
 page.locator('#sidebar').wait_for(state='hidden')
 page.click('#navigation-toggle')
 assert page.locator('#sidebar').is_visible()
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 page.click('[href="#commission"]')
 expect(page.locator('#commission')).to_be_visible()
 expect(page.locator('.pay-main')).to_be_visible()
 expect(page.locator('#pay-lock')).to_be_hidden()
 page.click('#manage-rules')
 expect(page.locator('#rules-nav button')).to_have_count(2)
 assert page.locator('#rules-pane').evaluate('e=>e.scrollWidth<=e.clientWidth')
 rule_click('Edit '+name)
 expect(editor.get_by_label('Sales payout 4',exact=True)).to_have_value('3')
 back_to_rules()
 rule_click('Other rules')
 rule_click('Payment eligibility')
 expect(page.locator('#rules-pane h3')).to_have_text('Payment eligibility')
 assert page.locator('#rules-editor').evaluate('e=>e.scrollWidth<=e.clientWidth')
 page.keyboard.press('Escape')
 expect(editor).to_be_hidden()
 assert not page.locator('#sidebar').is_visible()
 page.click('#navigation-toggle')
 page.keyboard.press('Escape')
 assert not page.locator('#sidebar').is_visible()
 page.click('#navigation-toggle')
 page.click('[href="#forecast"]')
 assert not page.locator('#sidebar').is_visible()
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 page.reload()
 expect(page.locator('#board')).to_be_visible()
 page.click('#navigation-toggle')
 page.click('[href="#commission"]')
 expect(page.locator('.pay-main')).to_be_visible()
 with page.expect_response('**/api/commission/lock') as locked:
  page.click('#pay-relock')
 assert locked.value.status==204
 page.reload()
 expect(page.locator('#pay-lock')).to_be_visible()
 page.fill('#pay-secret','test-commission')
 page.press('#pay-secret','Enter')
 expect(page.locator('.pay-main')).to_be_visible()
 page.select_option('#pay-month','2026-11')
 expect(page.locator('#pay-month')).to_be_enabled()
 page.reload()
 expect(page.locator('.pay-main')).to_be_visible()
 expect(page.locator('#pay-month')).to_have_value('2026-11')
 check_agent_width()
 assert len(page.context.cookies())==2
 assert all(c['expires']>time.time()+86300 for c in page.context.cookies())
 assert all(c['httpOnly'] and c['sameSite']=='Strict' for c in page.context.cookies())
 assert page.request.post(commission_url).status==401
 page.locator('.pay-main button').last.click()
 expect(page.locator('.pay-detail')).to_contain_text('Sales only')
 page.locator('.pay-detail summary').first.click()
 expect(page.locator('.pay-detail tbody td').first).to_have_text('2026-11-02')
 expect(page.locator('.pay-detail tfoot')).to_contain_text('Subtotal')
 expect(page.locator('.pay-detail tfoot td').last).to_have_text('50,000.00')
 with page.expect_response('**/api/logout') as logged_out:
  page.click('#logout')
 assert logged_out.value.status==204
 page.reload()
 expect(page.locator('#key')).to_be_enabled()
 assert page.locator('#login').is_visible() and not page.context.cookies()
 b.close()
server.should_exit=True
