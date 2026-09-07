import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/flashlight'))
import calibration_budget as budget


class BudgetTests(unittest.TestCase):
    def test_expired_attempt_cannot_resume(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError,'deadline'):
                budget.check(dict(started_at=100),Path(directory),now=5500)

    def test_symlink_does_not_include_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            (root/'run').mkdir()
            (root/'baseline').write_bytes(b'x'*100000)
            before=budget.allocated_bytes(root/'run')
            (root/'run'/'link').symlink_to(root/'baseline')
            self.assertLess(budget.allocated_bytes(root/'run')-before,100000)

    def test_candidate_count_survives_invocation(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            data=dict(started_at=time.time(),candidate_count=3,jobs=[])
            budget.save(root/'budget.json',data)
            with patch.object(budget,'check'), self.assertRaisesRegex(RuntimeError,'candidate'):
                budget.run(root,'wall',[sys.executable,'-c','pass'],candidate=True)
            self.assertEqual(json.loads((root/'budget.json').read_text())['candidate_count'],3)

    def test_failed_validation_prevents_more_rendering(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            budget.save(root/'budget.json',dict(status='stopped_failed_validation'))
            with self.assertRaisesRegex(RuntimeError,'Validation gate failed'):
                budget.run(root,'wall',[sys.executable,'-c','pass'])

    def test_diagnostic_limits_are_enforced_from_ledger(self):
        limits=budget.effective_limits(dict(limits=dict(total_seconds=1800,total_bytes=2*budget.GIB)))
        self.assertEqual(limits['total_bytes'],2*budget.GIB)
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError,'deadline'):
                budget.check(dict(started_at=100,limits=dict(total_seconds=1800)),Path(directory),now=1900)

    def test_diagnostic_attempt_disallows_engine_stages(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            budget.save(root/'budget.json',dict(diagnostic_only=True))
            with self.assertRaisesRegex(RuntimeError,'Diagnostic authorization'):
                budget.run(root,'wall',[sys.executable,'-c','pass'])

    def test_ledger_cannot_weaken_free_space_floor(self):
        with self.assertRaisesRegex(ValueError,'relax'):
            budget.effective_limits(dict(limits=dict(free_floor_bytes=0)))

    def test_watchdog_terminates_and_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            budget.save(root/'budget.json',dict(started_at=time.time(),candidate_count=0,jobs=[]))
            with patch.object(budget,'check'), patch.dict(budget.STAGES,wall=.05):
                with self.assertRaisesRegex(RuntimeError,'deadline'):
                    budget.run(root,'wall',[sys.executable,'-c','import time; time.sleep(60)'])
            job=json.loads((root/'budget.json').read_text())['jobs'][0]
            self.assertEqual(job['status'],'stopped')
            self.assertLess(job['elapsed_seconds'],12)


if __name__=='__main__':
    unittest.main()
