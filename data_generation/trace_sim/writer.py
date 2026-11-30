import json
from datetime import timedelta, timezone
from pathlib import Path
from .schemas import MODELS

class Writer:
    def __init__(self, root, config):
        self.root=Path(root); self.config=config; self.sequence=0
        (self.root/'obs').mkdir(parents=True)
        (self.root/'truth').mkdir()
        self.files={name:(self.root/'obs'/f'{name}.jsonl').open('w') for name in MODELS}
        self.counts={name:0 for name in MODELS}
    def emit(self, source, time, robot, task_id=None, **fields):
        # Floating-point ticks can round to the excluded episode endpoint.
        if round(time,6)>=self.config.duration_s: return
        record=MODELS[source](sequence=self.sequence,
            timestamp=(self.config.base_time+timedelta(seconds=time)).astimezone(timezone.utc).isoformat(),
            time_s=round(time,6),robot_id=robot,task_id=task_id,**fields)
        self.files[source].write(json.dumps(record.model_dump(),sort_keys=True,separators=(',',':'))+'\n')
        self.sequence+=1; self.counts[source]+=1
    def close(self):
        for file in self.files.values(): file.close()
