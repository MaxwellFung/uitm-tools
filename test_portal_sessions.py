"""Exercise persistent browser sessions with synthetic credentials and isolated storage."""
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from fastapi import Request, Response, HTTPException
import site_server as site


class PortalSessionTests(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        private=self.root/'private'
        private.mkdir()
        self.access=private/'commission-access.auth'
        self.access.write_text(site.verifier('sample-commission'))
        self.now=1800000000
        for key,value in [('commission_dir',private),('is_demo',lambda:False),
                          ('password_record',site.verifier('sample-site')),('time',lambda:self.now)]:
            override=patch.object(site,key,value)
            override.start()
            self.addCleanup(override.stop)
        self.cookies={}
        response=Response()
        site.login(self.request(**{'x-website-password':'sample-site'}),response)
        self.save(response)

    def request(self,**headers):
        headers['cookie']='; '.join(f'{k}={v}' for k,v in self.cookies.items())
        headers['x-uitm-client']='portal'
        return Request({'type':'http','headers':[(k.encode(),v.encode()) for k,v in headers.items()]})

    def save(self,response):
        for header in response.headers.getlist('set-cookie'):
            cookie=SimpleCookie(header)
            for name,value in cookie.items():
                self.assertTrue(name.startswith('__Host-') and value['secure'] and value['httponly'])
                self.assertEqual(value['samesite'],'strict')
                if value.value:
                    self.assertEqual(int(value['max-age']),86400)
                    self.cookies[name]=value.value

    def unlock(self):
        req=self.request(**{'x-commission-password':'sample-commission'})
        response=Response()
        site.unlock_commission(req,response,site.authorize(req))
        self.save(response)

    def test_persistent_day_from_unlock(self):
        self.now+=86399
        self.assertEqual(site.session_state(self.request()),dict(active=True,seconds=0))
        self.unlock()
        db=self.root/'releases'/'portal-sessions.sqlite3'
        for secret in [*self.cookies.values(),site.password_record,self.access.read_text()]:
            self.assertNotIn(secret.encode(),db.read_bytes())
        self.now+=86399
        with patch.object(site,'sessions',{}),patch.object(site,'commission_sessions',{}):
            self.assertEqual(site.session_state(self.request()),dict(active=True,seconds=1))
        self.now+=1
        self.assertEqual(site.session_state(self.request()),dict(active=False))

    def test_revocation_and_password_changes(self):
        self.unlock()
        with patch.object(site,'password_record','changed'):
            self.assertFalse(site.session_state(self.request())['active'])
        with patch.object(site,'commission_record',return_value='changed'):
            self.assertEqual(site.session_state(self.request()),dict(active=True,seconds=0))
        req=self.request()
        site.lock_commission(req,site.authorize(req))
        self.assertEqual(site.session_state(self.request()),dict(active=True,seconds=0))
        self.unlock()
        req=self.request()
        site.logout(req,site.authorize(req))
        self.assertFalse(site.session_state(self.request())['active'])
        with self.assertRaises(HTTPException):
            site.authorize(self.request())
