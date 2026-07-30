---
title: "Decision Guide — Agent vs Deterministic Workflow"
pillar: 21-decision-guides
doc_type: decision-guide
source: curated
status: draft
---

# Agent vs Deterministic Workflow

> Draft decision guide for the AI Engineering Knowledge Assistant.
> Expand with your own criteria, examples, and (optional) architecture diagram.

## When to prefer a deterministic workflow

- Steps are known in advance and mostly linear
- You need strong reliability, auditability, and cost control
- Tool calls are fixed (or few) and failures should follow explicit retries/fallbacks
- Evaluation is easier with fixed intermediate checkpoints

## When to prefer an agent

- The next action depends on intermediate observations
- Tool selection is dynamic and cannot be fully enumerated up front
- Multi-step research / recovery from failures benefits from reasoning traces
- You can afford higher latency/cost and have guardrails + evaluation in place

## Practical rule of thumb

Start with a **deterministic workflow**. Promote to an **agent** only when simpler pipelines fail evaluation targets or cannot express required branching.

## Related sources

- Anthropic — Building Effective Agents
- ReAct paper
- LangGraph Graph API vs Functional API
