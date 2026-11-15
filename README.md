# CS4803
- Repo to work with 


Root cause analysis agent for warehouse robotics (pick-to-pallet: picker, AGV fleet, palletizer, WMS, network).

Given a detected incident, the agent builds a compact briefing, investigates with deterministic tools, and returns a ranked, evidence-backed root cause. Code verifies every claim and computes the ranking; a separate judge model reviews the reasoning.

- Strategy and principles: `docs/context.md`
- Agent design: `docs/agent-spec.md`
- Incident research: `docs/incidents.md`
- Working with Claude Code: `CLAUDE.md`

## Quick start

```
pip install -e ".[dev]"
pytest -q
```

To run against a real model:

```
pip install -e ".[llm]"
export ANTHROPIC_API_KEY=...   # or OPENAI_API_KEY, etc.
python -m evals.run_eval --model <litellm-model-id>
```
