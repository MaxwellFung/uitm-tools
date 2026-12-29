"""Run the real entry point with no checkout on the Python import path."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class EmbeddedStartup(unittest.TestCase):
    def test_setup_imports_before_connect(self):
        script = Path(__file__).resolve().with_name("prepare_database.py")
        code = """
import runpy, sys, types
from pathlib import Path
root = Path(sys.argv[1]).parent
assert str(root) not in sys.path
def stop(*args, **kwargs):
    for name in ('api', 'site_server', 'forecast', 'passwords', 'excel'):
        assert Path(sys.modules[name].__file__).resolve().parent == root, name
    raise SystemExit(0)
sys.modules['pyodbc'] = types.SimpleNamespace(connect=stop)
runpy.run_path(sys.argv[1], run_name='__main__')
raise AssertionError('Database preflight was never reached')
"""
        with tempfile.TemporaryDirectory() as cwd:
            p = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(script)],
                               cwd=cwd, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
