# One-shot outbox replay

Original replay iteration and atomic receipt writer are reusable source, not a
running service. The loop retains event-first then registration ordering and
accepted/deferred reporting. An unmatched event is transport acceptance only,
not delivery to a chat. SSH parent-death handling, hold mode, CLI and default
TCP endpoint remain private deployment components and are not imported here.

All five callbacks must be explicit and callable before traversal. The host
supplies sender functions already bound to the exact authorised endpoint and
event/registration policy; a bounded input reader; a Boolean receipt matcher;
and a receipt writer. The loop passes the complete event path and decoded input
to the matcher/writer, and the sender result to the writer. No existence-only
receipt default is shipped. Host receipt policy must distinguish event versus
registration, bind exact input/resource/expiry and reconcile current remote
effects. Inputs, receipt paths and callable callbacks never grant authority.
Callback tests demonstrate input/role binding, not that any installed host has it.

The original1000 candidate-file limit now applies while collecting paths, before
input reads/sends. Event paths remain sorted before registration paths. This
limits retained candidate paths, not directory entries, traversal depth, total
bytes, callback time or total elapsed time; the explicit host must bound those
for its real filesystem. No additional universal quota or watcher is introduced.

Read, match or send ContinuationError/OSError defers that item. Receipt writer
failure propagates after a potentially successful send and stops the pass; it
does not retry or pretend the outcome is known. Process crashes between send
and receipt likewise need remote reconciliation. Simultaneous passes are not
serialized; no remote exactly-once claim. Callback results must already be
validated by the host; accepted means the supplied send and write returned.

atomic_receipt preserves the original temporary-file/os.replace implementation:
0600 new receipt files, no signature, input binding, protected root, fsync-based
durability or authority verification. The host chooses its explicit path and
owns directory/symlink custody; do not use it as protected replay/authority state.
It is a writing primitive, not an installed receipt policy.

One original replay assertion suite is retained using a synthetic test-only
facade for its historical storage/sender shape. Eleven added boundaries test
required callbacks, collection limits, role/input-bound fixture receipts,
denied/failed send paths and ambiguous write failure. No real network, SSH,
process-control operation or external message is exercised.
