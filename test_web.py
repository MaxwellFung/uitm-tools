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
s.snapshot=lambda:(stock,sales,now)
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
 print(page.locator('#rows').inner_text())
 assert page.locator('#rows tr').count()==4
 page.locator('#head button').first.click()
 page.fill('#search','P1')
 assert page.locator('#rows tr').count()==1
 for ext in ['xlsx','csv']:
  with page.expect_download() as d:page.click('[data-format='+ext+']')
  path=d.value.path()
  if ext=='xlsx':assert ZipFile(path).testzip()==None
  else:assert 'P1' in path.read_text() and 'P2' not in path.read_text()
 page.fill('#search','');page.check('#review')
 assert page.locator('#rows tr').count()==1
 page.set_viewport_size({'width':390,'height':844})
 print(page.evaluate('[document.body.scrollWidth,innerWidth]'))
 page.click('#logout');assert page.locator('#key').is_visible()
 b.close()
server.should_exit=True
