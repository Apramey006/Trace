"""Generate, validate, split and archive independent TRACE episodes. No model fitting."""
import argparse, collections, gzip, hashlib, json, math, random, shutil, statistics, subprocess, tarfile, tempfile
from pathlib import Path
import yaml
import fastjsonschema
ROOT=Path(__file__).resolve().parent
SCHEMAS={p.name.split('.')[0]:fastjsonschema.compile(json.loads(p.read_text())) for p in (ROOT/'schemas').glob('*.schema.json')}
def read(p): return json.loads(p.read_text())
def write(p,v): p.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n')
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def require(ok,msg):
    if not ok: raise ValueError(msg)
def rows(root,source):
    p=root/'obs'/f'{source}.jsonl'
    with p.open() as f:
        return [json.loads(x) for x in f]
def validate(root,kind,strict=True):
    """Validate every line against supplied draft schemas; cross-stream joins and causal checks."""
    manifest=read(root/'manifest.json'); horizon=manifest['duration_s']; tasks=read(root/'truth/tasks.json')
    counts={}; obs={}; sequences=set(); vision_ids=set(); refs=[]
    for source,validator in SCHEMAS.items():
        data=rows(root,source); obs[source]=data; counts[source]=len(data); last=-1
        for r in data:
            validator(r); t=r['time_s']; require(last<=t and (t<horizon if strict else t<=horizon),f'{source}: timestamp order/horizon'); last=t
            require(r['sequence'] not in sequences,'duplicate sequence'); sequences.add(r['sequence'])
            require(r.get('task_id') is None or r['task_id'] in tasks,'unknown task ID')
            if source=='VisionObservation': vision_ids.add(r['attempt_id'])
            elif r.get('attempt_id'): refs.append(r['attempt_id'])
            require(not any(x in json.dumps(r).lower() for x in ('vacuum_leak','deadlock','fault_type','severity','reservation_reset','transient_cycle','imperfect_seal','dispatch_clearance_delay')), 'fault-revealing observation') if strict else None
    require(set(refs)<=vision_ids,'unknown attempt ID')
    require(counts==manifest['summary']['records'],'manifest record counts differ')
    require(sequences==set(range(sum(counts.values()))),'missing sequence')
    state=obs['RobotState']; agents={r['robot_id'] for r in state}; n=collections.Counter(r['robot_id'] for r in state)
    require(all(v==horizon for v in n.values()),'RobotState cadence'); require(collections.Counter(r['robot_id'] for r in obs['NetworkHealthSample'])==n,'network cadence')
    faults=read(root/'truth/faults.json'); cycles=read(root/'truth/wait_cycles.json'); result={'records':counts,'schema':'draft-1','kind':kind,'duration_s':horizon,'agents':len(agents),'faults':len(faults),'endpoint_records':sum(r['time_s']==horizon for data in obs.values() for r in data)}
    revision4=bool(read(root/'config.json').get('batch4_confounders',False))
    if strict:
        require(1800<=horizon<=3600,'episode duration'); require(len(agents)>=6,'fleet size'); require(len(faults)==(kind!='normal'),'fault count')
        require((root/'truth/confounders.json').exists(),'missing confounders'); result['confounders']=len(read(root/'truth/confounders.json'))
        require(result['confounders']>0,'no confounders')
    if revision4:
        conf=read(root/'truth/confounders.json')
        loops=[x for x in conf if x['type']=='transient_cycle']
        result['transient_cycles']=len(loops)
        require(loops,'no benign loop coverage in episode')
        states={(r['time_s'],r['robot_id']):r for r in state}
        hits=[set() for _ in loops]; persistent=[]
        for sample in cycles:
            t=sample['time_s']; other=[]
            for cycle in sample['cycles']:
                matches=[i for i,x in enumerate(loops) if set(x['agvs'])==set(cycle)
                         and x['t0']-.011<=t<=x['t0']+x['duration']+.011]
                require(len(matches)<=1,'overlapping transient cycle labels')
                if matches:
                    hits[matches[0]].add(t)
                    edges={}
                    for rid in cycle:
                        r=states[t,rid]
                        require(r['status']=='WAITING' and r['velocity_mps']==[0,0]
                                and r['blocked_by'] in cycle,'transient cycle not visible in obs')
                        edges[rid]=r['blocked_by']
                    first=cycle[0]; seen=set(); cursor=first
                    while cursor not in seen:
                        seen.add(cursor); cursor=edges[cursor]
                    require(cursor==first and seen==set(cycle),'observable wait graph is not a single cycle')
                else: other.append(cycle)
            if other: persistent.append(dict(time_s=t,cycles=other))
        for x,ticks in zip(loops,hits):
            require(2<=len(x['agvs'])<=4 and 1.999<=x['duration']<=25.001,'transient cycle bounds')
            require(ticks and max(ticks)-min(ticks)<=25,'transient loop missing or persistent')
            require(len(ticks)>=int(x['duration'])-1,'transient loop undersampled')
            # The next full observation tick must not still contain this cycle.
            end_tick=math.ceil(x['t0']+x['duration']+.011)
            require(not any(set(x['agvs'])==set(c) for sample in cycles
                            if sample['time_s']==end_tick for c in sample['cycles']), 'cycle did not clear')
        result['transient_cycle_seconds']=sum(len(t) for t in hits)
        result['transient_cycle_durations']=[x['duration'] for x in loops]
        result['transient_cycle_sizes']=[len(x['agvs']) for x in loops]
        cycles=persistent
        require(kind=='deadlock' or not cycles,'unlabeled persistent cycle')
        delays=[x for x in conf if x['type']=='dispatch_clearance_delay']
        seals=[x for x in conf if x['type']=='imperfect_seal']
        attempt_outcomes={r['attempt_id']:r['outcome'] for r in obs['GraspAttempt']}
        bursts=[x for x in seals if x.get('attempt_count',1) in (2,3)
                and all(attempt_outcomes.get(a) in ('seal_failed','slip') for a in x['attempt_ids'])]
        result['confounder_coverage']=dict(dispatch_events=len(delays),
            max_dispatch_duration_s=max((x['duration'] for x in delays),default=0.),
            seal_events=len(seals),seal_attempts=sum(x.get('attempt_count',1) for x in seals),
            burst_lengths=[x['attempt_count'] for x in bursts])
        require('cycle_samples' not in manifest['summary'],'cycle truth in manifest summary')
    # Audit observable overlap between healthy and faulty scenarios, excluding
    # picker attempts that intersect an injected vacuum interval.
    def attempt_stats(attempts):
        failed=sum(r['outcome']!='success' for r in attempts)
        return dict(attempts=len(attempts),failures=failed,
                    failure_rate=failed/len(attempts) if attempts else None)
    grasp=obs['GraspAttempt']; baseline=grasp
    if kind=='vacuum_leak' and faults:
        f0=faults[0]; start=f0.get('actual_start_s'); end=f0.get('actual_end_s')
        if start is not None and end is not None:
            baseline=[r for r in grasp if r['time_s']<start or r['time_s']-r['duration_s']>=end]
    result['baseline_grasps']=attempt_stats(baseline)
    if kind=='normal':
        result['max_agv_wait_s']=max((r['wait_s'] for r in state if r['robot_type']=='agv'),default=0.)
        result['long_wait_samples']=sum(r['robot_type']=='agv' and r['wait_s']>=30 for r in state)
        result['benign_stall_events']=sum(r['event']=='stall' for r in obs['SafetyControllerEvent'])
        result['task_failure_reasons']=dict(collections.Counter(r['reason'] for r in obs['WarehouseTaskEvent'] if r['event']=='failed'))
        require(not faults and not cycles,'fault-free run has faults or cycle')
        require(any(r['outcome']=='success' for r in obs['GraspAttempt']),'no successful grasps')
        result['causal']='no injected fault or wait cycle'; return result
    require(len(faults)==1,'expected single fault'); f=faults[0]; a=f.get('actual_start_s'); b=f.get('actual_end_s'); targets=set(f['targets'])
    require(f['kind']==kind and a is not None and b is not None and b>a,'fault not injected')
    if strict: require(a>=300 and horizon-b>=300,'insufficient baseline/recovery')
    if kind=='deadlock':
        bytime={(r['time_s'],r['robot_id']):r for r in state if r['robot_id'] in targets}
        matched=[]
        for sample in cycles:
            t=sample['time_s']; require(a<=t<=b,'cycle outside injected interval')
            for cycle in sample['cycles']:
                require(set(cycle)==targets,'unexpected cycle membership')
                for rid in cycle:
                    r=bytime[t,rid]; require(r['status']=='WAITING' and r['velocity_mps']==[0,0] and r['blocked_by'] in targets,'cycle state inconsistent')
                matched.append(t)
        require(len(set(matched))>=.90*(b-a),'cycle does not persist through >=90% of fault')
        require(any(r['event']=='completed' and r['robot_id'] in targets and r['time_s']>b for r in obs['WarehouseTaskEvent']),'no AGV recovery')
        result['cycle_samples']=len(set(matched))
    else:
        attempts=[r for r in obs['GraspAttempt'] if r['robot_id'] in targets]
        active=[r for r in attempts if a<=r['time_s']-r['duration_s'] and r['time_s']<b]
        fail=[r for r in active if r['outcome']=='seal_failed']
        if not strict: require(bool(fail),'no seal failure during leak')
        elif f['severity']>.3: require(any(r['outcome'] in ('seal_failed','slip') for r in active),'no pressure-related failure during leak')
        sensors=collections.defaultdict(list)
        for r in obs['GripperSensorSample']:
            if r['attempt_id']: sensors[r['attempt_id']].append(r)
        for r in fail:
            ss=sensors[r['attempt_id']]
            # The sensor has ±0.15 kPa noise; allow a small tolerance around
            # the 45 kPa physical threshold and use the last sampled seal state.
            require(ss and not ss[-1]['seal'] and ss[-1]['pressure_kpa_abs']>(44.4 if strict else 45),
                    'seal failure inconsistent with pressure')
        if strict:
            for r in active:
                if r['outcome']=='slip':
                    require(any(x['slip']>0 or (not x['seal'] and x['pressure_kpa_abs']>44.4)
                                for x in sensors[r['attempt_id']]),'slip inconsistent with seal loss')
        require(any(r['outcome']=='success' and r['time_s']-r['duration_s']>=b for r in attempts),'no picker recovery')
        result['active_attempts']=len(active); result['seal_failures']=len(fail)
        result['severity']=f['severity']; result['active_grasps']=attempt_stats(active)
        def pressure_stats(attempts):
            mins=[min(x['pressure_kpa_abs'] for x in sensors[r['attempt_id']])
                  for r in attempts if sensors[r['attempt_id']]]
            return dict(attempts=len(mins),median_min_kpa=statistics.median(mins) if mins else None,
                        min_kpa=min(mins) if mins else None,max_kpa=max(mins) if mins else None,
                        intermediate_attempts=sum(30<=x<=65 for x in mins))
        # Use plateau only for severity comparisons; ramp attempts are recorded separately.
        plateau=[r for r in active if r['time_s']-r['duration_s']>=a+15 and r['time_s']<=b-15]
        onset=[r for r in active if r['time_s']-r['duration_s']<a+15]
        recovery=[r for r in active if r['time_s']>b-15]
        result['pressure_baseline']=pressure_stats(baseline)
        result['pressure_plateau']=pressure_stats(plateau)
        result['pressure_onset_ramp']=pressure_stats(onset)
        result['pressure_recovery_ramp']=pressure_stats(recovery)
        result['plateau_grasps']=attempt_stats(plateau)
        if strict:
            require(result['pressure_plateau']['attempts']>0,'no plateau pressure samples')
            require(result['pressure_baseline']['attempts']>0,'no baseline pressure samples')
            require(result['pressure_plateau']['median_min_kpa']>result['pressure_baseline']['median_min_kpa'],
                    'leak does not raise minimum absolute pressure')
    # Negative evidence: compare values for implicated entities within and outside fault, not task/attempt counts.
    def avg(data,key): return sum(r[key] for r in data)/len(data) if data else None
    neg={}
    for source,keys,limits in [('NetworkHealthSample',['latency_ms','rssi_dbm','packet_loss_fraction'],[5,5,.025]),('VisionObservation',['confidence'],[.12])]:
        # Deadlock does not target a picker; use all vision samples for negative evidence.
        data=[r for r in obs[source] if source=='VisionObservation' or r['robot_id'] in targets]
        pre=[r for r in data if r['time_s']<a]; during=[r for r in data if a<=r['time_s']<b]
        for k,lim in zip(keys,limits):
            x,y=avg(pre,k),avg(during,k); delta=None if x is None or y is None else abs(x-y)
            neg[k]={'baseline_mean':x,'fault_mean':y,'absolute_difference':delta,'tolerance':lim,'pass':None if delta is None else delta<=lim}
    result['negative_evidence']=neg
    if strict: require(all(v['pass'] is not False for v in neg.values()),'negative evidence shifted beyond tolerance')
    return result

