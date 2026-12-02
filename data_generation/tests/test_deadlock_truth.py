import json
import tempfile
import unittest
from pathlib import Path
from prepare_batch import normalize


class DeadlockTruthTests(unittest.TestCase):

    def test_selects_persistent_cycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'truth').mkdir()

            faults = [{
                'kind': 'deadlock',
                'actual_start_s': 100,
                'actual_end_s': 160,
                'targets': ['agv_2', 'agv_3', 'agv_4']
            }]

            cycles = [
                {
                    'time_s': 10,
                    'cycles': [['agv_0', 'agv_1']]
                },
                {
                    'time_s': 110,
                    'cycles': [['agv_2', 'agv_3', 'agv_4']]
                }
            ]

            (root / 'truth/faults.json').write_text(
                json.dumps(faults))
            (root / 'truth/wait_cycles.json').write_text(
                json.dumps(cycles))
            (root / 'manifest.json').write_text('{}')
            (root / 'config.yaml').write_text('{}')

            normalize(root, 'ep_test', 'deadlock')

            result = json.loads(
                (root / 'truth/faults.json').read_text())

            self.assertEqual(
                set(result[0]['wait_for_cycle']),
                {'agv_2', 'agv_3', 'agv_4'}
            )


if __name__ == '__main__':
    unittest.main()
