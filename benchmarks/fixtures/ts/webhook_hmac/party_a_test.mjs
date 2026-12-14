import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("accepts valid signature and rejects tampered payload", () => {
  const secret = "whsec_demo_secret";
  const ts = 1700000000;
  const body = '{"event":"invoice.paid"}';
  const sig = createHmac("sha256", secret).update(`${ts}.${body}`).digest("hex");

  assert.equal(mod.verifyWebhookSignature(body, sig, secret, ts, ts + 5), true);
  assert.equal(mod.verifyWebhookSignature(body, "deadbeef", secret, ts, ts + 5), false);
});
