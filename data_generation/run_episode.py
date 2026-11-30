import argparse
import json
from pathlib import Path
from trace_sim.config import load_config
from trace_sim.engine import Simulation

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Generate TRACE synthetic logs; no model training.')
    parser.add_argument('--config',type=Path,default=Path('configs/normal.yaml'))
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--seed',type=int)
    parser.add_argument('--episodes',type=int,default=1)
    args=parser.parse_args()
    if args.episodes<1: parser.error('--episodes must be >= 1')
    config=load_config(args.config)
    if args.seed is not None: config=type(config).model_validate({**config.model_dump(),'seed':args.seed})
    for i in range(args.episodes):
        current=type(config).model_validate({**config.model_dump(),'seed':config.seed+i})
        output=args.output if args.episodes==1 else args.output/f'episode_{i:04d}'
        if output.exists(): parser.error(f'Output already exists: {output}. Choose a new path.')
        result=Simulation(current,output).run()
        print(json.dumps({'output':str(output),**result},indent=2))
