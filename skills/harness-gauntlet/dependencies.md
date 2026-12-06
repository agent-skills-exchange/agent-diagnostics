# Conditional dependencies and private integration

Python3.11+ with sqlite3 standard library supports the state engine and offline
tests. All policy/prompt/status/resume functions are explicit caller dependencies;
no private policy, host inventory, grant, key, socket, account or credential ships.
They must be independently reviewed and authorised for actual target resources.

Real Linux managed Unix transport requires websockets13.1, the exact version in
the retained donor requirement. This package declares that pin; it does not fetch,
vendor, install or qualify it. Review current provenance/licence/advisories and
the actual managed-app schema before any authorised provision/use; an old pin is
not proof it is still supported. No dependency upgrade is silently substituted.
In-memory tests inject a connection factory and do not load the real library.

No credentials or network destinations are hard-coded into these components.
Socket/session access and its actual protection are private external integration,
not an invented generic account or credential. No installer, listener, app daemon,
model, webhook, event collector or background worker starts on load. Deployment
and any controls/caller changes remain separate authorised stages.
