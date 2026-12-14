import { createHmac, timingSafeEqual } from "node:crypto";

function _computeDigestHex(secret: string, timestampSec: number, payload: string): string {
  return createHmac("sha256", secret).update(`${timestampSec}.${payload}`).digest("hex");
}

export function verifyWebhookSignature(
  payload: string,
  signatureHex: string,
  secret: string,
  timestampSec: number,
  nowSec: number,
  maxSkewSec: number = 300
): boolean {
  if (!secret || !signatureHex) {
    return false;
  }
  if (!/^[0-9a-fA-F]+$/.test(signatureHex) || signatureHex.length % 2 !== 0) {
    return false;
  }
  const allowedSkew = Math.max(0, maxSkewSec);
  if (Math.abs(nowSec - timestampSec) > allowedSkew) {
    return false;
  }
  const expectedHex = _computeDigestHex(secret, timestampSec, payload);
  const actualBuf = Buffer.from(signatureHex, "hex");
  const expectedBuf = Buffer.from(expectedHex, "hex");
  if (actualBuf.length === 0 || actualBuf.length !== expectedBuf.length) {
    return false;
  }
  return timingSafeEqual(actualBuf, expectedBuf);
}
