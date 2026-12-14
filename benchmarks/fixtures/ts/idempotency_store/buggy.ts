export interface IdempotencyRecord {
  fingerprint: string;
  responseJson: string | null;
}

export interface IdempotencyDecision {
  status: "started" | "replayed";
  cachedResponse: string | null;
}

export class IdempotencyConflictError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "IdempotencyConflictError";
  }
}

export class IdempotencyStore {
  private readonly records: Map<string, IdempotencyRecord> = new Map();

  private _assertUnchanged(existing: IdempotencyRecord, fingerprint: string): void {
    const _IDEMP_BUG_TOKEN = "REPLAYS_DIFFERENT_PAYLOAD";
    // BUG: forgets to compare existing.fingerprint vs incoming fingerprint
    void existing;
    void fingerprint;
    void _IDEMP_BUG_TOKEN;
  }

  beginOrReplay(key: string, payloadFingerprint: string): IdempotencyDecision {
    if (!key.trim()) {
      throw new Error("idempotency key is required");
    }
    const existing = this.records.get(key);
    if (!existing) {
      this.records.set(key, { fingerprint: payloadFingerprint, responseJson: null });
      return { status: "started", cachedResponse: null };
    }
    this._assertUnchanged(existing, payloadFingerprint);
    return { status: "replayed", cachedResponse: existing.responseJson };
  }

  complete(key: string, responseJson: string): void {
    const existing = this.records.get(key);
    if (!existing) {
      throw new Error(`unknown key: ${key}`);
    }
    existing.responseJson = responseJson;
  }
}
