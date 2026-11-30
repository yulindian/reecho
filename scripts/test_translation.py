"""English-to-Chinese delivery contracts using synthetic reviewed turns."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import documents as docs
import quality
import summaries
import workflow


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.job=self.root/'job';self.job.mkdir()
        self.turns=[{'id':'a','speaker':'Speaker 1','start':0,'end':3,'text':'Save 10 files.'},
                    {'id':'b','speaker':'Speaker 2','start':3,'end':6,'text':'Do not delete them.'}]
        self.cfg={'output':str(self.root/'out'),'runtime':str(self.root/'runtime')}
        for name,value in [('manifest.json',{'status':'review_pending','created_at':'2026-01-01','coverage_complete':True,'audio_duration':6,'asr_language':'en','speaker_report':{'count':2}}),
                           ('source.json',{'id':'fixture','title':'English example','source_url':'https://example.com/fixture'}),
                           ('turns.raw.json',self.turns),('turns.corrected.json',self.turns),
                           ('review-state.json',{'reviewed_ids':['a','b'],'edits':[]})]:docs.write_json(self.job/name,value)
        self.accept()
        summaries.save(self.job,{'mode':'overview','summary':'保存文件，并提醒不要删除。'})
        self.receipt=self.root/'flow/request.json'
        docs.write_json(self.receipt,{'mode':'transcribe','job':str(self.job),'input':'https://example.com/fixture','output':self.cfg['output']})
        self.payload={'source_language':'en','target_language':'zh','turns':[
            {'turn_id':'a','source_text':'Save 10 files.','text':'保存 10 个文件。'},
            {'turn_id':'b','source_text':'Do not delete them.','text':'不要删除它们。'}]}

    def accept(self):
        report=quality.check(self.job)
        quality.accept(self.job,{'snapshot_fingerprint':report['snapshot_fingerprint'],
                                'accepted_issues':[{'turn_id':t['turn_id'],'reason':'Synthetic fixture reviewed'} for t in report['issues']]})

    def translation_file(self,payload=None):
        path=self.root/'translated.json';docs.write_json(path,payload or self.payload);return path

    def test_english_stops_for_translation_then_exports_seven_verified_files(self):
        result=workflow.finish(self.receipt,self.cfg)
        self.assertEqual(result['status'],'translation_pending')
        result=workflow.finish(self.receipt,self.cfg,translation=self.translation_file())
        self.assertEqual(result['status'],'complete');self.assertTrue(result['verified'])
        self.assertIn('Save 10 files.',Path(result['path']).read_text(encoding='utf-8'))
        self.assertIn('保存 10 个文件。',Path(result['translation_path']).read_text(encoding='utf-8'))
        bilingual=Path(result['bilingual_path']).read_text(encoding='utf-8')
        self.assertIn('Save 10 files.',bilingual);self.assertIn('不要删除它们。',bilingual)
        self.assertIn('00:00:03,000 --> 00:00:06,000',Path(result['translation_subtitle']).read_text(encoding='utf-8'))
        self.assertEqual(len(docs.read_json(self.job/'manifest.json')['export_artifacts']),7)
        self.assertEqual(workflow.finish(self.receipt,self.cfg)['status'],'existing')

    def test_missing_duplicate_reordered_or_changed_source_is_rejected(self):
        import translations
        candidates=[]
        for turns in [self.payload['turns'][:1],self.payload['turns']*2,list(reversed(self.payload['turns']))]:
            candidates.append({**self.payload,'turns':turns})
        altered=copy.deepcopy(self.payload);altered['turns'][0]['source_text']='Save 20 files.';candidates.append(altered)
        altered=copy.deepcopy(self.payload);altered['turns'][0]['text']='保存 20 个文件。';candidates.append(altered)
        altered=copy.deepcopy(self.payload);altered['turns'][0]['text']=' ';candidates.append(altered)
        for payload in candidates:
            with self.subTest(payload=payload),self.assertRaises(ValueError):translations.save(self.job,payload)
        self.assertFalse((self.job/'translation.json').exists())

    def test_changed_source_invalidates_translation(self):
        import translations
        translations.save(self.job,self.payload)
        source=docs.read_json(self.job/'source.json');source['title']='Changed';docs.write_json(self.job/'source.json',source)
        with self.assertRaisesRegex(ValueError,'过期'):translations.load(self.job,required=True)

    def test_malformed_payload_reports_translation_stage(self):
        result=workflow.finish(self.receipt,self.cfg,translation=self.translation_file({'source_language':'en'}))
        self.assertEqual(result['failed_stage'],'translation');self.assertEqual(result['error_code'],'invalid_payload')

    def test_export_recovers_translation_after_interruption_and_rejects_changed_payload(self):
        import translations
        translations.save(self.job,self.payload)
        with patch('documents._recover_export',side_effect=[None,OSError('interrupted')]):
            with self.assertRaises(OSError):docs.finalize(self.job,self.cfg['output'],require_translation=True)
        changed=copy.deepcopy(self.payload);changed['turns'][0]['text']='请保存 10 个文件。'
        translations.save(self.job,changed)
        with self.assertRaisesRegex(ValueError,'译文'):docs.finalize(self.job,self.cfg['output'],require_translation=True)

    def test_translation_mode_can_be_disabled_and_chinese_is_not_auto_translated(self):
        import translations
        self.assertTrue(translations.required(self.job,'auto'))
        self.assertFalse(translations.required(self.job,'off'))
        self.assertFalse(translations.english_text('这是一个关于 AI 的中文说明。'))
        self.assertFalse(translations.english_text('これは日本語です。'))
        self.assertFalse(translations.english_text('이것은 한국어입니다.'))
        self.assertTrue(translations.english_text('This is an English tutorial.'))
        state=docs.read_json(self.receipt);state['translate_to']='off';docs.write_json(self.receipt,state)
        result=workflow.finish(self.receipt,self.cfg)
        self.assertEqual(result['status'],'complete');self.assertNotIn('translation_path',result)

    def test_off_omits_previously_saved_translation_without_deleting_it(self):
        import translations
        translations.save(self.job,self.payload)
        state=docs.read_json(self.receipt);state['translate_to']='off';docs.write_json(self.receipt,state)
        result=workflow.finish(self.receipt,self.cfg)
        self.assertEqual(result['status'],'complete');self.assertNotIn('translation_path',result)
        self.assertTrue((self.job/'translation.json').is_file())

    def test_changed_translated_artifact_is_republished_and_reverified(self):
        result=workflow.finish(self.receipt,self.cfg,translation=self.translation_file())
        Path(result['translation_path']).write_text('tampered',encoding='utf-8')
        repaired=workflow.finish(self.receipt,self.cfg)
        self.assertTrue(repaired['verified']);self.assertNotEqual(repaired['translation_path'],result['translation_path'])
        self.assertIn('保存 10 个文件。',Path(repaired['translation_path']).read_text(encoding='utf-8'))

    def test_unchanged_translation_export_recovers_after_interruption(self):
        import translations
        translations.save(self.job,self.payload)
        with patch('documents._recover_export',side_effect=[None,OSError('interrupted')]):
            with self.assertRaises(OSError):docs.finalize(self.job,self.cfg['output'],require_translation=True)
        result=docs.finalize(self.job,self.cfg['output'],require_translation=True)
        self.assertTrue(result['verified']);self.assertEqual(result['status'],'existing')
        self.assertFalse((self.job/'export-transaction.json').exists())

    def test_unreviewed_source_cannot_be_translated(self):
        import translations
        docs.write_json(self.job/'review-state.json',{'reviewed_ids':[],'edits':[]})
        with self.assertRaises(ValueError):translations.save(self.job,self.payload)

    def test_cli_apply_translation_and_finalize(self):
        import subprocess,sys,json
        entry=Path(workflow.__file__).with_name('transcribe.py')
        path=self.translation_file()
        result=subprocess.run([sys.executable,'-X','utf8',str(entry),'apply-translation',str(self.job),'--input',str(path)],capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stderr);self.assertEqual(json.loads(result.stdout)['status'],'translation_saved')
        result=subprocess.run([sys.executable,'-X','utf8',str(entry),'finalize',str(self.job),'--output',self.cfg['output'],'--require-summary','--require-translation'],capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(result.returncode,0,result.stderr);self.assertTrue(json.loads(result.stdout)['verified'])


if __name__=='__main__':unittest.main()
