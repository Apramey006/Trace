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
