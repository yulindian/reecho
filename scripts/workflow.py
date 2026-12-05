"""One-input driver. Stops for agent review, acceptance and summary; never calls an LLM."""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import sys

import documents as docs
import failures
import inputs
import preferences
import privacy
import quality
import sources
import summaries
import translations
import transcribe as cli

ROOT=Path(__file__).resolve().parents[1]
RESULT_STREAM=sys.stdout


def save(receipt,state,result):
    state['result']=result;docs.write_json(receipt,state)
    return {**result,'receipt':str(receipt)}


def failure(receipt,state,stage,script,value,exc):
    result={'status':'error',**failures.describe(exc),'failed_stage':stage,
            'failed_script':script,'failed_input':privacy.source_url(value) if str(value).startswith(('http://','https://')) else str(value),
            'message':sources.redact(exc),'job':state.get('job'),
            'recovery_hint_detail':'修复此步骤的输入或依赖后使用原 receipt 续跑，不重建任务。'}
    if stage in ('apply_edits','accept_quality','summary','translation') and isinstance(exc,ValueError):
        result.update(error_code='invalid_payload',retryable=False,
                      recovery_hint='检查当前步骤的 JSON、段落 ID 和版本指纹；修复后重新 finish，不重新获取媒体。')
    if state.get('video_path'):result['video_path']=state['video_path']
    manifest=Path(state.get('job') or '.')/'manifest.json'
    if stage=='transcribe' and manifest.is_file():
        try:result['component_stage']=docs.read_json(manifest).get('failed_stage')
        except (ValueError,OSError):pass
    return save(receipt,state,result)


def start(value,mode,cfg,output=None,translate_to='auto'):
    if mode not in ('download','transcribe','both'):raise ValueError('mode must be download, transcribe or both')
    if translate_to not in ('auto','zh','off'):raise ValueError('translate_to 必须为 auto、zh 或 off')
    value=inputs.normalize(value)
    confirmed=isinstance(cfg.get('onboarding'),dict) and cfg['onboarding'].get('output_confirmed') is True
    if output is None and not confirmed:
        return {'status':'output_choice_required','next':'先询问默认位置，用 preferences.py set-output PATH --confirmed 保存；本次位置用 --output。'}
    target=preferences.output_path(ROOT,cfg,output)
    identity=[value,mode,str(target)]
    if translate_to!='auto':identity.append(translate_to)
    key=hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode()).hexdigest()[:20]
    receipt=Path(cfg['runtime'])/'workflows'/key/'request.json'
    with cli.job_lock(receipt.parent):
        if not receipt.exists():docs.write_json(receipt,{'version':1,'mode':mode,'input':value,'output':str(target),'translate_to':translate_to})
        return _resume(receipt,cfg)


def resume(receipt,cfg):
    receipt=Path(receipt).resolve()
    with cli.job_lock(receipt.parent):return _resume(receipt,cfg)


def _resume(receipt,cfg):
    state=docs.read_json(receipt)
    stage='preflight';script='transcribe.py doctor';value=str(ROOT/'config.json')
    try:
        health=cli.doctor(cfg,download_only=state['mode']=='download')
        if health['status']!='ready':raise failures.WorkflowError('环境缺失：'+', '.join(health.get('missing',[])),
            {'error_code':'dependency_missing','retryable':False,'recovery_hint':'按 doctor 缺失项修复环境，再 resume 原回执。'})
        stage='output_check';script='preferences.py check_writable';value=state['output']
        preferences.check_writable(state['output'])
        if state['mode'] in ('download','both'):
            stage='download';script='transcribe.py download';value=state['input']
            if state.get('video_path'):
                import video_download
                video_download.probe_video(Path(state['video_path']))
                if docs.file_hash(state['video_path'])!=state.get('video_sha256'):raise ValueError('已下载的视频发生变化；保留原回执，先核查文件')
            else:
                result=cli.download_video(argparse.Namespace(input=value,output=state['output'],cookies=None),cfg)
                if result.get('status')!='video_ready':raise ValueError('下载没有返回 video_ready')
                state.update(video_path=result['video_path'],title=result.get('title'))
                state['video_sha256']=docs.file_hash(state['video_path'])
                docs.write_json(receipt,state)
            if state['mode']=='download':return save(receipt,state,{'status':'video_ready','video_path':state['video_path']})
        stage='transcribe';script='transcribe.py run';value=state.get('video_path') or state['input']
        # Deterministic job recorded before inference, so even a model failure can resume.
        if not state.get('job'):
            state['job']=str(inputs.job_path(value,cfg['runtime'],None,None));docs.write_json(receipt,state)
        args=argparse.Namespace(input=value,output=state['output'],cookies=None,job=state['job'],
            limit_seconds=None,prepare_only=False,language=None,speakers='auto',speaker_evidence='',
            source_url=state['input'] if state.get('video_path') and state['input'].startswith(('http://','https://')) else None,title=state.get('title'))
        result=cli.run(args,cfg)
        if result.get('status')!='review_pending':raise ValueError('识别没有返回 review_pending')
        if state.get('video_path'):result['video_path']=state['video_path']
        return save(receipt,state,{**result,'next':'读取 review；Agent 校对后 workflow.py finish RECEIPT --edits FILE'})
    except Exception as exc:return failure(receipt,state,stage,script,value,exc)


