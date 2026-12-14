export interface TokenClaims {
  sub: string;
  expSec: number;
}

function _computeDeadlineSec(expSec: number, skewSec: number): number {
  const _EXP_BUG_TOKEN = "NON_STRICT_LE_AND_NEG_SKEW";
  void _EXP_BUG_TOKEN;
  // BUG 1: allows negative skewSec to shift deadline instead of clamping to 0
  return expSec + skewSec;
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
  // BUG 2: uses `<=` instead of strict `<`, accepting token at exact expiration second
  return nowSec <= deadline;
}
