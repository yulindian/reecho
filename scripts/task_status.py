"""Read a workflow receipt and verify completed artifacts without running models."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def inspect(receipt):
    receipt=Path(receipt).resolve();state=read(receipt)
    if not isinstance(state,dict):raise ValueError('回执必须是 JSON 对象')
    result=state.get('result') or {}
    if not isinstance(result,dict):raise ValueError('回执 result 必须是对象')
    status=result.get('status','not_started')
    failure={k:result[k] for k in ('failed_stage','failed_script','failed_input','component_stage','error_code','message') if k in result}
    command='finish' if status in ('review_pending','quality_pending','summary_pending','translation_pending','complete','existing') else 'resume'
    if failure.get('failed_stage') in ('review','apply_edits','quality','accept_quality','summary','translation','finalize'):command='finish'
    verified=False;artifacts=[]
    if status in ('complete','existing'):
        job=Path(state['job']);manifest=read(job/'manifest.json');records=manifest.get('export_artifacts') or {}
        verified=bool(records)
        for key,record in records.items():
            path=Path(record['path']);ok=path.is_file() and digest(path)==record.get('sha256')
            artifacts.append({'kind':key,'path':str(path),'verified':ok});verified=verified and ok
        if (job/'export-transaction.json').exists():verified=False
        if state.get('mode')=='both':
            video=Path(state.get('video_path') or '_missing_video')
            video_ok=video.is_file() and bool(state.get('video_sha256')) and digest(video)==state['video_sha256']
            artifacts.append({'kind':'video','path':str(video),'verified':video_ok})
            verified=verified and video_ok
            if not video_ok:command='resume'
        if not verified:status='artifact_mismatch'
    elif status=='video_ready':
        path=Path(state.get('video_path') or result.get('video_path',''))
        verified=path.is_file() and bool(state.get('video_sha256')) and digest(path)==state['video_sha256']
        if not verified:status='artifact_mismatch'
    materials={'review_pending':'edits','quality_pending':'acceptance','summary_pending':'summary','translation_pending':'translation'}
    material=materials.get(status)
    dispatch={'requires_agent_judgment':material is not None,'material':material,
        'rules':'references/translation.md' if material=='translation' else 'references/operations.md',
        'submit_args':['workflow.py','finish',str(receipt),'--'+material,'<JSON_FILE>'] if material else None}
    if status=='review_pending':dispatch['read_args']=['transcribe.py','review',str(state.get('job')),'--next','--count','60','--max-chars','6000']
    if status=='quality_pending':dispatch['read_args']=['review_queue.py',str(state.get('job')),'--limit','20']
    return {'dispatch':dispatch,'status':status,'receipt':str(receipt),'job':state.get('job'),
            'artifacts_verified':verified,'verification_scope':'artifact_integrity_only','artifacts':artifacts,
            'failure':failure,'next_command':None if verified else ['workflow.py',command,str(receipt)],
            'agent_action':{'review_pending':'读取原稿并校对','quality_pending':'逐项核查疑点再提交验收',
                            'summary_pending':'基于已读全文写总结','translation_pending':'逐段翻译并对照原文',
                            'artifact_mismatch':'先核查文件变化，再用原回执恢复'}.get(status,result.get('recovery_hint',''))}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('receipt');a=p.parse_args()
    try:result=inspect(a.receipt)
    except Exception as exc:result={'status':'error','failed_stage':'receipt_read','failed_script':'task_status.py','failed_input':a.receipt,'message':str(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 1 if result['status'] in ('error','artifact_mismatch') else 0


if __name__=='__main__':
    from bootstrap import configure_utf8
    configure_utf8()
    raise SystemExit(main())
