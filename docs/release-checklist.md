# Release acceptance

Before publication: validate all package manifests and links, inspect complete
outgoing history for private material, run first-party tests and applicable static
scans, review licensing and required review/CI. Do not manufacture suppressions.

Before enabling the scanner feature: review the exact upstream lock, retrieve the
upstream commit, verify the recorded Git blobs, provision Python 3.12–3.15 in an
approved environment from its frozen uv.lock (including build dependencies), and
record platform-specific installation and a synthetic real-scanner result.
Do not claim these steps passed from fake-scanner tests or metadata inspection.

Before host cutover: publish verified exact revisions, test a clean remote
checkout, retain private overlays/recovery history, update callers atomically,
check one discovered implementation per name and confirm existing guards remain.
Installed source does not prove active chats reloaded it or headless admission.
