"""Standard-library startup helpers, shared by installer and first-use guide."""
import os
from pathlib import Path
import shutil
import sys


def configure_utf8():
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,'reconfigure'):
            stream.reconfigure(encoding='utf-8',errors='backslashreplace')


def find_uv():
    found=shutil.which('uv')
    if found:return found
    name='uv.exe' if os.name=='nt' else 'uv'
    folders=[Path.home()/'.local'/'bin',Path.home()/'.cargo'/'bin',Path(sys.executable).parent]
    if os.environ.get('UV_INSTALL_DIR'):folders.insert(0,Path(os.environ['UV_INSTALL_DIR']).expanduser())
    for folder in folders:
        candidate=folder/name
        if candidate.is_file() and os.access(candidate,os.X_OK):return str(candidate.resolve())
    return None
