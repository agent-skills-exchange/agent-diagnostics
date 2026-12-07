---
name: harness-gauntlet
description: Reuse explicit-policy continuation state and managed-socket transport without mistaking routing, fixtures or delivery receipts for authority.
disable-model-invocation: true
metadata:
  agent-skills-exchange-dependencies: dependencies.json
---

# Optional continuation components

The optional [offline capability fixture checks](capability.md) preserve pack/floor
validation and all five synthetic fixture graders. They use the shared fixed
pytest9.1.1 dependency, not the affected historical8.3.5 recommendation. Only
trusted reviewed fixtures may run; temporary working directories are not a sandbox.

The optional [offline trace evaluator](reference.md) retains12 declarative
assertion kinds and19 synthetic examples, with explicit corpus, threshold and
baseline files. It executes no probes or services. A passing supplied trace is
not proof of real approval, authentic actions, security enforcement or authority.

The [explicit sensor HTTP transport](sensor-http.md) is optional and separate
from continuation routing; no provider request is made by loading this skill.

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
transport fallback, daemon or installer in this package.

The [dispatch worker](scripts/continuation_dispatch.py) requires an explicit
registry, controller and lock directory; construction starts a worker thread.
The [client](scripts/continuation_client.py) requires one explicit endpoint and
validation callbacks in its event/registration entry points. Raw send_payload is
only transport and performs no policy check. The
[desktop protocol adapter](scripts/continuation_desktop.py) requires an explicit
client. None discovers a desktop pipe, chooses private policy, opens a listener
or automatically falls back to another send route. Read
[dispatch limitations](dispatch.md) before any commissioned integration.

The [one-shot replay loop](scripts/continuation_replay.py) requires explicit
send, input-reader, receipt-matcher and receipt-writer callbacks. It chooses no
endpoint or receipt location and starts no SSH process or watcher. Read
[replay limits](replay.md); supplied policy/storage functions are not verified
authority merely because they are callable.

The [submission/adapter components](submission.md) preserve actual AST checks,
fail-closed sandbox grading and historical L1 orchestration with explicit
endpoint/model/transport/authority dependencies. There is no private inventory
lookup or default live route. Source inclusion and test callbacks do not authorise
model/provider operations. Read the trust/dependency limits before commissioning.

The [observe-only sensor](sensor.md) retains experimental question packs, strict
answer/advisory interpretation and explicit-input evaluation/report helpers. Model,
client and any pricing are supplied, not discovered. Reports and fixture labels
are not authority or permission to run a provider benchmark.

Read [integration limits](continuation.md) before use and
[conditional dependencies](dependencies.md) for the original external pin.
The synthetic policy under repository tests is a fixture, not an installed
project policy, enrolment or grant. Host-owned policy and real services stay
private/unchanged until an explicitly authorised, verified caller switch.

Offline tests exercise actual SQLite and fake in-memory transport, not real
messages, provider events, operational exactly-once effects or headless admission.
Other harness-gauntlet model/provider/deployment source remains under review.

Assisted-by: Briar
