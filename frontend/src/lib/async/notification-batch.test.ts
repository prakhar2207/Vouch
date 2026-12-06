import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { trackNotificationBatch } from "./notification-batch";

describe("notification poll deduplication", () => {
  it("does not toast initial history and toasts each new unread ID only once", () => {
    const seen = new Set<number>();
    const initial = [{ id: 1, is_read: false }];
    assert.deepEqual(trackNotificationBatch(initial, seen, true), []);
    const poll = [{ id: 1, is_read: false }, { id: 2, is_read: false }];
    assert.deepEqual(trackNotificationBatch(poll, seen, false).map(({ id }) => id), [2]);
    assert.deepEqual(trackNotificationBatch(poll, seen, false), []);
  });

  it("does not toast read notifications", () => {
    assert.deepEqual(trackNotificationBatch([{ id: 3, is_read: true }], new Set(), false), []);
  });
});
