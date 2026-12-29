from pathlib import Path
import sys,time,threading
from datetime import datetime
from zipfile import ZipFile
import types,uvicorn
from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware
app=FastAPI()
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1'])
sys.modules['api']=types.SimpleNamespace(app=app,uvicorn=uvicorn)
import site_server as s
from playwright.sync_api import sync_playwright
s.password_record=s.verifier('fake')
now=datetime(2026,12,29)
stock=[('P'+str(i),'Example product '+str(i),'VIAL','WH11','PACK',2,rate,1) for i,rate in enumerate([1,4,5,None])]
sales=[('P'+str(i),'Example product '+str(i),'VIAL',datetime(2026,m,1),'VIAL',10,1,1,0,0) for i in range(4) for m in [9,10,11]]
s.snapshot=lambda:(stock,sales,now,datetime(2026,11,28).date())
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
 page.fill('#key','bad');page.click('.primary');page.wait_for_selector('#error:not(:empty)')
 page.fill('#key','fake');page.click('.primary');page.wait_for_selector('#rows tr')
 labels=page.locator('#head button').all_text_contents()
 assert labels[8:12]==['Dec 2026','Jan 2027','Feb 2027','Mar 2027']
 assert labels[-1]=='4-mo total ↓' and len(labels)==13
 assert page.locator('#rows tr').first.locator('td').all_text_contents()[-5:]==['8','10','10','10','38']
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
 page.set_viewport_size({'width':390,'height':844})
 print(page.evaluate('[document.body.scrollWidth,innerWidth]'))
 page.click('#logout');assert page.locator('#key').is_visible()
 b.close()
server.should_exit=True