def make_plan(pilot=False,master_seed=20261127,revision=2):
    rng=random.Random(f"{master_seed}:{'pilot' if pilot else 'full'}"); counts={'normal':2,'deadlock':2,'vacuum_leak':2} if pilot else {'normal':100,'deadlock':50,'vacuum_leak':50}
    split_counts={'normal':(70,15,15),'deadlock':(0,25,25),'vacuum_leak':(0,25,25)}
    if revision==4:
        rng=random.Random(f"{master_seed}:batch4:{'pilot' if pilot else 'full'}")
        if not pilot:
            counts={'normal':150,'deadlock':50,'vacuum_leak':100}
            split_counts={'normal':(120,15,15),'deadlock':(0,25,25),'vacuum_leak':(0,50,50)}
    specs=[]; seeds=set()
    for kind,count in counts.items():
        for i in range(count):
            seed=rng.randrange(1,2**32)
            while seed in seeds: seed=rng.randrange(1,2**32)
            seeds.add(seed); horizon=rng.choice([1800,2400,3000,3600]); config=dict(seed=seed,duration_s=horizon,agv_count=5,picker_count=1,task_mean_interval_s=round(rng.uniform(3,7),3),task_timeout_s=360,realistic_operation=True,faults=[])
            if revision==4: config['batch4_confounders']=True
            if kind!='normal':
                duration=240 if pilot and kind=='vacuum_leak' else rng.randint(180 if kind=='vacuum_leak' and i%25<=3 else 90,240)
                start=rng.randint(360,horizon-duration-420)
                # Each holdout has the entire severity range, not a random draw
                # that might omit mild leaks. Pilot explicitly brackets the range.
                severity=1.0 if kind=='deadlock' else ((.2,.9)[i] if pilot else round(.2+.8*(i%25)/24,3))
                if revision==4 and not pilot and kind=='vacuum_leak':
                    # Preserve the original 25-point severity mix in each split,
                    # then add 25 extra mild cases to each holdout.
                    j=i%50
                    severity=round(.2+.8*j/24,3) if j<25 else round(.2+.2*(j-25)/24,3)
                    if severity<=.4: duration=max(duration,180)
                    start=rng.randint(360,horizon-duration-420)
                config['faults']=[dict(kind=kind,start_s=start,duration_s=duration,severity=severity,targets=rng.sample([f'agv_{j}' for j in range(5)],3) if kind=='deadlock' else ['picker_0'])]
            tr,va,te=split_counts[kind]; split='pilot' if pilot else ('train' if i<tr else 'validation' if i<tr+va else 'test')
            specs.append(dict(kind=kind,split=split,config=config))
    rng.shuffle(specs)
    for i,s in enumerate(specs): s['episode_id']=f'ep_{i:04d}'
    return specs

