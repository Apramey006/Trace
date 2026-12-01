import json
from pathlib import Path
import tempfile
import unittest
from pydantic import ValidationError
from trace_sim.config import Config, FaultSpec, load_config
from trace_sim.engine import Simulation, pressure_step
from trace_sim.schemas import MODELS
ROOT=Path(__file__).resolve().parents[1]
def read(root,source):
    return [json.loads(line) for line in (root/'obs'/f'{source}.jsonl').read_text().splitlines()]
class SimulatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(dir=ROOT); cls.paths={}; cls.sims={}
        for name in ['normal','deadlock','vacuum_leak','combined']:
            path=Path(cls.tmp.name)/name
            sim=Simulation(load_config(ROOT/'configs'/f'{name}.yaml'),path); sim.run()
            cls.paths[name]=path; cls.sims[name]=sim
    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()
    def test_schema_and_time_order(self):
        for root in self.paths.values():
            for source,model in MODELS.items():
                rows=read(root,source)
                for row in rows: model.model_validate(row)
                self.assertEqual([r['time_s'] for r in rows],sorted(r['time_s'] for r in rows))
    def test_baseline(self):
        sim=self.sims['normal']; self.assertFalse(sim.cycles)
        self.assertFalse(any(t.status=='FAILED' for t in sim.tasks.values()))
        self.assertGreater(sum(t.status=='COMPLETED' for t in sim.tasks.values()),10)
        self.assertEqual({r['outcome'] for r in read(self.paths['normal'],'GraspAttempt')},{'success'})
    def test_exclusivity(self):
        for sim in self.sims.values():
            held={}
            for _,event,key,robot in sim.res.history:
                if event=='grant': self.assertNotIn(key,held); held[key]=robot
                else: self.assertEqual(held.pop(key),robot)
            self.assertEqual(held,{k:v for k,v in sim.res.owner.items() if v})
            for resource in sim.res.resources.values(): self.assertLessEqual(len(resource.users),1)
    def test_deadlock_causality(self):
        sim=self.sims['deadlock']; self.assertGreater(len(sim.cycles),40)
        states={(r['time_s'],r['robot_id']):r for r in read(self.paths['deadlock'],'RobotState')}
        for sample in sim.cycles:
            cycle=sample['cycles'][0]; self.assertEqual(len(cycle),3)
            for rid in cycle:
                r=states[sample['time_s'],rid]; self.assertEqual(r['status'],'WAITING')
                self.assertEqual(r['velocity_mps'],[0,0]); self.assertIn(r['blocked_by'],cycle)
    def test_recovery(self):
        sim=self.sims['deadlock']; end=sim.truth[0]['actual_end_s']
        self.assertFalse(any(c['time_s']>end for c in sim.cycles))
        self.assertTrue(any(t.status=='COMPLETED' and t.created>end for t in sim.tasks.values()))
        self.assertTrue(all(r.pending is None for r in sim.agvs))
    def test_vacuum_causality_and_recovery(self):
        root=self.paths['vacuum_leak']; attempts=read(root,'GraspAttempt')
        failed=[a for a in attempts if a['outcome']=='seal_failed']; self.assertTrue(failed)
        sensors=read(root,'GripperSensorSample')
        for a in failed:
            samples=[s for s in sensors if s['attempt_id']==a['attempt_id']]
            self.assertTrue(samples); self.assertGreater(samples[-1]['pressure_kpa_abs'],45)
        self.assertTrue(any(a['time_s']>125 and a['outcome']=='success' for a in attempts))
    def test_pressure(self):
        p=101.3; leak=101.3
        for _ in range(50): p=pressure_step(p,.02,True,.1); leak=pressure_step(leak,8.02,True,.1)
        self.assertLess(p,45); self.assertGreater(leak,45)
        self.assertGreater(pressure_step(p,.02,False,.1),p)
    def test_references_and_leakage(self):
        for name,root in self.paths.items():
            vision={r['attempt_id'] for r in read(root,'VisionObservation')}
            for source in MODELS:
                for r in read(root,source):
                    if r['task_id']: self.assertIn(r['task_id'],self.sims[name].tasks)
                    if r.get('attempt_id'): self.assertIn(r['attempt_id'],vision)
                    for field in ['fault','fault_type','severity','leak','is_anomaly']: self.assertNotIn(field,r)
            text=''.join(p.read_text() for p in (root/'obs').glob('*.jsonl'))
            self.assertNotIn('vacuum_leak',text); self.assertNotIn('deadlock',text)
    def test_reproducible(self):
        path=Path(self.tmp.name)/'repeat'
        Simulation(load_config(ROOT/'configs'/'combined.yaml'),path).run()
        original=self.paths['combined']
        for p in original.rglob('*'):
            if p.is_file(): self.assertEqual(p.read_bytes(),(path/p.relative_to(original)).read_bytes())
    def test_network_independence(self):
        a=read(self.paths['normal'],'NetworkHealthSample'); b=read(self.paths['deadlock'],'NetworkHealthSample')
        keys=['robot_id','time_s','latency_ms','rssi_dbm','packet_loss_fraction']
        self.assertEqual([[r[k] for k in keys] for r in a],[[r[k] for k in keys] for r in b])
    def test_vision_independence(self):
        a=read(self.paths['normal'],'VisionObservation'); b=read(self.paths['vacuum_leak'],'VisionObservation')
        n=min(len(a),len(b)); self.assertEqual([r['confidence'] for r in a[:n]],[r['confidence'] for r in b[:n]])
    def test_invalid_config(self):
        with self.assertRaises(ValidationError): Config(duration_s=-1)
        with self.assertRaises(ValidationError):
            Config(faults=[FaultSpec(kind='deadlock',start_s=40,duration_s=60,targets=['agv_0'])])
        with self.assertRaises(ValidationError):
            Config(faults=[FaultSpec(kind='vacuum_leak',start_s=170,duration_s=20,targets=['picker_0'])])
    def test_timeout(self):
        c=load_config(ROOT/'configs'/'deadlock.yaml')
        c=Config.model_validate({**c.model_dump(),'task_timeout_s':15})
        sim=Simulation(c,Path(self.tmp.name)/'timeout'); sim.run()
        self.assertLess(len(sim.cycles),25)
    def test_variant_seed_multiple_pickers(self):
        sim=Simulation(Config(seed=9,picker_count=2,duration_s=35),Path(self.tmp.name)/'variant')
        result=sim.run(); self.assertGreater(result['completed'],5)
        self.assertEqual(result['records']['RobotState'],7*35)
    def test_overwrite_and_rerun_guards(self):
        with self.assertRaises(FileExistsError): Simulation(Config(),self.paths['normal'])
        with self.assertRaises(RuntimeError): self.sims['normal'].run()
if __name__=='__main__': unittest.main()
