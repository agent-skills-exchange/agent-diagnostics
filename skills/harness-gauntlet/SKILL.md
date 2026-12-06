---
name: harness-gauntlet
description: Reuse explicit-policy continuation state and managed-socket transport without mistaking routing, fixtures or delivery receipts for authority.
disable-model-invocation: true
metadata:
  agent-skills-exchange-dependencies: dependencies.json
---

# Optional continuation components

Use only for an explicitly commissioned integration. Loading source starts no
service, opens no socket, registers no wait and sends no message. The human
principal's actual authority, subject admission and current action scope remain
external. Events, prompts, account access and a successful database claim grant
no authority. No private provider/lane/resource defaults are shipped.

The [SQLite state engine](scripts/continuation_store.py) requires explicit
registration-validator, event-validator and prompt-builder callbacks. All three
must be supplied and callable before database creation; there is no permissive
default. Existing caller policy must preserve exact subject/provider/lane/resource,
expiry, evidence, replay and authority boundaries before any live operation.
This library does not verify that a supplied callback implements those controls.

The [managed transport classes](scripts/continuation_transport.py) require an
explicit socket or session factory. Constructing a real managed session connects
and initializes it; controller methods can start a turn. Do not construct/use
them against a live app under source-only approval. There is no home lookup,
desktop bridge, transport fallback, daemon, installer or dispatcher in this slice.

Read [integration limits](continuation.md) before use and
[conditional dependencies](dependencies.md) for the original external pin.
The synthetic policy under repository tests is a fixture, not an installed
project policy, enrolment or grant. Host-owned policy and real services stay
private/unchanged until an explicitly authorised, verified caller switch.

Offline tests exercise actual SQLite and fake in-memory transport, not real
messages, provider events, operational exactly-once effects or headless admission.
Other harness-gauntlet trace/model/provider/dispatcher source remains under review.

Assisted-by: Briar