def batch_realism(reports,pilot,revision=2):
    """Aggregate stochastic baseline events and severity comparisons.
    Pilot is a smoke test, not a statistically precise estimate of rare rates.
    Full batch must meet the requested target without cherry-picking episodes.
    """
    normal=[r for r in reports.values() if r['kind']=='normal']
    deadlock=[r for r in reports.values() if r['kind']=='deadlock']
    leaks=sorted((r for r in reports.values() if r['kind']=='vacuum_leak'),key=lambda r:r['severity'])
    def aggregate(group):
        n=sum(r['baseline_grasps']['attempts'] for r in group)
        f=sum(r['baseline_grasps']['failures'] for r in group)
        return dict(attempts=n,failures=f,failure_rate=f/n if n else None)
    baseline=aggregate(normal+deadlock); by_kind={'normal':aggregate(normal),'deadlock':aggregate(deadlock)}
    reasons=collections.Counter()
    for r in normal: reasons.update(r['task_failure_reasons'])
    mild=[r for r in leaks if r['severity']<=.3]; severe=[r for r in leaks if r['severity']>=.85]
    def group_stats(group):
        n=sum(r['plateau_grasps']['attempts'] for r in group)
        f=sum(r['plateau_grasps']['failures'] for r in group)
        return dict(episodes=len(group),attempts=n,failures=f,failure_rate=f/n if n else None,
            median_episode_min_pressure_kpa=statistics.median(r['pressure_plateau']['median_min_kpa'] for r in group) if group else None)
    low=group_stats(mild); high=group_stats(severe)
    max_rate=.08 if revision==4 else .03
    rate=baseline['failure_rate']; target=rate is not None and .01<=rate<=max_rate
    checks=dict(baseline_rate_within_target=target,
        normal_baseline_rate_within_target=bool(by_kind['normal']['failure_rate'] is not None and .01<=by_kind['normal']['failure_rate']<=max_rate),
        deadlock_baseline_rate_within_target=bool(by_kind['deadlock']['failure_rate'] is not None and .01<=by_kind['deadlock']['failure_rate']<=max_rate),
        normal_has_long_wait=any(r['max_agv_wait_s']>=30 for r in normal),
        normal_has_stall=any(r['benign_stall_events']>0 for r in normal),
        normal_has_task_timeout=reasons['task_timeout']>0,
        normal_has_exhausted_grasps=reasons['grasp_attempts_exhausted']>0,
        low_leak_mixed_outcomes=bool(low['attempts'] and 0<low['failures']<low['attempts']),
        low_leak_intermediate_pressure=any(r['pressure_plateau']['intermediate_attempts']>0 for r in mild),
        severity_pressure_order=bool(mild and severe and low['median_episode_min_pressure_kpa']<high['median_episode_min_pressure_kpa']),
        severity_failure_order=bool(mild and severe and low['attempts'] and high['attempts'] and low['failure_rate']<high['failure_rate']),
        severity_range=bool(leaks and leaks[0]['severity']==.2 and leaks[-1]['severity']>=(.9 if pilot else 1.0)))
    return dict(pilot=pilot,baseline=baseline,baseline_by_kind=by_kind,
        normal_task_failure_reasons=dict(reasons),normal_max_wait_s=max((r['max_agv_wait_s'] for r in normal),default=0),
        normal_stall_events=sum(r['benign_stall_events'] for r in normal),mild_leaks=low,severe_leaks=high,
        severity_values=[r['severity'] for r in leaks],checks=checks,
        baseline_rate_target=[.01,max_rate],
        note='Pilot rare-event rates are noisy; review failed coverage checks before the full batch. Full batch enforces all checks.')

