"""Agent-neutral bootstrap, using only the Python standard library."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from bootstrap import configure_utf8, find_uv


class InstallError(ValueError):
    def __init__(self,message,stage,value,component=None):
        super().__init__(message)
        self.diagnostic={'failed_script':'setup.py','failed_stage':stage,'failed_input':str(value),
                         'component_script':component,'external_model_call':None}


def install(args,root=None,execute=True):
    root=Path(root or Path(__file__).resolve().parents[1]).resolve()
    file=root/'config.json'
    cfg=json.loads((file if file.exists() else root/'config.example.json').read_text(encoding='utf-8-sig'))
    for key,override,default in [('runtime',args.runtime,'runtime'),('output',args.output,'outputs')]:
        path=Path(override or cfg.get(key) or default).expanduser()
        cfg[key]=str((path if path.is_absolute() else root/path).resolve())
    runtime=Path(cfg['runtime']);python=runtime/'.venv'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    uv=find_uv()
    commands=[]
    if not python.is_file():commands.append([uv or 'uv','venv','--python','3.12',str(runtime/'.venv')])
    download_only=getattr(args,'download_only',False)
    commands.append([uv or 'uv','pip','install','--python',str(python),'-r',str(root/'requirements.txt')])
    if not download_only:commands.append([str(python),'-X','utf8',str(root/'scripts/setup_models.py'),'--runtime',str(runtime)])
    result={'status':'install_plan','config':cfg,'python':str(python),'commands':commands}
    if not execute:return result
    needed=['ffmpeg','ffprobe']
    if cfg.get('anonymous_api',{}).get('enabled'):needed.append('curl.exe' if os.name=='nt' else 'curl')
    missing=[name for name in needed if not shutil.which(name)]
    if not uv:missing.insert(0,'uv')
    if missing:raise InstallError('Missing dependencies: '+', '.join(missing)+'. Ask the host to provide these commands, then retry.','prerequisites',root/'requirements.txt')
    for command in commands:
        model_step=str(root/'scripts/setup_models.py') in command
        stage='models' if model_step else ('dependencies' if 'pip' in command else 'environment')
        try:subprocess.run(command,cwd=root,check=True,timeout=1800,stdout=sys.stderr)
        except (OSError,subprocess.SubprocessError) as exc:
            raise InstallError(f'{stage} 准备失败：{type(exc).__name__}，退出码 {getattr(exc,"returncode",None)}；修复后重跑安装，已有缓存保留',stage,
                               runtime/'models' if model_step else runtime/'.venv' if stage=='environment' else root/'requirements.txt','setup_models.py' if model_step else command[0]) from None
    # Publish configuration only after successful dependency/model setup.
    fd,name=tempfile.mkstemp(prefix='config-',suffix='.tmp',dir=root)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='') as stream:
            json.dump(cfg,stream,ensure_ascii=False,indent=2);stream.write('\n')
        Path(name).replace(file)
    finally:Path(name).unlink(missing_ok=True)
    check=[str(python),'-X','utf8',str(root/'scripts/transcribe.py'),'doctor']
    if download_only:check.append('--download-only')
    try:diagnostic=subprocess.run(check,cwd=root,check=True,timeout=120,capture_output=True,text=True,encoding='utf-8')
    except (OSError,subprocess.SubprocessError) as exc:
        raise InstallError('安装后环境检查执行失败：'+type(exc).__name__,'doctor',file,'transcribe.py') from None
    if diagnostic.stderr:print(diagnostic.stderr,file=sys.stderr)
    health=json.loads(diagnostic.stdout)
    if health.get('status')!='ready':raise InstallError('Environment not ready: '+', '.join(health.get('missing',[]))+'. Run doctor for details.','doctor',file,'transcribe.py')
    return {**result,'status':'installed','health':health,'next':'Read SKILL.md and run transcribe.py with the returned Python path.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime');parser.add_argument('--output')
    parser.add_argument('--plan',action='store_true',help='Show paths and commands without writing files or installing')
    parser.add_argument('--download-only',action='store_true',help='Prepare video download without fetching speech models')
    args=parser.parse_args()
    try:result=install(args,execute=not args.plan)
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print(json.dumps({'status':'error','failed_script':'setup.py','failed_stage':'configuration','failed_input':str(Path(__file__).resolve().parents[1]/'config.json'),**getattr(exc,'diagnostic',{}),'message':str(exc)},ensure_ascii=False));sys.exit(1)
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    configure_utf8()
    main()
