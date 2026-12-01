"""Build label-free 60-second feature windows from obs/ only. No model fitting."""
import argparse
import csv
import gzip
import json
import math
from pathlib import Path
from statistics import mean

def load(obs,source):
    """Read ordinary or batch-compressed logs; prefer plain JSONL if both exist."""
    path = obs / f'{source}.jsonl'
    if path.exists():
        stream = path.open('rt', encoding='utf-8')
    else:
        stream = gzip.open(obs / f'{source}.jsonl.gz', 'rt', encoding='utf-8')
    with stream:
        return [json.loads(line) for line in stream]

def build(obs, output, window=60, stride=15):
    if not all(math.isfinite(x) and x>0 for x in (window,stride)):
        raise ValueError('window and stride must be finite and positive')
    output.mkdir(parents=True,exist_ok=False)
    state=load(obs,'RobotState'); tasks=load(obs,'WarehouseTaskEvent')
    grasps=load(obs,'GraspAttempt'); sensors=load(obs,'GripperSensorSample'); vision=load(obs,'VisionObservation')
    if not state: raise ValueError('RobotState has no records')
    end=max(r['time_s'] for r in state)+1 # RobotState contract is 1 Hz, [0,horizon).
    pickers=sorted({r['robot_id'] for r in state if r['robot_type']=='picker'})
    fleet=[]; picker=[]; start=0.
    def within(rows): return [r for r in rows if start<=r['time_s']<start+window]
    while start+window<=end:
        agvs=[r for r in within(state) if r['robot_type']=='agv']
        events=within(tasks)
        fleet.append(dict(window_start_s=start,window_end_s=start+window,
            waiting_fraction=mean(r['status']=='WAITING' for r in agvs),
            max_wait_s=max(r['wait_s'] for r in agvs),
            blocked_samples=sum(r['blocked_by'] is not None for r in agvs),
            transport_completions=sum(r['event']=='completed' and r['task_type']=='transport' for r in events)))
        for rid in pickers:
            attempts=[r for r in within(grasps) if r['robot_id']==rid]
            # Exclude idle/vent samples; attempts include approach and seal phases.
            readings=[r for r in within(sensors) if r['robot_id']==rid and r['attempt_id']]
            detections=[r for r in within(vision) if r['robot_id']==rid]
            picker.append(dict(window_start_s=start,window_end_s=start+window,picker_id=rid,
                attempt_count=len(attempts),success_rate=mean(r['outcome']=='success' for r in attempts) if attempts else None,
                retry_count=sum(r['attempt_number']>1 for r in attempts),
                seal_failure_fraction=mean(r['outcome']=='seal_failed' for r in attempts) if attempts else None,
                mean_pressure_kpa_abs=mean(r['pressure_kpa_abs'] for r in readings) if readings else None,
                max_slip=max((r['slip'] for r in readings),default=None),
                mean_vision_confidence=mean(r['confidence'] for r in detections) if detections else None))
        start+=stride
    for name,rows in [('fleet',fleet),('picker',picker)]:
        with (output/f'{name}.csv').open('w',newline='') as f:
            if rows:
                writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    return {'fleet_windows':len(fleet),'picker_windows':len(picker)}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--obs',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    print(build(args.obs,args.output))
