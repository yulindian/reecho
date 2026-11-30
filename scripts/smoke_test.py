"""One synthetic end-to-end fixture; never accepts real transcripts automatically."""
import argparse
import array
from contextlib import redirect_stdout
import json
import math
from pathlib import Path
import tempfile
import sys
import wave


def run(output):
    # Lazy imports let --help work before the speech environment is installed.
    import documents as docs
    import task_status
    import workflow
    from unittest.mock import patch
    output=Path(output).resolve();output.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix='synthetic-smoke-',dir=output))
    stage='fixture';receipt=None
    try:
        media=root/'synthetic.wav'
        with wave.open(str(media),'wb') as stream:
            stream.setparams((1,2,16000,0,'NONE','not compressed'))
            stream.writeframes(array.array('h',(int(6000*math.sin(i*2*math.pi*440/16000)) for i in range(48000))).tobytes())
        cfg={'runtime':str(root/'runtime'),'output':str(root/'results'),'asr_language':'en','threads':1,
             'onboarding':{'output_confirmed':True},'anonymous_api':{'enabled':False}}
        asr={'duration':3,'elapsed_this_run':0,'chunks':[{'start':0,'end':3,'text':'Save 10 files. Do not delete them.',
             'tokens':['Save 10 files.',' Do not',' delete them.'],'timestamps':[.1,1.1,2.1]}]}
        speaker={'segments':[{'start':0,'end':3,'speaker':0,'margin':1}],
                 'report':{'count':1,'count_mode':'estimated','accuracy_verified':False}}
        doctor=workflow.cli.doctor
        stage='start'
        with patch('engine.asr',return_value=asr),patch('engine.diarize',return_value=speaker), \
             patch('workflow.cli.doctor',side_effect=lambda c,download_only=False:doctor(c,download_only=True)):
            result=workflow.start(str(media),'transcribe',cfg,translate_to='zh')
        receipt=result.get('receipt')
        if result['status']!='review_pending':raise ValueError(json.dumps(result,ensure_ascii=False))
        job=Path(result['job']);turns=docs.read_json(job/'turns.corrected.json')
        if len(turns)!=1 or turns[0]['text']!='Save 10 files. Do not delete them.':raise ValueError('合成原稿不匹配')
        stage='invalid_edit_test'
        bad=root/'invalid-edits.json';docs.write_json(bad,{'reviewed_ids':['missing-id'],'edits':[]})
        rejected=workflow.finish(receipt,cfg,edits=bad)
        if rejected.get('failed_stage')!='apply_edits' or rejected.get('error_code')!='invalid_payload':raise ValueError('无效输入未被正确定位')
        stage='review'
        edits=root/'edits.json';docs.write_json(edits,{'reviewed_ids':[turns[0]['id']],'edits':[]})
        result=workflow.finish(receipt,cfg,edits=edits)
        if result['status']!='quality_pending':raise ValueError('缺少质量验收门槛')
        stage='quality'
        accept=root/'acceptance.json';docs.write_json(accept,{'snapshot_fingerprint':result['quality']['snapshot_fingerprint'],
            'accepted_issues':[{'turn_id':t['turn_id'],'reason':'仅合成测试固定夹具；不是实际内容听审或自动验收'} for t in result['quality']['issues']]})
        result=workflow.finish(receipt,cfg,acceptance=accept)
        if result['status']!='summary_pending':raise ValueError('缺少总结门槛')
        stage='summary'
        summary=root/'summary.json';docs.write_json(summary,{'mode':'overview','summary':'保存 10 个文件，并提醒不要删除。'})
        result=workflow.finish(receipt,cfg,summary=summary)
        if result['status']!='translation_pending':raise ValueError('缺少翻译门槛')
        stage='translation'
        translated=root/'translation-input.json';docs.write_json(translated,{'source_language':'en','target_language':'zh','turns':[
            {'turn_id':turns[0]['id'],'source_text':turns[0]['text'],'text':'保存 10 个文件，不要删除它们。'}]})
        result=workflow.finish(receipt,cfg,translation=translated)
        if result['status']!='complete' or not result['verified']:raise ValueError('未完成导出核验')
        stage='delivery_verify'
        status=task_status.inspect(receipt)
        if not status['artifacts_verified'] or len(status['artifacts'])!=7:raise ValueError('成果不完整')
        if '保存 10 个文件' not in Path(result['translation_path']).read_text(encoding='utf-8'):raise ValueError('译文回读不一致')
        if workflow.finish(receipt,cfg)['status']!='existing':raise ValueError('重跑未复用成品')
        report={'status':'passed','sample_kind':'synthetic_fixture','model_inference':'mocked','platform_network':'not_tested',
                'verification_scope':'real_local_media_conversion_and_workflow_contracts','steps':['start','review','quality','summary','translation','export','verify','resume'],
                'injected_failure':{'script':'transcribe.py apply-edits','input':str(bad),'stage':'apply_edits','recovery':'same receipt, corrected payload'},
                'receipt':receipt,'artifacts':status['artifacts'],'report':str(root/'report.json')}
    except Exception as exc:
        report={'status':'error','sample_kind':'synthetic_fixture','failed_script':'smoke_test.py','failed_stage':stage,
                'failed_input':str(root),'receipt':receipt,'message':str(exc),'external_model_call':None,'report':str(root/'report.json')}
    docs.write_json(root/'report.json',report);return report


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=Path(__file__).resolve().parents[1]/'.local/smoke')
    a=p.parse_args()
    try:
        with redirect_stdout(sys.stderr):result=run(a.output)
    except Exception as exc:result={'status':'error','failed_script':'smoke_test.py','failed_stage':'dependencies','failed_input':str(a.output),'message':str(exc)}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['status']=='passed' else 1


if __name__=='__main__':raise SystemExit(main())
