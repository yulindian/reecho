import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import verify_skill as v

class VerificationTests(unittest.TestCase):
    def test_smoke_failure_stops_before_regression_and_package(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(v,'execute',return_value={'status':'failed','failed_stage':'smoke'}) as call:
            result=v.run(folder,True)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(call.call_count,1)
        self.assertEqual(call.call_args.args[0],'smoke')
    def test_fixed_order(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(v,'execute',return_value={'status':'passed'}) as call:
            result=v.run(folder,True)
        self.assertEqual(result['status'],'passed')
        self.assertEqual([x.args[0] for x in call.call_args_list],['smoke','regression','stress','package'])
    def test_nonzero_exit_reports_failed_input_and_log(self):
        import sys
        with tempfile.TemporaryDirectory() as folder:
            result=v.execute('probe',[sys.executable,'-X','utf8','-c','raise SystemExit(3)'],Path(folder))
            self.assertEqual(result['status'],'failed')
            self.assertTrue(Path(result['log']).exists())
            self.assertIn('3',result['message'])
