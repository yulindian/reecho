"""Run one smoke fixture first, then regression and packaging; stop at first failure."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[1]


def execute(stage, command, folder, expected=None):
    log=folder/(stage+'.log')
    try:
        with log.open('w',encoding='utf-8') as stream:
            result=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,cwd=ROOT,
                encoding='utf-8',timeout=600)
        if result.returncode:raise ValueError('command exit '+str(result.returncode))
        if expected:
            payload=json.loads(log.read_text(encoding='utf-8'))
            if payload.get('status')!=expected:raise ValueError('unexpected result status')
        return {'stage':stage,'status':'passed','log':str(log)}
    except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
        return {'stage':stage,'status':'failed','failed_stage':stage,
            'failed_script':('python -m unittest' if stage=='regression' else command[3] if len(command)>3 else command[0]),
            'failed_input':command[4:],'message':str(exc),'log':str(log),
            'command':command,'recovery':'修复本阶段后重跑验证；不删除媒体任务或缓存。'}


def run(output, stress=False):
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    folder=Path(tempfile.mkdtemp(prefix='verify-',dir=output))
    report={'status':'running','steps':[],'report':str(folder/'report.json')}
    python=[sys.executable,'-X','utf8']
    steps=[('smoke',python+[str(ROOT/'scripts/smoke_test.py'),'--output',str(folder/'smoke')],'passed'),
        ('regression',python+['-m','unittest','discover','-s',str(ROOT/'scripts'),'-p','test_*.py'],None)]
    if stress:steps.append(('stress',python+[str(ROOT/'scripts/stress_test.py'),'--output',str(folder/'stress')],'passed'))
    steps.append(('package',python+[str(ROOT/'scripts/package_skill.py'),'--output',str(folder/'package')],'packaged'))
    try:
        version=(ROOT/'VERSION').read_text(encoding='utf-8').strip()
        skill=(ROOT/'SKILL.md').read_text(encoding='utf-8')
        if not re.search(r'version:\s*[\"\']?'+re.escape(version)+r'[\"\']?\s*$',skill,re.M):
            raise ValueError('VERSION and SKILL.md version mismatch')
        for stage,command,expected in steps:
            result=execute(stage,command,folder,expected);report['steps'].append(result)
            if result['status']=='failed':
                report.update(result);break
        else:report['status']='passed'
    except (OSError,ValueError) as exc:
        report.update(status='failed',failed_stage='version',failed_script='verify_skill.py',failed_input=str(ROOT/'VERSION'),message=str(exc))
    Path(report['report']).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True);parser.add_argument('--stress',action='store_true')
    args=parser.parse_args();result=run(args.output,args.stress)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['status']=='passed' else 1)
