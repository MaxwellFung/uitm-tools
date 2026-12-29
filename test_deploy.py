import io, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import Mock,patch
import deploy as d

SHA='a'*40
class Deployment(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state=patch.object(d,'STATE',Path(tmp.name))
        state.start()
        self.addCleanup(state.stop)

    def test_gate(self):
        run=dict(status='completed', conclusion='success',head_branch='main',event='push',
                 head_repository={'full_name':d.REPO},head_sha=SHA)
        with patch.object(d,'github',return_value={'workflow_runs':[run]}):
            self.assertEqual(d.approved(),SHA)
            for key,value in [('conclusion','failure'),('status','queued'),('head_branch','dev'),
                              ('event','pull_request'),('head_sha','../bad'),('head_repository',{'full_name':'another/repo'})]:
                with patch.dict(run,{key:value}):self.assertIsNone(d.approved())

    def test_allowlist(self):
        buf=io.BytesIO()
        with zipfile.ZipFile(buf,'w') as z:
            for name in d.FILES+('Install.ps1','keys.json','../bad','dns.env','stock.sql'):
                z.writestr('app/'+name,'# test')
        d.unpack(buf.getvalue(),d.STATE)
        self.assertEqual(set(d.FILES),{p.name for p in d.STATE.iterdir()})

    def test_switch(self):
        old,probe,new=Mock(),Mock(),Mock()
        d.mark('active','b'*40)
        with patch.object(d,'github',return_value={'commit':{'sha':SHA}}),patch.object(d,'stop') as stop,patch.object(d,'launch',side_effect=[probe,new]),patch.object(d,'ready',side_effect=[True,True]):
            self.assertIs(d.switch(old,SHA),new)
            stop.assert_any_call(old)
        self.assertEqual(d.get('active'),SHA)
        self.assertEqual(d.get('previous'),'b'*40)

    def test_bad_release(self):
        old,probe,new=Mock(),Mock(),Mock()
        d.mark('active','b'*40)
        with patch.object(d,'github',return_value={'commit':{'sha':SHA}}),patch.object(d,'stop') as stop,patch.object(d,'launch',side_effect=[probe,new]),patch.object(d,'ready',side_effect=[True,False]):
            with self.assertRaises(RuntimeError):d.switch(old,SHA)
            stop.assert_any_call(new)
        self.assertEqual(d.get('active'),'b'*40)
