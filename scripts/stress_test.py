"""Bounded synthetic stress: text rendering and isolated concurrent smoke processes."""
import argparse
import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import time
import documents as docs


def run(output, workers=4, runs=8, turns_count=10000):
    if not (1 <= workers <= 8 and workers <= runs <= 32 and 100 <= turns_count <= 20000):
        raise ValueError('workers 1..8; runs workers..32; turns 100..20000')
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    started=time.perf_counter()
    turns=[{'id':f't{i:05d}','start':i*.5,'end':i*.5+.4,'speaker':f'说话人{i%2+1}',
        'text':f'第{i}段，讨论方法与实际案例。'} for i in range(turns_count)]
    info={'id':'stress','title':'压力测试 #示例','source_url':'https://example.com/test'}
    manifest={'created_at':'synthetic','coverage_complete':True,'audio_duration':turns_count*.5,'speaker_report':{'count':2}}
    text=docs.compact_reading(docs.markdown(info,manifest,turns,True))
    for i in range(turns_count):
        if f'第{i}段，讨论方法与实际案例。' not in text:raise ValueError('render lost turn '+str(i))
    rendered=time.perf_counter()-started
    def one(index):
        command=[sys.executable,'-X','utf8',str(Path(__file__).with_name('smoke_test.py')),'--output',str(output/f'worker-{index}')]
        proc=subprocess.run(command,capture_output=True,encoding='utf-8',timeout=180)
        if proc.returncode:raise ValueError('smoke failed: worker '+str(index))
        data=json.loads(proc.stdout)
        if data.get('status')!='passed':raise ValueError('smoke incomplete')
        return {'worker':index,'receipt':data['receipt'],'artifacts':len(data['artifacts'])}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        results=list(pool.map(one,range(runs)))
    if len({x['receipt'] for x in results})!=runs:raise ValueError('task collision')
    return {'status':'passed','sample_kind':'synthetic','asr':'mocked','scope':'rendering_and_isolated_process_workflows',
        'turns':turns_count,'characters':len(text),'render_and_validation_seconds':round(rendered,3),
        'workers':workers,'runs':runs,'seconds':round(time.perf_counter()-started,3),'results':results}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True);parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--runs',type=int,default=8);parser.add_argument('--turns',type=int,default=10000)
    args=parser.parse_args()
    try:result=run(args.output,args.workers,args.runs,args.turns)
    except Exception as exc:
        print(json.dumps({'status':'failed','failed_script':'stress_test.py','message':str(exc)},ensure_ascii=False));raise SystemExit(1)
    (Path(args.output)/'stress-report.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(result,ensure_ascii=False,indent=2))