def batch4_acceptance(reports,plan,pilot=False,reference=None):
    """Aggregate new requirements, separate from old realism tests."""
    train=[reports[s['episode_id']] for s in plan if s['split']==('pilot' if pilot else 'train') and s['kind']=='normal']
    hours=sum(r['duration_s'] for r in train)/3600
    coverage=[r['confounder_coverage'] for r in train]
    durations=[d for r in reports.values() for d in r['transient_cycle_durations']]
    sizes=[n for r in reports.values() for n in r['transient_cycle_sizes']]
    all_hours=sum(r['duration_s'] for r in reports.values())/3600
    split_loops={k:sum(reports[s['episode_id']]['transient_cycles'] for s in plan if s['split']==k)
                 for k in ('train','validation','test','pilot')}
    mild={k:sum(s['kind']=='vacuum_leak' and reports[s['episode_id']]['severity']<=.4
                for s in plan if s['split']==k) for k in ('validation','test')}
    lengths=[n for c in coverage for n in c['burst_lengths']]
    rates=dict(dispatch_events_per_hour=sum(c['dispatch_events'] for c in coverage)/hours,
               imperfect_seal_attempts_per_hour=sum(c['seal_attempts'] for c in coverage)/hours,
               imperfect_seal_events_per_hour=sum(c['seal_events'] for c in coverage)/hours)
    checks=dict(train_cycle_seconds=sum(r['transient_cycle_seconds'] for r in train)>0,
                cycle_rate=1<=len(durations)/all_hours<=3,
                all_scenarios_have_cycles=all(r['transient_cycles']>0 for r in reports.values()),
                longer_dispatch=max(c['max_dispatch_duration_s'] for c in coverage)>75,
                seal_bursts=bool(lengths))
    if not pilot:
        checks.update(mild_holdouts=all(v>=25 for v in mild.values()),
                      loops_every_split=all(split_loops[k]>0 for k in ('train','validation','test')),
                      loop_duration_coverage=min(durations)<=3 and max(durations)>=24,
                      loop_size_coverage=set(sizes)=={2,3,4},
                      both_burst_lengths=set(lengths)=={2,3},more_normal_training_hours=hours>70)
    if reference:
        checks.update(dispatch_rate_increased=rates['dispatch_events_per_hour']>reference['dispatch_events_per_hour'],
                      seal_rate_increased=rates['imperfect_seal_attempts_per_hour']>reference['imperfect_seal_attempts_per_hour'],
                      train_hours_increased=hours>reference['hours'])
    return dict(checks=checks,train_hours=hours,train_cycle_seconds=sum(r['transient_cycle_seconds'] for r in train),
                cycle_rate_per_hour=len(durations)/all_hours,cycle_durations=durations,cycle_sizes=sizes,
                cycles_by_split=split_loops,mild_leaks_by_split=mild,train_confounder_rates=rates,
                max_dispatch_duration_s=max(c['max_dispatch_duration_s'] for c in coverage),
                train_burst_lengths=dict(collections.Counter(lengths)),reference=reference,
                note='Compared to prior batch only when --reference-batch is supplied; rates count affected seal attempts, not grouped records.')

