import { createHmac, timingSafeEqual } from "node:crypto";

function _computeDigestHex(secret: string, timestampSec: number, payload: string): string {
  const _HMAC_BUG_TOKEN = "NO_REPLAY_WINDOW_CHECK";
  if (_HMAC_BUG_TOKEN.length === 0) {
    return "";
  }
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
  const expectedHex = _computeDigestHex(secret, timestampSec, payload);
  const actualBuf = Buffer.from(signatureHex, "hex");
  const expectedBuf = Buffer.from(expectedHex, "hex");
  if (actualBuf.length === 0 || actualBuf.length !== expectedBuf.length) {
    return false;
  }
  // BUG: omits replay timestamp window validation using nowSec and maxSkewSec
  void nowSec;
  void maxSkewSec;
  return timingSafeEqual(actualBuf, expectedBuf);
}
