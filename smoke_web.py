import time, threading
from zipfile import ZipFile
from playwright.sync_api import sync_playwright, expect
from preview import build_preview

s = build_preview('fake')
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
 auth=page.request.post('http://127.0.0.1:18769/api/login',headers={'X-Website-Password':'fake'})
 headers={'Authorization':'Bearer '+auth.json()['token']}
 assert page.request.get('http://127.0.0.1:18769/api/forecast',headers=headers).status==200
 assert page.request.post('http://127.0.0.1:18769/api/logout',headers=headers).status==204
 assert page.request.get('http://127.0.0.1:18769/api/forecast',headers=headers).status==401
 page.fill('#key','bad');page.click('#login .primary');page.wait_for_selector('#error:not(:empty)')
 expect(page.locator('#login .primary')).to_have_text('Sign in')
 assert page.locator('#key').is_enabled()
 original = s.snapshot
 release = threading.Event()
 def pending_snapshot():
  release.wait(5)
  return original()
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
 assert labels[8:12]==['Dec 2026','Jan 2027','Feb 2027','Mar 2027']
 assert labels[-1]=='4-mo total ↓' and len(labels)==13
 assert page.locator('#rows tr').first.locator('td').all_text_contents()[3:]==['10','0','0','0','0','10','10','10','10','40']
 assert page.locator('#rows tr').count()==4
 page.locator('#head button').first.click()
 page.fill('#search','P1')
 assert page.locator('#rows tr').count()==1
 for ext in ['xlsx','csv']:
  with page.expect_download() as d:page.click('[data-format='+ext+']')
  path=d.value.path()
  output=ZipFile(path).read('xl/worksheets/sheet1.xml').decode() if ext=='xlsx' else path.read_text()
  assert 'Mar 2027' in output and '4-mo total' in output and 'Review' not in output
  assert 'P1' in output and 'P2' not in output
 page.fill('#search','');page.check('#review')
 assert page.locator('#rows tr').count()==1
 assert page.request.post('http://127.0.0.1:18769/api/planning',data={}).status==401
 page.click('[href="#planning"]')
 expect(page.locator('#title')).to_have_text('Chee San Stock Planning')
 expect(page.locator('.product-link')).to_have_count(8)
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
 assert '1500' in output and 'Manual months' not in output and 'Jan 2027' in output and 'LAB-102' not in output
 page.click('[href="#forecast"]')
 expect(page.locator('#title')).to_have_text('Nina Stock Planning')
 assert page.is_checked('#review')
 page.click('[href="#planning"]')
 expect(receipts).to_have_text(['30','18','18','18','18','18'])
 page.set_viewport_size({'width':390,'height':844})
 page.locator('#sidebar').wait_for(state='hidden')
 page.click('#navigation-toggle')
 assert page.locator('#sidebar').is_visible()
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 page.keyboard.press('Escape')
 assert not page.locator('#sidebar').is_visible()
 page.click('#navigation-toggle')
 page.click('[href="#forecast"]')
 assert not page.locator('#sidebar').is_visible()
 assert page.evaluate('document.body.scrollWidth<=innerWidth')
 page.click('#logout');assert page.locator('#key').is_visible()
 b.close()
server.should_exit=True
