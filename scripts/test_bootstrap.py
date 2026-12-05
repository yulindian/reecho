import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import bootstrap

class BootstrapTests(unittest.TestCase):
    def test_uv_fallback_and_missing(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(bootstrap.shutil,'which',return_value=None), patch.object(bootstrap.Path,'home',return_value=Path(folder)), patch.dict(os.environ,{'UV_INSTALL_DIR':folder}):
            uv=Path(folder)/('uv.exe' if os.name=='nt' else 'uv');uv.write_bytes(b'test');uv.chmod(0o700)
            self.assertEqual(bootstrap.find_uv(),str(uv.resolve()))
    def test_path_takes_priority(self):
        with patch.object(bootstrap.shutil,'which',return_value='chosen-uv'):
            self.assertEqual(bootstrap.find_uv(),'chosen-uv')
    def test_redirected_guide_is_utf8_even_with_legacy_encoding(self):
        env=dict(os.environ,PYTHONIOENCODING='cp936',PYTHONUTF8='0')
        p=subprocess.run([sys.executable,str(Path(__file__).with_name('guide.py')),'--mode','download'],capture_output=True,env=env,check=True)
        data=json.loads(p.stdout.decode('utf-8'))
        self.assertIn('只下载',data['welcome'])
