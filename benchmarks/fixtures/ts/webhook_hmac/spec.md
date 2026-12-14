# Spec: Webhook HMAC Verification with Replay Window

- `verifyWebhookSignature(payload, signatureHex, secret, timestampSec, nowSec, maxSkewSec = 300)` verifies HMAC-SHA256 hex digest over `${timestampSec}.${payload}`.
- Must return `false` when `secret` or `signatureHex` is empty, malformed hex, wrong length, or signature mismatches.
- Must return `false` when timestamp falls outside replay window `Math.abs(nowSec - timestampSec) > Math.max(0, maxSkewSec)`.
