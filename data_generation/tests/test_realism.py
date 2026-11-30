"""Tests for the revised realism profile and batch coverage contract."""
import unittest
from prepare_batch import make_plan, batch_realism
from trace_sim.realism import effective_leak, leak_strength, ramp_fraction

class RealismTests(unittest.TestCase):
    def test_ramp_is_smooth_and_bounded(self):
        p=(100.,200.,.8)
        self.assertEqual(effective_leak(100,p),.02)
        self.assertEqual(effective_leak(200,p),.02)
        rising=[ramp_fraction(t,100,200) for t in range(100,116)]
        falling=[ramp_fraction(t,100,200) for t in range(185,201)]
        self.assertEqual(rising,sorted(rising)); self.assertEqual(falling,sorted(falling,reverse=True))
        self.assertAlmostEqual(rising[7],falling[8])
        self.assertEqual(ramp_fraction(150,100,200),1.)

    def test_low_leak_straddles_seal_threshold(self):
        # Steady-state absolute pressure under the simulator pump.
        def pressure(rate): return (2*25+rate*101.3)/(2+rate)
        p=(0.,100.,.2)
        self.assertLess(pressure(effective_leak(50,p,-.32)),45.)
        self.assertGreater(pressure(effective_leak(50,p,.32)),45.)
        self.assertGreater(pressure(effective_leak(50,(0.,100.,1))),pressure(effective_leak(50,p)))
        self.assertGreater(pressure(effective_leak(50,None,benign_excess=1.2)),45.)
        values=[leak_strength(i/10) for i in range(2,11)]
        self.assertEqual(values,sorted(values)); self.assertEqual(len(set(values)),9)

    def test_severity_coverage_and_pilot(self):
        full=make_plan(); pilot=make_plan(True)
        self.assertEqual(len(pilot),6)
        self.assertEqual(sorted(s['config']['faults'][0]['severity'] for s in pilot if s['kind']=='vacuum_leak'),[.2,.9])
        for split in ('validation','test'):
            values=sorted(s['config']['faults'][0]['severity'] for s in full if s['kind']=='vacuum_leak' and s['split']==split)
            self.assertEqual(len(values),25); self.assertEqual(values[0],.2); self.assertEqual(values[-1],1.)
            self.assertEqual(len(set(values)),25)
        self.assertTrue(all(s['config']['realistic_operation'] for s in full+pilot))

    def test_batch_coverage_summary(self):
        base=dict(attempts=100,failures=2,failure_rate=.02)
        normal=dict(kind='normal',baseline_grasps=base,max_agv_wait_s=40,benign_stall_events=2,
            task_failure_reasons={'task_timeout':1,'grasp_attempts_exhausted':1})
        dead=dict(kind='deadlock',baseline_grasps=base)
        def leak(severity,fail,pressure):
            return dict(kind='vacuum_leak',severity=severity,plateau_grasps=dict(attempts=10,failures=fail),
                pressure_plateau=dict(median_min_kpa=pressure,intermediate_attempts=10))
        r=batch_realism(dict(a=normal,b=dead,c=leak(.2,3,42),d=leak(1,10,70)),False)
        self.assertTrue(all(r['checks'].values()))
        normal['task_failure_reasons'].pop('task_timeout')
        self.assertFalse(batch_realism(dict(a=normal,b=dead,c=leak(.2,3,42),d=leak(1,10,70)),False)['checks']['normal_has_task_timeout'])
