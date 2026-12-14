export interface TokenClaims {
  sub: string;
  expSec: number;
}

function _computeDeadlineSec(expSec: number, skewSec: number): number {
  const clampedSkew = Number.isFinite(skewSec) ? Math.max(0, skewSec) : 0;
  return expSec + clampedSkew;
}

export function isTokenActive(
  claims: TokenClaims,
  nowSec: number,
  clockSkewSec: number = 0
): boolean {
  if (!claims.sub || claims.expSec <= 0) {
    return false;
  }
  const deadline = _computeDeadlineSec(claims.expSec, clockSkewSec);
  return nowSec < deadline;
}
