# Explicit sensor HTTP transport

scripts/jev_http.py preserves the original post_system_one JSON POST mechanism,
now with required authorize and max_response_bytes keyword arguments. Supply
endpoint/key/payload/timeout explicitly; no provider/model/credential defaults,
environment proxies, CLI or automatic retry. HTTPS uses standard certificate
verification, rejects embedded credentials/fragments and does not follow redirects.
No HTTP downgrade or automatic local-provider discovery is provided.

The commissioning caller chooses the positive response byte bound and supplies a
real action-bound verifier. The binding includes exact endpoint, method, encoded
body hash, headers hash, timeout and response bound. Verification must raise on
denial and return None only on success. Boolean/string returns fail. A callable
or normal None return by itself is NOT proof that authority verification happened.
No dummy verifier should be used with real data/network calls.

Bind these explicit arguments with a partial when commissioning run_advisory or
evaluate_corpus. urllib timeout bounds individual socket operations, not a total
workload deadline: the actual host must enforce a whole-operation deadline and
resource limits. Source loading and a configured callback confer no authority.
All network requests transmit data; sanitize and approve exact recipients/payloads.

Responses are read with the commissioned byte bound, parsed as UTF8 object JSON,
rejecting duplicate keys/nonfinite values. Errors redact body/credential/network
exception text; response data still requires the sensor's answer/usage validation.
Local transport tests use fake openers only, not live TLS/provider qualification.
No provider/model/cost/benchmark or host service acceptance is implied.
