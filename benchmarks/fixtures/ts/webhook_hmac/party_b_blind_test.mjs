import test from "node:test";
import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { pathToFileURL } from "node:url";

const mod = await import(pathToFileURL(process.env.TARGET_MODULE).href);

test("rejects replayed webhook beyond maxSkewSec", () => {
  const secret = "whsec_demo_secret";
  const oldTs = 1700000000;
  const nowSec = oldTs + 900;
  const body = '{"event":"payout.created"}';
  const sig = createHmac("sha256", secret).update(`${oldTs}.${body}`).digest("hex");

  assert.equal(mod.verifyWebhookSignature(body, sig, secret, oldTs, nowSec, 300), false);
});

test("rejects empty secret or malformed signature", () => {
  assert.equal(mod.verifyWebhookSignature("{}", "", "sec", 100, 100), false);
  assert.equal(mod.verifyWebhookSignature("{}", "zz", "", 100, 100), false);
});