def reference_rates(root):
    """Read truth only for previous training split; never mix data."""
    ids=read(root/'split_manifest.json')['train']; hours=0.; delays=seals=seal_events=0
    for ep in ids:
        p=root/'data'/ep
        hours+=read(p/'manifest.json')['duration_s']/3600
        for x in read(p/'truth/confounders.json'):
            delays+=x['type']=='dispatch_clearance_delay'
            if x['type']=='imperfect_seal':
                seals+=x.get('attempt_count',1); seal_events+=1
    return dict(hours=hours,dispatch_events_per_hour=delays/hours,imperfect_seal_attempts_per_hour=seals/hours,imperfect_seal_events_per_hour=seal_events/hours)

def normalize(root,episode_id,kind):
    faults=read(root/'truth/faults.json'); cycles=read(root/'truth/wait_cycles.json')
    for i,f in enumerate(faults):
        f.update(fault_id=f'{episode_id}_f{i:02d}',type=f['kind'],t0=f['actual_start_s'],duration=f['actual_end_s']-f['actual_start_s'])
        if f['kind'] == 'deadlock':
            matching_cycles = [
                cycle
                for sample in cycles
                if f['actual_start_s'] <= sample['time_s'] <= f['actual_end_s']
                for cycle in sample['cycles']
                if set(cycle) == set(f['targets'])
            ]
            require(
                bool(matching_cycles),
                'Missing persistent deadlock cycle'
            )
            f['wait_for_cycle'] = matching_cycles[0]
    write(root/'truth/faults.json',faults)
    m=read(root/'manifest.json'); m['episode_id']=episode_id; m['config_sha256']=sha(root/'config.yaml')
    try: m['git_sha']=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,stderr=subprocess.DEVNULL,text=True).strip()
    except (subprocess.CalledProcessError,FileNotFoundError): m['git_sha']=None
    write(root/'manifest.json',m)
