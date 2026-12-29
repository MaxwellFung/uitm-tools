"""Exercise real loopback processes without SQL Server or company credentials."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil, socket, unittest
from unittest.mock import patch
import deploy as d

def port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        return sock.getsockname()[1]

class Changeover(unittest.TestCase):
    def test_live(self):
        with TemporaryDirectory() as directory:
            root=Path(directory)
            state=root/'releases'
            state.mkdir()
            shutil.copyfile(d.__file__,root/'start.py')
            (root/'keys.json').write_text(json.dumps({'invoice':'test'}))
            (root/'website.auth').write_text('test')
            stub="""import types, uvicorn
from fastapi import FastAPI
app=FastAPI()
api=types.SimpleNamespace(uvicorn=uvicorn)
@app.get('/')
def home():return 'UITM'
def snapshot():return ()
def calculate(n):return {'rows':[['healthy','']]}
"""
            sha='c'*40
            (root/'site_server.py').write_text(stub)
            (state/sha).mkdir()
            (state/sha/'site_server.py').write_text(stub)
            live,probe=port(),port()
            with patch.multiple(d,ROOT=root,STATE=state,__file__=str(root/'start.py')),patch.object(d,'github',return_value={'commit':{'sha':sha}}):
                original=d.launch('',live)
                try:
                    self.assertTrue(d.ready(original,live))
                    current=d.switch(original,sha,live,probe)
                    try:
                        self.assertEqual(d.get('active'),sha)
                        bad='d'*40
                        (state/bad).mkdir()
                        (state/bad/'site_server.py').write_text('raise ValueError()')
                        with self.assertRaises(RuntimeError):d.switch(current,bad,live,probe)
                        self.assertTrue(d.ready(current,live))
                        self.assertEqual(d.get('active'),sha)
                    finally:d.stop(current)
                finally:d.stop(original)
