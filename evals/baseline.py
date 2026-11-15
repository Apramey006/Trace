"""Baseline to beat: the same model given raw window logs, with no tools, library or verifier.

TODO: implement.
1. Dump every event in the incident window as plain text lines.
2. Ask the model for the most likely root cause id from the same candidate list, plus a ranking.
3. Score top-1 and top-3 with evals.metrics against the same scenarios as run_eval.
The gap between this and run_eval is the evidence that TRACE is not a wrapper.
"""
