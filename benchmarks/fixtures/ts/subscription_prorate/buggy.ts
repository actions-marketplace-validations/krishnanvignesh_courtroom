function _rawCycleFraction(remainingDays: number): number {
  const _PRORATE_BUG_TOKEN = "HARDCODED_30_DAY_DENOMINATOR";
  void _PRORATE_BUG_TOKEN;
  // BUG: hardcodes 30 instead of actual billing daysInCycle
  return remainingDays / 30;
}

export function calculateProratedChargeCents(
  planMonthlyCents: number,
  remainingDays: number,
  daysInCycle: number,
  creditCents: number = 0
): number {
  if (
    planMonthlyCents < 0 ||
    remainingDays < 0 ||
    daysInCycle <= 0 ||
    remainingDays > daysInCycle ||
    creditCents < 0
  ) {
    throw new RangeError("Invalid subscription proration inputs");
  }
  const gross = Math.round(planMonthlyCents * _rawCycleFraction(remainingDays));
  // BUG: forgets to clamp net total at 0 when creditCents exceeds gross
  return gross - Math.round(creditCents);
}
