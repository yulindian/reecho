"""First-use, resume diagnostics and customer-package contracts."""
import argparse
import importlib.util
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class ProductWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/'config.example.json').write_text(json.dumps({'runtime':'runtime','output':'outputs','anonymous_api':{'enabled':False}}),encoding='utf-8')
        (self.root/'VERSION').write_text('0.8.0\n',encoding='utf-8')

    def test_guide_is_read_only_and_shows_choices_before_first_task(self):
        import guide
        before=sorted(p.relative_to(self.root) for p in self.root.rglob('*'))
        result=guide.inspect(self.root)
        self.assertEqual(result['status'],'mode_required')
        self.assertEqual({x['mode'] for x in result['modes']},{'download','transcribe','both'})
        self.assertEqual(result['save_location']['status'],'output_choice_required')
        self.assertIn('英转中',str(result['examples']))
        self.assertEqual(before,sorted(p.relative_to(self.root) for p in self.root.rglob('*')))

    def test_status_dispatch_requires_real_agent_materials(self):
        import task_status
        receipt=self.root/'request.json'
        for status,material in [('review_pending','edits'),('quality_pending','acceptance'),('summary_pending','summary'),('translation_pending','translation')]:
            receipt.write_text(json.dumps({'job':str(self.root/'job'),'result':{'status':status}}),encoding='utf-8')
            before=receipt.read_bytes();result=task_status.inspect(receipt)
            self.assertTrue(result['dispatch']['requires_agent_judgment'])
            self.assertEqual(result['dispatch']['material'],material)
            self.assertIn('--'+material,result['dispatch']['submit_args'])
            self.assertEqual(before,receipt.read_bytes())

    def test_guide_reuses_confirmed_output_and_reports_selected_mode(self):
        import guide
        cfg={'runtime':'runtime','output':'chosen','onboarding':{'output_confirmed':True}}
        (self.root/'config.json').write_text(json.dumps(cfg),encoding='utf-8')
        result=guide.inspect(self.root,'download')
        self.assertEqual(result['save_location']['status'],'ready')
        self.assertFalse(result['needs_speech_models'])

    def test_status_is_read_only_and_checks_completed_files(self):
        import task_status
        out=self.root/'result.md';out.write_text('Synthetic',encoding='utf-8')
        import hashlib
        job=self.root/'job';job.mkdir()
        (job/'manifest.json').write_text(json.dumps({'export_artifacts':{'path':{'path':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest()}}}),encoding='utf-8')
        receipt=self.root/'request.json'
        receipt.write_text(json.dumps({'mode':'transcribe','job':str(job),'result':{'status':'complete','verified':True}}),encoding='utf-8')
        before=receipt.read_bytes()
        self.assertTrue(task_status.inspect(receipt)['artifacts_verified'])
        out.write_text('changed',encoding='utf-8')
        result=task_status.inspect(receipt)
        self.assertEqual(result['status'],'artifact_mismatch')
        self.assertEqual(result['next_command'][1],'finish')
        self.assertEqual(receipt.read_bytes(),before)

    def test_status_selects_recovery_for_failed_stage(self):
        import task_status
        receipt=self.root/'request.json'
        for stage,command in [('transcribe','resume'),('download','resume'),('translation','finish'),('finalize','finish')]:
            receipt.write_text(json.dumps({'result':{'status':'error','failed_stage':stage,'failed_script':'fixture.py','failed_input':'fixture'}}),encoding='utf-8')
            result=task_status.inspect(receipt)
            self.assertEqual(result['next_command'][1],command)
            self.assertEqual(result['failure']['failed_script'],'fixture.py')

    def test_completed_both_checks_video_as_well_as_transcript(self):
        import task_status,hashlib
        out=self.root/'result.md';out.write_text('Synthetic',encoding='utf-8')
        video=self.root/'video.mp4';video.write_bytes(b'original-video')
        job=self.root/'job';job.mkdir()
        (job/'manifest.json').write_text(json.dumps({'export_artifacts':{'path':{'path':str(out),'sha256':hashlib.sha256(out.read_bytes()).hexdigest()}}}),encoding='utf-8')
        receipt=self.root/'request.json'
        receipt.write_text(json.dumps({'mode':'both','job':str(job),'video_path':str(video),'video_sha256':hashlib.sha256(video.read_bytes()).hexdigest(),'result':{'status':'complete'}}),encoding='utf-8')
        self.assertTrue(task_status.inspect(receipt)['artifacts_verified'])
        video.write_bytes(b'changed')
        result=task_status.inspect(receipt)
        self.assertFalse(result['artifacts_verified'])
        self.assertEqual(result['status'],'artifact_mismatch')
        self.assertEqual(result['next_command'][1],'resume')

    def test_packager_uses_explicit_manifest_and_excludes_user_data(self):
        import package_skill,zipfile
        (self.root/'README.md').write_text('Example',encoding='utf-8')
        (self.root/'SKILL.md').write_text('metadata:\n  version: "0.8.0"\n',encoding='utf-8')
        (self.root/'config.json').write_text('private',encoding='utf-8')
        (self.root/'release-files.json').write_text(json.dumps(['VERSION','README.md','SKILL.md','config.example.json']),encoding='utf-8')
        result=package_skill.build(self.root,self.root/'dist')
        with zipfile.ZipFile(result['archive']) as z:
            names=z.namelist();self.assertNotIn('reecho/config.json',names)
            self.assertIn('reecho/PACKAGE-MANIFEST.json',names)
        self.assertTrue(result['verified'])

    def test_packager_rejects_path_traversal_and_personal_config(self):
        import package_skill
        for name in ('../private.txt','config.json','.local/private.txt','runtime/model.onnx'):
            (self.root/'release-files.json').write_text(json.dumps(['VERSION',name]),encoding='utf-8')
            with self.subTest(name=name),self.assertRaises(ValueError):package_skill.build(self.root,self.root/'dist')

    def test_setup_failure_has_exact_stage_and_input(self):
        spec=importlib.util.spec_from_file_location('product_setup',Path(__file__).with_name('setup.py'))
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        args=argparse.Namespace(runtime=None,output=None,download_only=True)
        with patch.object(module.shutil,'which',side_effect=lambda value:value), \
             patch.object(module.subprocess,'run',side_effect=subprocess.CalledProcessError(3,['uv'])):
            with self.assertRaises(ValueError) as raised:module.install(args,self.root)
        self.assertEqual(raised.exception.diagnostic['failed_stage'],'environment')
        self.assertEqual(raised.exception.diagnostic['failed_script'],'setup.py')

    def test_output_failure_identifies_output_check_not_source_download(self):
        import workflow
        cfg={'runtime':str(self.root/'runtime'),'output':str(self.root/'out'),'onboarding':{'output_confirmed':True}}
        with patch('workflow.cli.doctor',return_value={'status':'ready'}), \
             patch('workflow.preferences.check_writable',side_effect=PermissionError('not writable')):
            result=workflow.start('https://example.com/video','download',cfg)
        self.assertEqual(result['failed_stage'],'output_check')
        self.assertEqual(result['failed_script'],'preferences.py check_writable')
        self.assertEqual(result['failed_input'],cfg['output'])

    def test_parser_preference_is_persisted_without_other_changes(self):
        import preferences
        cfg={'runtime':'keep-runtime','output':'keep-output','custom':True,'anonymous_api':{'enabled':True,'platforms':['快手'],'endpoint':'https://example.com/parser'}}
        (self.root/'config.json').write_text(json.dumps(cfg),encoding='utf-8')
        preferences.set_parser(self.root,False)
        saved=json.loads((self.root/'config.json').read_text(encoding='utf-8'))
        cfg['anonymous_api']['enabled']=False
        self.assertEqual(saved,cfg)

    def test_minimal_synthetic_loop_has_seven_verified_artifacts(self):
        import smoke_test
        result=smoke_test.run(self.root/'smoke')
        self.assertEqual(result['status'],'passed',result)
        self.assertEqual(result['model_inference'],'mocked')
        self.assertEqual(len(result['artifacts']),7)
        self.assertTrue(all(item['verified'] for item in result['artifacts']))

    def test_packager_rejects_personal_paths_in_example_config(self):
        import package_skill
        (self.root/'README.md').write_text('Example',encoding='utf-8')
        (self.root/'SKILL.md').write_text('metadata:\n  version: "0.8.0"\n',encoding='utf-8')
        (self.root/'config.example.json').write_text(json.dumps({'runtime':str(self.root),'output':'outputs'}),encoding='utf-8')
        (self.root/'release-files.json').write_text(json.dumps(['VERSION','README.md','SKILL.md','config.example.json']),encoding='utf-8')
        with self.assertRaises(ValueError):package_skill.build(self.root,self.root/'dist')


if __name__=='__main__':unittest.main()
