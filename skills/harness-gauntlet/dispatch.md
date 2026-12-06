# Dispatch components: source, not a running integration

The original notification-driven worker, explicit endpoint client and desktop
tool-protocol adapter are reusable source. The host owns the registry policy,
controller/client, lock directory, endpoint identity and live authorisation.
No permissive policy, process-environment/pipe discovery, socket listener,
CLI, service file or automatic transport fallback is included.

Constructing Dispatcher starts a daemon worker, but does not itself open a socket.
Its explicit controller may have effects when jobs are submitted. Status replies,
queued work, event IDs and registration are not authority. Raw send_payload only
serializes/transports data; event and registration entry points require validation.
The client uses the original28-second socket timeout and8KiB response limit;
timeouts are per socket operation, not a guaranteed wall-clock deadline. TCP has
no TLS or peer authentication here. Do not send sensitive events over an
unprotected endpoint or mistake local permission/account access for admission.

The original queue and submit wait are unbounded. Unexpected callback exceptions
can terminate the worker and leave submit blocked; close joins for five seconds
but is not guaranteed cancellation. Lock waiters are daemon threads and may
outlive close; callers own lock custody and validation. Writer identifiers cannot
contain path separators, but that is not protection against hostile filesystem
replacement. Existing pending recovery can retry effects whose outcome is
ambiguous. Reconcile remote receipts before replaying. No remote exactly-once,
fresh authority, cancellation or deployment reliability claim is made.

The desktop adapter retains historical tool names and argument shapes, with
explicit client injection. Duplicate tool names and malformed first status
items fail closed. There is no native pipe discovery/client and no compatibility
claim for the current desktop protocol. A failed send is not automatically sent
again through another transport. Host policy must separately bind recipient,
prompt and current grant before a real send; this adapter is not that verifier.

Four applicable original offline notification/controller regressions remain.
Additional tests use mock socket objects/controllers and temporary local SQLite
and lock fixtures, never a real app, listener, provider or message destination.
The original legacy-connection constructor and real-listener client tests stay
private with the excluded host integration; they are not claimed as passed here.
Actual deployment/caller changes and operational qualification remain separate.
