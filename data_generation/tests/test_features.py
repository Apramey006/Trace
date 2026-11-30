import json
from pathlib import Path
import shutil
import tempfile
import unittest
from build_features import build
from trace_sim.config import Config
from trace_sim.engine import Simulation

class FeatureTests(unittest.TestCase):
    def test_obs_only_without_truth(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            root=Path(tmp)
            Simulation(Config(duration_s=90),root/'episode').run()
            shutil.copytree(root/'episode'/'obs',root/'only_obs')
            result=build(root/'only_obs',root/'features')
            self.assertEqual(result,{'fleet_windows':3,'picker_windows':3})
            for p in (root/'features').glob('*.csv'):
                self.assertNotIn('fault',p.read_text())
    def test_invalid_window(self):
        with self.assertRaises(ValueError): build(Path('.'),Path('unused'),window=0)

    def test_batch_compression_preserves_features(self):
        from prepare_batch import compress
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            Simulation(Config(duration_s=90), root/'episode').run()
            # Copy only observations: features must never depend on truth/config.
            shutil.copytree(root/'episode'/'obs', root/'observations')
            expected = build(root/'observations', root/'plain_features')
            compress(root/'episode')
            self.assertFalse(list((root/'episode'/'obs').glob('*.jsonl')))
            shutil.rmtree(root/'observations')
            shutil.copytree(root/'episode'/'obs', root/'observations')
            self.assertEqual(build(root/'observations', root/'gzip_features'), expected)
            for name in ('fleet.csv', 'picker.csv'):
                self.assertEqual((root/'plain_features'/name).read_bytes(),
                                 (root/'gzip_features'/name).read_bytes())
            # Explicit feature contract excludes route length, shape and identity.
            import csv
            fleet_columns = ['window_start_s', 'window_end_s', 'waiting_fraction',
                             'max_wait_s', 'blocked_samples', 'transport_completions']
            picker_columns = ['window_start_s', 'window_end_s', 'picker_id',
                              'attempt_count', 'success_rate', 'retry_count',
                              'seal_failure_fraction', 'mean_pressure_kpa_abs',
                              'max_slip', 'mean_vision_confidence']
            for name, columns in [('fleet.csv', fleet_columns), ('picker.csv', picker_columns)]:
                with (root/'gzip_features'/name).open() as stream:
                    self.assertEqual(csv.DictReader(stream).fieldnames, columns)

    def test_plain_log_takes_precedence(self):
        from build_features import load
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'RobotState.jsonl').write_text('{"time_s": 0}\n')
            (root/'RobotState.jsonl.gz').write_bytes(b'invalid stale gzip')
            self.assertEqual(load(root, 'RobotState'), [{'time_s': 0}])

    def test_empty_compressed_event_stream(self):
        import gzip
        from build_features import load
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with gzip.open(root/'GraspAttempt.jsonl.gz', 'wt'):
                pass
            self.assertEqual(load(root, 'GraspAttempt'), [])
