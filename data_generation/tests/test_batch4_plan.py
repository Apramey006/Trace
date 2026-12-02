"""Dependency-light plan tests plus real simulator acceptance smoke tests."""
import collections
import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
from prepare_batch import make_plan, validate
from trace_sim.config import Config
from trace_sim.realism import transient_cycle_schedule

class Batch4PlanTests(unittest.TestCase):
    def test_new_split_mild_coverage_and_seed_namespace(self):
        plan=make_plan(revision=4)
        self.assertEqual(plan,make_plan(revision=4))
        self.assertEqual(len(plan),300)
        self.assertEqual(collections.Counter(s['split'] for s in plan),{'train':120,'validation':90,'test':90})
        self.assertEqual(collections.Counter(s['kind'] for s in plan),{'normal':150,'deadlock':50,'vacuum_leak':100})
        self.assertEqual(len({s['config']['seed'] for s in plan}),300)
        self.assertFalse({s['config']['seed'] for s in plan}&{s['config']['seed'] for s in make_plan()})
        self.assertFalse({s['config']['seed'] for s in plan}&{s['config']['seed'] for s in make_plan(pilot=True,revision=4)})
        for split in ('validation','test'):
            leaks=[s['config']['faults'][0]['severity'] for s in plan if s['split']==split and s['kind']=='vacuum_leak']
            self.assertEqual(len(leaks),50)
            self.assertEqual(sum(x<=.4 for x in leaks),32)
            self.assertIn(1.,leaks)
        self.assertTrue(all(s['kind']=='normal' for s in plan if s['split']=='train'))
        self.assertGreater(sum(s['config']['duration_s'] for s in plan if s['split']=='train')/3600,70)

    def test_schedules_cover_every_episode_and_stay_clear_of_deadlocks(self):
        sizes=set(); durations=set()
        for s in make_plan(revision=4)+make_plan(pilot=True,revision=4):
            cfg=Config.model_validate(s['config'])
            rng=np.random.default_rng(np.random.SeedSequence(cfg.seed).spawn(2+5*(cfg.agv_count+cfg.picker_count)+1)[-1])
            schedule=transient_cycle_schedule(cfg,rng)
            self.assertTrue(schedule)
            self.assertTrue(1<=len(schedule)/(cfg.duration_s/3600)<=3)
            for t,d,n in schedule:
                sizes.add(n); durations.add(d)
                self.assertTrue(2<=d<=25 and 2<=n<=4)
                self.assertLess(t+150+d,cfg.duration_s)
                for fault in cfg.faults:
                    if fault.kind=='deadlock':
                        self.assertTrue(t+150+d<fault.start_s or t>fault.start_s+fault.duration_s+350)
        self.assertEqual(sizes,{2,3,4}); self.assertEqual(durations,set(range(2,26)))

class Batch4SimulationTests(unittest.TestCase):
    def test_real_observation_cycles_and_fault_separation(self):
        from trace_sim.engine import Simulation
        plan=make_plan(pilot=True,revision=4)
        with tempfile.TemporaryDirectory() as temp:
            for kind in ('normal','deadlock','vacuum_leak'):
                spec=next(s for s in plan if s['kind']==kind)
                root=Path(temp)/kind
                sim=Simulation(Config.model_validate(spec['config']),root); sim.run()
                report=validate(root,kind)
                self.assertGreater(report['transient_cycle_seconds'],0)
                self.assertNotIn('cycle_samples',json.loads((root/'manifest.json').read_text())['summary'])
                self.assertEqual(len(json.loads((root/'truth/faults.json').read_text())),int(kind!='normal'))
                self.assertFalse(sim.paused)
                for resource in sim.res.resources.values(): self.assertLessEqual(len(resource.users),1)
                if kind=='deadlock': self.assertGreater(report['cycle_samples'],0)
