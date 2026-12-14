function _rawCycleFraction(remainingDays: number, daysInCycle: number): number {
  return remainingDays / daysInCycle;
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
  const gross = Math.round(planMonthlyCents * _rawCycleFraction(remainingDays, daysInCycle));
  return Math.max(0, gross - Math.round(creditCents));
}
