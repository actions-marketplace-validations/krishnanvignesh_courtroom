# Spec: Token Expiry Boundary & Clock Skew Clamping

- `TokenClaims { sub: string; expSec: number; }`.
- `isTokenActive(claims, nowSec, clockSkewSec = 0)` returns `true` ONLY when `claims.expSec > 0` AND `nowSec < claims.expSec + Math.max(0, clockSkewSec ?? 0)`.
- Expiration is strict: at exact boundary `nowSec === claims.expSec + effectiveSkew`, token is EXPIRED (`false`).
- Negative or undefined `clockSkewSec` must clamp safely to `0` (never shortening validity window or yielding `NaN`).
