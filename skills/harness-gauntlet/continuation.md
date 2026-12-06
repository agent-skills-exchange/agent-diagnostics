# State, delivery and transport boundaries

## Explicit policy, no runtime admission

The extracted ContinuationRegistry accepts a database path and three required
callbacks: validate_registration(value, now=...), validate_event(value), and
build_prompt(event). Validators must reject with an exception before persistence
or delivery. Registration validation receives the same original kind/provider/
lane/correlation/thread/expiry fields; database keys and claim transitions remain
unchanged. Prompt rendering follows the supplied policy, not private defaults.
The library cannot establish callback trust, identity, coverage or enforcement.
Private resource-specific validators were not replaced by generic allowlists.

Actual caller prerequisites include exact principal/subject/project/resource/host,
live signature/expiry/revocation, authenticated provider events and protected wait/
operation state. Check again at the real release boundary; a route/claim/receipt
is not permission to wake a chat, start hardware work, retry CI or act on a prompt.
Keep untrusted evidence inert and human aims traceable to real user instructions.
An earlier signing check or event status does not authorize later operations.

The test-only synthetic policy retains the original validator logic with fake
resource/trigger/chat identifiers. It tests strict matching, not live authority,
and must never become a host's default by importing tests. Installed original
policy/services remain unchanged; public extraction alone switches no callers.

## SQLite state and uncertain effects

The engine creates the explicitly selected parent/database, WAL journal and schema.
Caller owns permissions, symlink/ownership/concurrent-writer checks, schema version/
migration, retention and backup. It is not a protected root-authority ledger.
SQL values are bound parameters; thread-filter query structure is fixed. Stored
events/prompts/evidence/identifiers can be private even without credentials.

Original transitions are retained: exact wait registration, unmatched event-first
storage, pending active/unavailable/error states, explicit pending-event retrieval,
one database claim, delivered/duplicate/stale outcomes and collision rejection.
No timer, watcher or retry loop is started by the engine. Callers must commission
any dispatcher/replay behavior separately; pending work is not automatic authority.
Supplied now is an observation used for this call, not continuing freshness proof.
Expiry can change during a status/transport callback, so the real executor must
reverify current scope rather than rely on the earlier database check.

External callbacks run outside the initial transaction. A successful remote start
followed by timeout/error or local commit failure can be ambiguous; returning a
pending state does not establish that no remote effect occurred. Reconcile using
authenticated operation IDs/receipts before a new invocation. A process dying in
delivering state has no automatic claim recovery. Different databases and external
systems are not coordinated; local deduplication is not remote exactly-once proof.
No recovery deletion/reset/re-registration is permitted merely to clear a claim.

## Explicit managed socket/session

ManagedAppServerSession receives a socket path and optionally an approved connection
factory. Without that factory it lazily uses the declared external websockets pin
for Unix-socket connection, then initializes JSON-RPC and a receiving thread.
The fixed localhost WebSocket URI accompanies Unix-socket transport; no remote
TCP listener/server, global socket discovery or service configuration is supplied.
Caller verifies actual socket endpoint/owner/permissions/schema/host identity and
resource authority. These were not qualified by in-memory connection fixtures.

Requests use original20-second default timeout, per-request IDs, pending queues,
write locking and notification forwarding. Close joins the reader for up to two
seconds, not proof every hostile callback or reader stopped. Missing/bad messages,
slow notifications, oversized input and blocked callbacks have no general resource
containment here. Duplicate responses can block the original queue reader; a
request timeout is not remote cancellation. Do not call this a hardened broker.

CodexAppServerController reads status, refuses active/system-error threads, resumes
notLoaded to idle, rechecks status and calls turn/start with ciContinuation trigger.
BorrowedSession does not close its underlying persistent session. This historical
protocol/client contract is source, not proof the current app accepts or authorizes
it. Status can change again before start; protected server serialization and real
subject/action checks must enforce safety. The desktop queueing bridge and service
dispatcher are not included; their tests remain pending with those implementations.

## Evidence and remaining work

Eighteen original store/controller/managed-session regressions are retained with
synthetic bindings; additional tests exercise callback requirements, denial before
effects and concurrent local claims. No actual provider, socket, app, key, credential,
network, model or messages. State/transport source availability is not deployment,
host compatibility, durable remote delivery, admission or live grant validation.
Original dispatcher/client/desktop bridge/replay/installers and model/trace/corpus
source need their separate dispositions. No useful remainder is discarded simply
because this independently useful source slice is ready.
