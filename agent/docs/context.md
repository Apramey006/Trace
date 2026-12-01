# TRACE: Project Context

Read this first. It explains what we are building, why, and the principles behind the design, so code decisions line up with the strategy.

## Team

Four Georgia Tech students building a startup through the CS 4803 entrepreneurial capstone. Workstreams:

1. **Core infra:** event store, ingest, incident objects, labeled incident store.
2. **Schema:** the common event schema and entity registry, driven by the use cases in `docs/incidents.md`.
3. **Agent (this repo's main focus):** the root cause analysis agent described in `docs/agent-spec.md`.
4. Product, design and customer work (Figma prototype, pitch, design partners).

## The problem

Warehouses run robots from several vendors at once: pickers, AGVs, palletizers. When the line stops, the cause usually sits in the handoffs between systems. The evidence is scattered across vendor logs, the WMS, network data and cameras, each in its own format and clock. Engineers piece incidents together by hand, which takes hours to days, and the same failures recur.

A second, larger problem: the AI that will diagnose and run robot fleets needs realistic failure data, and that data does not exist in a usable form. Failures are rare, siloed across vendors, and almost never labeled with their true cause. No public dataset connects failures across machines.

## The product

TRACE is root cause analysis for warehouse robotics, starting with the pick-to-pallet workflow (picker, AGV fleet, palletizer, WMS, network).

1. Ingest logs from every system onto one clock-aligned timeline in a common schema.
2. Detect stoppages and early warnings with deterministic rules and classic ML (no LLM in detection).
3. An AI agent investigates each incident: it forms hypotheses from a failure-mode library, runs tests through tools, and returns a ranked root cause with linked evidence and recommended next steps.
4. Engineers confirm or correct the diagnosis. That feedback is the core asset.

The product is read-only. It never controls robots and is never a safety function.

## The moat

Every confirmed diagnosis becomes a labeled, cross-vendor record: the incident trace, the true cause, the action taken, and whether it recurred. Nobody else collects this in a structured way.

We use it to:

- Hill-climb our own system (better library, detectors, calibration).
- Build **investigation environments**: replayable incidents, a tool interface, and graders that score diagnoses. Other companies can use these to train (RL), fine-tune and evaluate their own models.
- Build **fleet operations environments**: calibrated discrete-event simulations of real warehouse workflows, seeded with real failure scenarios, for training and testing dispatch, routing and traffic policies, and for what-if planning.

We do not plan to train our own foundation model. We provide the environments, graders and data that model builders need.

**Precedent:** Datadog trained Scout, a specialized model for diagnosing software incidents, with reinforcement learning in simulated investigations built from historical incidents with known causes, rewarding correct causes supported by evidence. The advantage came from incident data with confirmed causes. We are building that foundation for physical operations.

## What we are doing now

- Build the core RCA product so it saves engineers real time. Without that, customers will not share data.
- Build a first working investigation environment on top of our simulator as a proof point.
- Recruit design partners on two sides: warehouse operators (data and confirmed incidents) and robot or fleet-software companies (early access to environments).

## Design principles (apply these in code)

1. **Code decides what is true.** Tools, verifier and scorer are deterministic. Every fact has an event ID.
2. **The model decides what to check and how to explain it.** The investigator picks tests and writes the narrative. A separate judge model reviews reasoning.
3. **People decide what to do.** Recommendations come from library playbooks; unverified suggestions are labeled; nothing acts on the fleet.
4. **Capture data in a reusable shape from day one.** Shared schema between sim and production, structured incidents, logged trajectories. These become environments later.
5. **Model-agnostic.** Evals pick models. No framework owns our tools, prompts, library or state.
6. **Narrow scope now.** Pick-to-pallet only, read-only, three failure families first.

## What not to build yet

Control actions on robots, our own model training, packaged environments for outside buyers, data-selling infrastructure, live vendor connectors. Design for them; do not build them.