def compress(root):
    for p in (root/'obs').glob('*.jsonl'):
        with p.open('rb') as src, p.with_suffix('.jsonl.gz').open('wb') as raw:
            with gzip.GzipFile(filename='',mode='wb',fileobj=raw,mtime=0,compresslevel=4) as dest: shutil.copyfileobj(src,dest)
        p.unlink()
def main():
    p=argparse.ArgumentParser(); p.add_argument('--output',type=Path,required=True); p.add_argument('--pilot',action='store_true'); p.add_argument('--plan-only',action='store_true'); p.add_argument('--seed',type=int,default=20261127); p.add_argument('--revision',type=int,choices=(2,4),default=2); p.add_argument('--reference-batch',type=Path); args=p.parse_args()
    out=args.output.resolve()
    if args.revision==4 and out.name in ('batch_002','batch_003'):
        p.error('Use a new batch number (batch_004 or later) for revision 4')
    if out.name.startswith('batch_') and out.name[6:].isdigit() and int(out.name[6:])>=4 and args.revision!=4:
        p.error('Use --revision 4 for batch_004 or later')
    if out.with_suffix('.tar').exists() and not args.plan_only:
        p.error('Archive already exists; choose a new output path')
    if args.reference_batch and (args.revision!=4 or args.pilot):
        p.error('--reference-batch is for a full revision-4 release only')
    out.mkdir(parents=True,exist_ok=False); plan=make_plan(args.pilot,args.seed,args.revision)
    write(out/'generation_plan.json',plan)
    if args.plan_only: return
    from trace_sim.engine import Simulation
    from trace_sim.config import Config
    reports={}; replayed=set(); split={k:[] for k in ('train','validation','test','pilot')}
    for s in plan:
        ep=s['episode_id']; root=out/'data'/ep; cfg=Config.model_validate(s['config']); Simulation(cfg,root).run()
        (root/'config.yaml').write_text(yaml.safe_dump(s['config'],sort_keys=True))
        reports[ep]=validate(root,s['kind'])
        if args.pilot and s['kind'] not in replayed:
            with tempfile.TemporaryDirectory() as tmp:
                replay=Path(tmp)/'run'; Simulation(cfg,replay).run()
                original=[f for f in root.rglob('*') if f.is_file() and f.name!='config.yaml']
                require(all(sha(f)==sha(replay/f.relative_to(root)) for f in original),'replay not byte-identical')
            replayed.add(s['kind']); reports[ep]['deterministic_replay']=True
        normalize(root,ep,s['kind']); compress(root); split[s['split']].append(ep)
        write(out/'validation_report.json',reports)  # retain diagnostics even if a later run fails
        print(ep,s['kind'],sum(reports[ep]['records'].values()),flush=True)
    write(out/'validation_report.json',reports); write(out/'split_manifest.json',split)
    realism=batch_realism(reports,args.pilot,args.revision); write(out/'realism_report.json',realism)
    failed=[k for k,v in realism['checks'].items() if not v]
    if args.pilot:
        # Rare baseline events may be absent by chance in a small pilot; report
        # them transparently rather than pretending that coverage was verified.
        if failed: print('Pilot realism checks to review:',', '.join(failed),flush=True)
        essential=['low_leak_mixed_outcomes','low_leak_intermediate_pressure','severity_pressure_order','severity_failure_order','severity_range']
        require(all(realism['checks'][k] for k in essential),'Pilot severity realism check failed; inspect realism_report.json')
    else:
        require(not failed,'Full batch realism checks failed: '+', '.join(failed))
    if args.revision==4:
        extra=batch4_acceptance(reports,plan,args.pilot,reference_rates(args.reference_batch) if args.reference_batch else None)
        write(out/'batch4_acceptance.json',extra)
        require(all(extra['checks'].values()),'Batch 4 acceptance checks failed: '+', '.join(k for k,v in extra['checks'].items() if not v))
    allfiles={str(f.relative_to(out)):sha(f) for f in sorted(out.rglob('*')) if f.is_file()}
    write(out/'batch_manifest.json',dict(episode_ids=[s['episode_id'] for s in plan],simulator_git_sha=read(out/'data'/plan[0]['episode_id']/'manifest.json')['git_sha'],simulator_code_sha256=read(out/'data'/plan[0]['episode_id']/'manifest.json')['code_sha256'],master_seed=args.seed,revision=args.revision,checksums_sha256=allfiles))
    archive=out.with_suffix('.tar')
    with tarfile.open(archive,'w') as tar:
        for f in sorted(out.iterdir()): tar.add(f,arcname=f.name)
    print('Archive:',archive)
if __name__=='__main__': main()
