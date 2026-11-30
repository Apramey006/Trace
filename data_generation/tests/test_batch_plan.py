import collections, unittest
from pathlib import Path
from prepare_batch import make_plan, validate
ROOT=Path(__file__).resolve().parents[1]
class BatchTests(unittest.TestCase):
    def test_plan(self):
        plan=make_plan(); self.assertEqual(plan,make_plan()); self.assertEqual(len(plan),200)
        self.assertEqual(len({s['episode_id'] for s in plan}),200)
        self.assertEqual(len({s['config']['seed'] for s in plan}),200)
        self.assertEqual(collections.Counter(s['kind'] for s in plan),{'normal':100,'deadlock':50,'vacuum_leak':50})
        self.assertEqual(collections.Counter(s['split'] for s in plan),{'train':70,'validation':65,'test':65})
        self.assertTrue(all(s['kind']=='normal' for s in plan if s['split']=='train'))
        self.assertFalse({s['config']['seed'] for s in plan}&{s['config']['seed'] for s in make_plan(True)})
        for s in plan:
            c=s['config']; self.assertTrue(1800<=c['duration_s']<=3600)
            for f in c['faults']:
                self.assertGreaterEqual(f['start_s'],300); self.assertGreaterEqual(c['duration_s']-f['start_s']-f['duration_s'],300)
    def test_existing_examples(self):
        for kind in ('normal','deadlock','vacuum_leak'):
            r=validate(ROOT/'examples'/kind,kind,strict=False)
            self.assertEqual(r['endpoint_records'],1)
        self.assertEqual(validate(ROOT/'examples/deadlock','deadlock',strict=False)['cycle_samples'],60)
        self.assertEqual(validate(ROOT/'examples/vacuum_leak','vacuum_leak',strict=False)['seal_failures'],16)
if __name__=='__main__': unittest.main()
