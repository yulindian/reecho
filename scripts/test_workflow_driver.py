"""Deterministic scheduling contracts; only synthetic inputs, no model API."""
import argparse
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import documents as docs
import preferences
import workflow


class DriverTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.config={'runtime':str(self.root/'runtime'),'output':str(self.root/'out'),
                     'onboarding':{'output_confirmed':True},'custom':'preserve'}
        docs.write_json(self.root/'config.example.json',self.config)

    def test_preferences_require_choice_and_preserve_settings(self):
        cfg={**self.config,'onboarding':{}}
        docs.write_json(self.root/'config.json',cfg)
        self.assertEqual(preferences.inspect(self.root)['status'],'output_choice_required')
        preferences.confirm(self.root,'中文 空格')
        result=docs.read_json(self.root/'config.json')
        self.assertEqual(result['custom'],'preserve')
        self.assertTrue(result['onboarding']['output_confirmed'])
        self.assertEqual(result['output'],str(self.root/'中文 空格'))

    def test_bad_config_not_overwritten(self):
        path=self.root/'config.json';path.write_text('{broken',encoding='utf-8')
        with self.assertRaises(ValueError):preferences.confirm(self.root,'out')
        self.assertEqual(path.read_text(),'{broken')

    def test_unconfirmed_blocks_before_media(self):
        cfg={**self.config,'onboarding':{}}
        with patch('workflow.cli.download_video') as get:
            result=workflow.start('https://example.com/video','download',cfg)
        self.assertEqual(result['status'],'output_choice_required');get.assert_not_called()

    def test_failed_download_reports_stage_and_stops(self):
        with patch('workflow.cli.doctor',return_value={'status':'ready'}),patch('workflow.cli.download_video',side_effect=ValueError('fixture failed')) as get,patch('workflow.cli.run') as run:
            result=workflow.start('https://example.com/video','both',self.config)
        self.assertEqual(result['failed_stage'],'download')
        self.assertEqual(result['failed_script'],'transcribe.py download')
        self.assertEqual(result['failed_input'],'https://example.com/video')
        get.assert_called_once();run.assert_not_called()

    def test_both_resumes_saved_video_without_downloading(self):
        video=self.root/'video.mp4';video.write_bytes(b'fixture')
        with patch('workflow.cli.doctor',return_value={'status':'ready'}),patch('workflow.cli.download_video',return_value={'status':'video_ready','video_path':str(video),'title':'合成'}),patch('workflow.cli.run',side_effect=ValueError('model failed')):
            result=workflow.start('https://example.com/video','both',self.config)
        with patch('workflow.cli.doctor',return_value={'status':'ready'}),patch('video_download.probe_video'),patch('workflow.cli.download_video') as get,patch('workflow.cli.run',return_value={'status':'review_pending','job':str(self.root/'job')}) as run:
            resumed=workflow.resume(result['receipt'],self.config)
        get.assert_not_called();self.assertEqual(run.call_args.args[0].input,str(video))
        self.assertEqual(resumed['status'],'review_pending')

    def fixture(self):
        job=self.root/'job';job.mkdir()
        turns=[{'id':'a','speaker':'说话人1','start':0,'end':8,'text':'先确定目标，再验证结果。'}]
        for name,value in [('manifest.json',{'status':'review_pending','created_at':'2026-01-01','coverage_complete':True,'audio_duration':8,'speaker_report':{'count':1}}),('source.json',{'id':'synthetic','title':'合成示例','source_url':'https://example.com/fixture'}),('turns.raw.json',turns),('turns.corrected.json',turns),('review-state.json',{'reviewed_ids':[],'edits':[]})]:docs.write_json(job/name,value)
        receipt=self.root/'flow'/'request.json'
        docs.write_json(receipt,{'version':1,'mode':'transcribe','input':'https://example.com/video','output':self.config['output'],'job':str(job)})
        return job,receipt

    def test_finish_stops_at_each_agent_gate_then_verifies_exports(self):
        job,receipt=self.fixture()
        self.assertEqual(workflow.finish(receipt,self.config)['status'],'review_pending')
        edits=self.root/'edits.json';docs.write_json(edits,{'reviewed_ids':['a'],'edits':[]})
        result=workflow.finish(receipt,self.config,edits=edits)
        self.assertEqual(result['status'],'quality_pending')
        acceptance=self.root/'accept.json';docs.write_json(acceptance,{'snapshot_fingerprint':result['quality']['snapshot_fingerprint'],'accepted_issues':[]})
        self.assertEqual(workflow.finish(receipt,self.config,acceptance=acceptance)['status'],'summary_pending')
        summary=self.root/'summary.json';docs.write_json(summary,{'mode':'overview','summary':'说明先定目标，再验证结果。'})
        result=workflow.finish(receipt,self.config,summary=summary)
        self.assertEqual(result['status'],'complete');self.assertTrue(result['verified'])
        self.assertEqual(workflow.finish(receipt,self.config)['status'],'existing')
        Path(result['path']).write_text('tampered',encoding='utf-8')
        repaired=workflow.finish(receipt,self.config)
        self.assertTrue(repaired['verified']);self.assertNotEqual(repaired['path'],result['path'])

    def test_bad_edits_identify_payload_and_preserve_review(self):
        job,receipt=self.fixture();payload=self.root/'bad.json'
        docs.write_json(payload,{'reviewed_ids':['missing'],'edits':[]})
        result=workflow.finish(receipt,self.config,edits=payload)
        self.assertEqual(result['failed_stage'],'apply_edits')
        self.assertEqual(result['error_code'],'invalid_payload')
        self.assertEqual(result['failed_input'],str(payload))
        self.assertEqual(docs.read_json(job/'review-state.json')['reviewed_ids'],[])


if __name__=='__main__':unittest.main()
