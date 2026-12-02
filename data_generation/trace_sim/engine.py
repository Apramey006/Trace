import hashlib
import importlib.metadata
import json
from pathlib import Path
import networkx as nx
import numpy as np
import simpy
from .world import build_world
from .state import Robot, Task
from .writer import Writer
from .reservations import Reservations
from .realism import effective_leak


def pressure_step(p, leak, pump, dt):
    """Exact first-order pressure update, absolute kPa; ambient 101.3 kPa."""
    target, rate = (25., 2.) if pump else (101.3, 4.)
    equilibrium=(rate*target+leak*101.3)/(rate+leak)
    return equilibrium+(p-equilibrium)*np.exp(-(rate+leak)*dt)

class Simulation:
    def __init__(self, config, output):
        self.config=config; self.env=simpy.Environment(); self.world=build_world(config.agv_count)
        self.agvs=[Robot(f'agv_{i}','agv',f'home_{i}') for i in range(config.agv_count)]
        self.pickers=[Robot(f'picker_{i}','picker',f'picker_station_{i}') for i in range(config.picker_count)]
        self.robots={r.id:r for r in self.agvs+self.pickers}
        keys=['scheduler','dispatch']+[f'{kind}:{r.id}' for r in self.robots.values()
                               for kind in ('motion','vision','sensor','network')]
        # Append independent streams so existing network/vision draws stay unchanged.
        keys += [f'benign:{r.id}' for r in self.robots.values()]
        if config.batch4_confounders: keys += ['transient_cycles']
        self.leak_profiles={}; self.attempt_variation={}; self.benign_leak={}
        self.rng={k:np.random.default_rng(s) for k,s in zip(keys,np.random.SeedSequence(config.seed).spawn(len(keys)))}
        self.writer=Writer(output,config); self.res=Reservations(self)
        self.tasks={}; self.next_task=0; self.paused=set(); self.truth=[]; self.cycles=[]; self.confounders=[]; self.contention={}
        self.last_block={}; self.warned=set(); self.net={r.id:(15.,-55.) for r in self.robots.values()}
        self.queues={r.id:simpy.Store(self.env) for r in self.robots.values()}
        self.pending_jobs=[]; self._ran=False

    def emit(self, source, robot, **fields):
        self.writer.emit(source,self.env.now,robot.id,task_id=robot.task.id if robot.task else None,**fields)

    def route_id(self, robot):
        return 'route_'+(robot.task.id if robot.task else robot.id)

    def task_event(self, task, event, reason=None):
        self.writer.emit('WarehouseTaskEvent',self.env.now,task.robot_id,task_id=task.id,
                         event=event,task_type=task.kind,age_s=self.env.now-task.created,reason=reason)

    def new_task(self, robot, route=None, created=None):
        task=Task(f'task_{self.next_task:06d}','transport' if robot.kind=='agv' else 'pick',
                  robot.id,self.env.now if created is None else created,route or [])
        self.next_task+=1; self.tasks[task.id]=task
        self.task_event(task,'created'); self.task_event(task,'assigned')
        self.queues[robot.id].put(task)
        return task

    def scheduler(self):
        """Poisson arrivals, available-robot assignment, dedicated transport lanes."""
        rng=self.rng['scheduler']; next_arrival=0.
        while True:
            if self.env.now >= next_arrival:
                self.pending_jobs.append((self.env.now,'agv' if rng.random()<.7 else 'picker'))
                next_arrival=self.env.now+float(rng.exponential(self.config.task_mean_interval_s))
            for created,kind in list(self.pending_jobs):
                available=[r for r in self.robots.values() if r.kind==kind and r.status=='IDLE'
                           and r.task is None and r.id not in self.paused and not self.queues[r.id].items]
                if not available: continue
                robot=available[int(self.rng['dispatch'].integers(len(available)))]; route=None
                if kind=='agv':
                    i=robot.id.split('_')[1]
                    route=nx.shortest_path(self.world,robot.node,f'shelf_{i}',weight='length')
                    route+=nx.shortest_path(self.world,f'shelf_{i}',f'home_{i}',weight='length')[1:]
                self.new_task(robot,route,created); self.pending_jobs.remove((created,kind))
            yield self.env.timeout(.25)

    def start(self, robot, task):
        robot.task=task; task.status='RUNNING'; task.started=self.env.now
        self.task_event(task,'started')

    def finish(self, robot, status, reason=None):
        task=robot.task
        if task:
            task.status=status; task.finished=self.env.now
            self.task_event(task,status.lower(),reason)
        robot.task=None; robot.status='IDLE'; robot.load=0
        robot.route=[]; robot.waiting_since=None

    def agv_worker(self, robot):
        yield self.env.process(self.res.acquire(robot,f'node:{robot.node}'))
        robot.status='IDLE'
        while True:
            task=yield self.queues[robot.id].get()
            self.start(robot,task); robot.route=list(task.route); robot.load=5.
            segments=[self.world[a][b]['segment_id'] for a,b in zip(task.route,task.route[1:])]
            self.emit('FleetRoutePlan',robot,event='planned',route_id=self.route_id(robot),segments=segments)
            robot.process=self.env.process(self.drive(robot,task))
            yield robot.process
            robot.process=None

    def drive(self, robot, task):
        rng=self.rng['motion:'+robot.id]
        try:
            # Local dispatch/clearance delay at home; does not create a wait-for
            # edge. Only ordinary transport routes, not injected cycle routes.
            if self.config.realistic_operation and len(task.route)>2 and robot.node.startswith('home_'):
                benign_rng=self.rng['benign:'+robot.id]; draw=benign_rng.random()
                harder=self.config.batch4_confounders
                if draw < (.085 if harder else .036):
                    timeout=draw < (.012 if harder else .006)
                    if timeout:
                        # A subset of jobs have a shorter ordinary service deadline.
                        task.timeout_s=min(self.config.task_timeout_s,float(benign_rng.uniform(65.,115.) if harder else benign_rng.uniform(45.,75.)))
                        delay=task.timeout_s+5.
                    else:
                        delay=float(benign_rng.uniform(32.,105.) if harder else benign_rng.uniform(32.,65.))
                    begin=self.env.now; robot.status='WAITING'; robot.waiting_since=begin
                    try:
                        yield self.env.timeout(delay)
                    finally:
                        self.confounders.append(dict(type='dispatch_clearance_delay',t0=begin,
                            duration=self.env.now-begin,target=robot.id))
                        robot.waiting_since=None
            for origin,destination in zip(task.route,task.route[1:]):
                edge=self.world[origin][destination]; segment=edge['segment_id']
                # A shared workzone permit creates benign baseline contention.
                shared_zone=origin.startswith('junction_')
                if shared_zone: yield from self.res.acquire(robot,'workzone_permit')
                # Hold origin while acquiring the segment and destination.
                yield from self.res.acquire(robot,segment)
                yield from self.res.acquire(robot,'node:'+destination)
                robot.status='MOVING'; robot.segment=segment
                robot.origin=origin; robot.destination=destination; robot.move_start=self.env.now
                robot.move_end=self.env.now+edge['length']/edge['speed_limit']*max(1.,float(rng.lognormal(0,.03)))
                yield self.env.timeout(robot.move_end-self.env.now)
                robot.node=destination
                self.res.release(robot,'node:'+origin); self.res.release(robot,segment)
                if shared_zone: self.res.release(robot,'workzone_permit')
                robot.segment=None; robot.origin=None; robot.destination=None
            self.finish(robot,'COMPLETED')
        except simpy.Interrupt as interrupt:
            self.res.release_except_node(robot)
            self.finish(robot,'CANCELLED' if interrupt.cause=='route_replanned' else 'FAILED',str(interrupt.cause))

    def picker_worker(self, robot):
        vision_rng=self.rng['vision:'+robot.id]
        benign_rng=self.rng['benign:'+robot.id]
        # Randomized renewal process in task count, not a fixed timestamp.
        # Mean spacing ~190 tasks gives ~1.6% failed attempts in clusters;
        # independent one-off imperfect seals add ~0.6%.
        until_difficult=int(benign_rng.integers(1,176)) if self.config.realistic_operation else 0
        harder=self.config.batch4_confounders
        if harder: until_difficult=int(benign_rng.integers(1,81))
        while True:
            task=yield self.queues[robot.id].get()
            self.start(robot,task); success=False; burst_length=0; burst_entry=None
            difficult=False
            if self.config.realistic_operation:
                until_difficult-=1
                difficult=until_difficult==0
                if difficult:
                    until_difficult=int(benign_rng.integers(55,96) if harder else benign_rng.integers(150,231))
                    if harder: burst_length=int(benign_rng.integers(2,4))
            for attempt in range(1,4):
                started=self.env.now; robot.attempt_id=f'{task.id}_attempt_{attempt}'
                object_id=f'object_{task.id}'; robot.status='DETECT'
                confidence=float(np.clip(vision_rng.normal(.95,.025),.5,1))
                if vision_rng.random()<.035:
                    confidence=max(.5,confidence-.20)
                    self.confounders.append(dict(type='low_confidence_detection',t0=self.env.now,duration=.3,target=robot.id))
                self.emit('VisionObservation',robot,attempt_id=robot.attempt_id,object_id=object_id,
                          confidence=confidence,position_m=(.1,.2,.3))
                yield self.env.timeout(.3)
                robot.status='APPROACH'; yield self.env.timeout(.4)
                robot.status='SEAL'; robot.pump=True; seal_deadline=self.env.now+2.
                benign_start=self.env.now
                if self.config.realistic_operation:
                    imperfect=(attempt<=burst_length or benign_rng.random()<.02) if harder else (difficult or benign_rng.random()<.006)
                    self.attempt_variation[robot.id]=float(benign_rng.uniform(-.32,.32))
                    self.benign_leak[robot.id]=float(benign_rng.uniform(1.2,2.5)) if imperfect else 0.
                else: imperfect=False
                while self.env.now < seal_deadline and robot.pressure>45:
                    yield self.env.timeout(.1)
                outcome='seal_failed'
                if robot.pressure<=45:
                    robot.status='LIFT'; robot.load=1.; outcome='success'
                    for _ in range(10):
                        yield self.env.timeout(.1)
                        if robot.pressure>45: outcome='slip'
                    robot.status='VERIFY'; yield self.env.timeout(.3)
                    if robot.pressure>45: outcome='slip'
                    if outcome=='success':
                        robot.status='PLACE'; yield self.env.timeout(.5)
                self.emit('GraspAttempt',robot,attempt_id=robot.attempt_id,object_id=object_id,
                          attempt_number=attempt,outcome=outcome,duration_s=self.env.now-started,
                          vision_confidence=confidence)
                if imperfect:
                    if harder and attempt<=burst_length:
                        if burst_entry is None:
                            burst_entry=dict(type='imperfect_seal',t0=benign_start,duration=0.,target=robot.id,
                                attempt_count=0,attempt_ids=[],outcomes=[])
                            self.confounders.append(burst_entry)
                        burst_entry['duration']=self.env.now-burst_entry['t0']
                        burst_entry['attempt_ids'].append(robot.attempt_id)
                        burst_entry['outcomes'].append(outcome)
                        burst_entry['attempt_count']+=1
                    else:
                        entry=dict(type='imperfect_seal',t0=benign_start,duration=self.env.now-benign_start,target=robot.id)
                        if harder: entry.update(attempt_count=1,attempt_ids=[robot.attempt_id],outcomes=[outcome])
                        self.confounders.append(entry)
                self.benign_leak.pop(robot.id,None); self.attempt_variation.pop(robot.id,None)
                robot.pump=False; robot.load=0; robot.attempt_id=None
                if outcome=='success': success=True; break
                robot.status='RETRY'; yield self.env.timeout(.8)
            self.finish(robot,'COMPLETED' if success else 'FAILED',None if success else 'grasp_attempts_exhausted')

    def gripper(self, robot):
        rng=self.rng['sensor:'+robot.id]; tick=0
        while True:
            leak,pump=robot.leak,robot.pump
            if self.config.realistic_operation:
                leak=effective_leak(self.env.now,self.leak_profiles.get(robot.id),
                    self.attempt_variation.get(robot.id,0.),self.benign_leak.get(robot.id,0.))
            yield self.env.timeout(.1); tick+=1
            robot.pressure=float(pressure_step(robot.pressure,leak,pump,.1))
            robot.slip=float(np.clip((robot.pressure-45)/56.3,0,1)) if robot.status in ('LIFT','VERIFY') else 0.
            robot.force=robot.load*9.81; robot.torque=robot.force*.02
            if robot.attempt_id or tick%10==0:
                self.emit('GripperSensorSample',robot,attempt_id=robot.attempt_id,
                    pressure_kpa_abs=float(np.clip(robot.pressure+rng.normal(0,.15),0,101.3)),
                    seal=bool(robot.pump and robot.pressure<=45),force_n=max(0.,robot.force+float(rng.normal(0,.03))),
                    torque_nm=robot.torque,slip=robot.slip)

    def motion(self, robot):
        if robot.kind=='picker': return (8.,0.),(0.,0.)
        if robot.segment:
            a=np.array(self.world.nodes[robot.origin]['pos'],dtype=float)
            b=np.array(self.world.nodes[robot.destination]['pos'],dtype=float)
            duration=robot.move_end-robot.move_start
            fraction=np.clip((self.env.now-robot.move_start)/duration,0,1)
            return tuple(a+(b-a)*fraction),tuple((b-a)/duration)
        return self.world.nodes[robot.node]['pos'],(0.,0.)

    def sampler(self):
        while True:
            for robot in self.robots.values():
                pos,velocity=self.motion(robot); blocked=self.res.blocked_by(robot)
                wait=self.env.now-robot.waiting_since if robot.waiting_since is not None else 0.
                self.emit('RobotState',robot,robot_type=robot.kind,status=robot.status,node=robot.node,
                          position_m=pos,velocity_mps=velocity,route=robot.route,segment_id=robot.segment,
                          blocked_by=blocked,wait_s=wait,load_kg=robot.load)
                rng=self.rng['network:'+robot.id]; latency,rssi=self.net[robot.id]
                latency=max(1.,15+.8*(latency-15)+float(rng.normal(0,1)))
                rssi=-55+.9*(rssi+55)+float(rng.normal(0,.7)); self.net[robot.id]=(latency,rssi)
                dip=rng.random()<.02
                if dip: self.confounders.append(dict(type='network_dip',t0=self.env.now,duration=1.,target=robot.id))
                self.emit('NetworkHealthSample',robot,latency_ms=latency+(40 if dip else 0),
                    rssi_dbm=rssi-(12 if dip else 0),packet_loss_fraction=.08 if dip else 0.,connected=True)
                if robot.kind=='agv':
                    # Only shared workzone contention is classified as benign; not injected circular waits.
                    benign=bool(blocked and robot.pending and robot.pending[0]=='workzone_permit')
                    if benign and robot.id not in self.contention: self.contention[robot.id]=self.env.now
                    if not benign and robot.id in self.contention:
                        begin=self.contention.pop(robot.id)
                        self.confounders.append(dict(type='transient_congestion',t0=begin,duration=self.env.now-begin,target=robot.id))
                    if blocked!=self.last_block.get(robot.id) and robot.pending:
                        self.res.log(robot,'blocking',robot.pending[0],blocked)
                    self.last_block[robot.id]=blocked
                    if wait>=self.config.stall_threshold_s and robot.id not in self.warned:
                        self.emit('SafetyControllerEvent',robot,event='stall',zone=robot.node,action='warning')
                        self.warned.add(robot.id)
                    elif wait==0 and robot.id in self.warned:
                        self.emit('SafetyControllerEvent',robot,event='stall_cleared',zone=robot.node,action='clear')
                        self.warned.remove(robot.id)
                    if robot.task and wait and int(self.env.now)%5==0:
                        self.task_event(robot.task,'delayed','resource_wait')
                    if (robot.task and robot.process and robot.process.is_alive and robot.status=='WAITING'
                        and self.env.now-robot.task.started>=(robot.task.timeout_s or self.config.task_timeout_s)):
                        robot.process.interrupt('task_timeout')
            cycles=self.res.cycles()
            if cycles: self.cycles.append(dict(time_s=self.env.now,cycles=cycles))
            yield self.env.timeout(1.)

    def transient_cycles(self):
        """Ordinary short reservation leases expire and replan cyclic requests.

        Reserve a randomly chosen set of idle-at-home AGVs for the traffic
        scenario. The same acquire/blocked_by code as a persistent deadlock
        generates observations. The expiry is automatic, not an operator action.
        """
        from .realism import transient_cycle_schedule
        rng=self.rng['transient_cycles']
        for scheduled, hold, size in transient_cycle_schedule(self.config, rng):
            if scheduled>self.env.now: yield self.env.timeout(scheduled-self.env.now)
            # Do not borrow AGVs already reserved by the persistent fault process.
            available=[r.id for r in self.agvs if r.id not in self.paused]
            if len(available)<size: continue
            targets=list(rng.choice(available,size=size,replace=False))
            targets=[str(t) for t in targets]
            self.paused.update(targets)
            try:
                deadline=min(self.env.now+150,self.config.duration_s-hold-30)
                while any(self.robots[t].task or self.queues[t].items or
                          not self.robots[t].node.startswith('home_') for t in targets):
                    if self.env.now>=deadline: break
                    yield self.env.timeout(.1)
                else:
                    # At home, every target owns its origin and requests the next
                    # occupied node through the ordinary reservation machinery.
                    for i,t in enumerate(targets):
                        self.new_task(self.robots[t],[self.robots[t].node,self.robots[targets[(i+1)%size]].node])
                    begin_wait=self.env.now
                    while sorted(targets) not in self.res.cycles():
                        if self.env.now-begin_wait>2: raise RuntimeError('Transient reservation cycle did not form')
                        yield self.env.timeout(.01)
                    begin=self.env.now
                    yield self.env.timeout(hold)
                    for t in targets:
                        r=self.robots[t]
                        if not (r.process and r.process.is_alive and r.status=='WAITING'):
                            raise RuntimeError('Transient cycle broke before lease expiry')
                        r.process.interrupt('route_replanned')
                    # Drain the interrupts before declaring the automatic recovery.
                    yield self.env.timeout(0)
                    if sorted(targets) in self.res.cycles():
                        raise RuntimeError('Transient reservation cycle failed to clear')
                    self.confounders.append(dict(type='transient_cycle',t0=begin,
                        duration=self.env.now-begin,target=targets[0],agvs=sorted(targets)))
            finally:
                self.paused.difference_update(targets)

    def fault(self, spec):
        yield self.env.timeout(spec.start_s)
        entry=dict(kind=spec.kind,requested_start_s=spec.start_s,duration_s=spec.duration_s,
                   severity=spec.severity,targets=spec.targets)
        self.truth.append(entry)
        if spec.kind=='vacuum_leak':
            entry['actual_start_s']=self.env.now
            for target in spec.targets:
                if self.config.realistic_operation:
                    self.leak_profiles[target]=(self.env.now,self.env.now+spec.duration_s,spec.severity)
                else: self.robots[target].leak=.02+8*spec.severity
            yield self.env.timeout(spec.duration_s)
            for target in spec.targets:
                self.leak_profiles.pop(target,None)
                self.robots[target].leak=.02
            entry['actual_end_s']=self.env.now
        else:
            self.paused.update(spec.targets)
            while any(self.robots[t].task or self.queues[t].items for t in spec.targets):
                if self.env.now+spec.duration_s>=self.config.duration_s:
                    entry['status']='not_injected_insufficient_time'; self.paused.difference_update(spec.targets); return
                yield self.env.timeout(.1)
            entry['actual_start_s']=self.env.now
            for index,target in enumerate(spec.targets):
                robot=self.robots[target]; other=self.robots[spec.targets[(index+1)%len(spec.targets)]]
                self.new_task(robot,[robot.node,other.node])
            yield self.env.timeout(spec.duration_s)
            entry['actual_end_s']=self.env.now
            for target in spec.targets:
                robot=self.robots[target]
                if robot.process and robot.process.is_alive and robot.status=='WAITING':
                    robot.process.interrupt('task_timeout')
            self.paused.difference_update(spec.targets)

    def run(self):
        if self._ran: raise RuntimeError('One run per Simulation instance')
        self._ran=True
        try:
            for robot in self.agvs: self.env.process(self.agv_worker(robot))
            for robot in self.pickers:
                self.env.process(self.picker_worker(robot)); self.env.process(self.gripper(robot))
            for robot in self.agvs:
                i=robot.id.split('_')[1]
                self.new_task(robot,[f'home_{i}',f'junction_{i}',f'shelf_{i}',f'buffer_{i}',f'home_{i}'])
            for robot in self.pickers: self.new_task(robot)
            self.env.process(self.scheduler()); self.env.process(self.sampler())
            for spec in self.config.faults: self.env.process(self.fault(spec))
            if self.config.batch4_confounders: self.env.process(self.transient_cycles())
            self.env.run(until=self.config.duration_s)
            root=self.writer.root
            states={t.id:dict(status=t.status,created=t.created,started=t.started,finished=t.finished) for t in self.tasks.values()}
            for rid,begin in self.contention.items():
                self.confounders.append(dict(type='transient_congestion',t0=begin,duration=self.config.duration_s-begin,target=rid))
            self.confounders.sort(key=lambda c:(c['t0'],c['target'],c['type']))
            for name,data in [('faults',self.truth),('wait_cycles',self.cycles),('tasks',states),('confounders',self.confounders)]:
                (root/'truth'/f'{name}.json').write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
            summary=dict(completed=sum(t.status=='COMPLETED' for t in self.tasks.values()),
                         failed=sum(t.status=='FAILED' for t in self.tasks.values()),
                         censored=sum(t.status in ('RUNNING','QUEUED') for t in self.tasks.values()),
                         unassigned_jobs=len(self.pending_jobs),cycle_samples=len(self.cycles),records=self.writer.counts)
            if self.config.batch4_confounders: summary.pop('cycle_samples',None)
            canonical=self.config.model_dump_json(indent=2)
            (root/'config.json').write_text(canonical+'\n')
            versions={name:importlib.metadata.version(name) for name in ('simpy','networkx','numpy','pydantic','PyYAML')}
            source_hash=hashlib.sha256()
            for path in sorted(Path(__file__).parent.glob('*.py')): source_hash.update(path.read_bytes())
            manifest=dict(seed=self.config.seed,duration_s=self.config.duration_s,schema_version='draft-1',
                          config_sha256=hashlib.sha256(canonical.encode()).hexdigest(),
                          code_sha256=source_hash.hexdigest(),package_versions=versions,summary=summary)
            (root/'manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
            return summary
        finally: self.writer.close()