def finish(receipt,cfg,edits=None,acceptance=None,summary=None,translation=None):
    receipt=Path(receipt).resolve()
    with cli.job_lock(receipt.parent):return _finish(receipt,cfg,edits,acceptance,summary,translation)


def _finish(receipt,cfg,edits,acceptance,summary,translation=None):
    state=docs.read_json(receipt);stage='review';script='transcribe.py review';value=state.get('job')
    try:
        if not value:raise ValueError('回执没有转录 job，请先 resume 完成识别')
        job=Path(value)
        if edits:
            stage='apply_edits';script='transcribe.py apply-edits';value=str(edits)
            cli.edit(argparse.Namespace(job=str(job),input=str(edits),check=False))
        stage='review';script='transcribe.py review';value=str(job)
        with cli.job_lock(job):
            docs.recover_review(job)
            turns=docs.read_json(job/'turns.corrected.json');review=docs.read_json(job/'review-state.json')
            docs._validate_audit(docs.read_json(job/'turns.raw.json'),turns,review)
            if set(review['reviewed_ids'])!={t['id'] for t in turns}:
                return save(receipt,state,{'status':'review_pending','job':str(job),'next':'transcribe.py review JOB --next；只标记实际核查过的段落'})
            stage='quality';script='transcribe.py quality';value=str(job)
            report=quality.check(job)
            if acceptance:
                stage='accept_quality';script='transcribe.py accept-quality';value=str(acceptance)
                quality.accept(job,docs.read_json(acceptance))
            else:
                try:quality.require_accepted(job)
                except ValueError:
                    return save(receipt,state,{'status':'quality_pending','job':str(job),'quality':report,'next':'Agent 核查全部疑点后 finish RECEIPT --acceptance FILE；禁止自动验收'})
            stage='summary';script='transcribe.py apply-summary';value=str(summary) if summary else str(job)
            if summary:summaries.save(job,docs.read_json(summary))
            else:
                try:summaries.load(job,required=True)
                except ValueError as exc:
                    return save(receipt,state,{'status':'summary_pending','job':str(job),'reason':str(exc),'next':'Agent 根据已校对全文写总结，再 finish RECEIPT --summary FILE'})
            stage='translation';script='transcribe.py apply-translation';value=str(translation) if translation else str(job)
            include_translation=state.get('translate_to','auto')!='off' or translation is not None
            need_translation=translations.required(job,state.get('translate_to','auto')) or translation is not None
            if translation:translations.save(job,docs.read_json(translation))
            try:
                if include_translation:translations.load(job,required=need_translation)
            except ValueError as exc:
                return save(receipt,state,{'status':'translation_pending','job':str(job),'reason':str(exc),
                    'next':'Agent 逐段英转中后 finish RECEIPT --translation FILE；保留英文原稿'})
        stage='finalize';script='transcribe.py finalize';value=str(job)
        result=cli.finalize_job(argparse.Namespace(job=str(job),output=state['output'],require_summary=True,require_translation=need_translation,include_translation=include_translation),cfg)
        if result.get('status') not in ('complete','existing') or not result.get('verified'):raise ValueError('导出未通过文件完整性检查')
        if state.get('video_path'):result['video_path']=state['video_path']
        return save(receipt,state,result)
    except Exception as exc:return failure(receipt,state,stage,script,value,exc)


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('start');p.add_argument('input');p.add_argument('--mode',required=True,choices=['download','transcribe','both']);p.add_argument('--output')
    p.add_argument('--translate-to',choices=['auto','zh','off'],default='auto')
    p=sub.add_parser('resume');p.add_argument('receipt')
    p=sub.add_parser('finish');p.add_argument('receipt');p.add_argument('--edits');p.add_argument('--acceptance');p.add_argument('--summary')
    p.add_argument('--translation')
    args=parser.parse_args()
    try:
        cfg=cli.config()
        if args.command=='start':result=start(args.input,args.mode,cfg,args.output,args.translate_to)
        elif args.command=='resume':result=resume(args.receipt,cfg)
        else:result=finish(args.receipt,cfg,args.edits,args.acceptance,args.summary,args.translation)
    except Exception as exc:
        result={'status':'error',**failures.describe(exc),'failed_stage':'request','failed_script':'workflow.py',
                'failed_input':str(getattr(args,'receipt',getattr(args,'input',ROOT/'config.json'))),'message':sources.redact(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2),file=RESULT_STREAM)
    return 1 if result['status']=='error' else (2 if result['status']=='output_choice_required' else 0)


if __name__=='__main__':
    from bootstrap import configure_utf8
    configure_utf8()
    with redirect_stdout(sys.stderr):
        code=main()
    raise SystemExit(code)
