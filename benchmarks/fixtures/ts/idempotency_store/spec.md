# Spec: Idempotency Store Payload Conflict Guard

- `IdempotencyStore.beginOrReplay(key, payloadFingerprint)` manages request deduplication.
- First call for `key` returns `{ status: "started", cachedResponse: null }`.
- Re-sending the SAME `key` with the SAME `payloadFingerprint` returns `{ status: "replayed", cachedResponse }` (after `complete()`).
- Re-sending the SAME `key` with a DIFFERENT `payloadFingerprint` MUST throw `IdempotencyConflictError` (whether in-flight or already completed).
