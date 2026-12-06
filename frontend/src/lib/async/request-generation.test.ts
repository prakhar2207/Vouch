import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { RequestGeneration } from "./request-generation";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}

describe("request generation ownership", () => {
  it("rejects company A when B completes first and A completes late", async () => {
    const owner = new RequestGeneration();
    let displayed = "";
    const a = deferred<string>();
    const b = deferred<string>();
    const aToken = owner.begin();
    const bToken = owner.begin();
    const apply = async (request: Promise<string>, token: number) => {
      const value = await request;
      if (owner.isCurrent(token)) displayed = value;
    };

    const aWork = apply(a.promise, aToken);
    const bWork = apply(b.promise, bToken);
    b.resolve("company B");
    await bWork;
    a.resolve("company A");
    await aWork;
    assert.equal(displayed, "company B");
  });

  it("keeps newer report, error, and loading state when an old refresh fails", async () => {
    const owner = new RequestGeneration();
    let loadingOwner: number | null = null;
    let error: string | null = null;
    const old = deferred<string>();
    const oldToken = owner.begin();
    loadingOwner = oldToken;
    const newToken = owner.begin();
    loadingOwner = newToken;
    let report = "company B report";

    old.reject(new Error("late company A error"));
    await old.promise.catch(() => {
      if (owner.isCurrent(oldToken)) {
        error = "old request failed";
        loadingOwner = null;
      }
    });
    assert.equal(loadingOwner, newToken);
    assert.equal(error, null);
    assert.equal(report, "company B report");
  });

  it("invalidates pending reads after unmount or company-context cleanup", () => {
    const owner = new RequestGeneration();
    const token = owner.begin();
    owner.invalidate();
    assert.equal(owner.isCurrent(token), false);
  });

  it("rejects a diagnostic or preview result that arrives after a company switch", async () => {
    for (const requestKind of ["diagnostic", "preview"]) {
      const owner = new RequestGeneration();
      let result: string | null = null;
      const response = deferred<string>();
      const token = owner.begin();
      const work = response.promise.then((value) => {
        if (owner.isCurrent(token)) result = value;
      });
      owner.begin(); // company B takes ownership
      response.resolve(`${requestKind} for company A`);
      await work;
      assert.equal(result, null);
    }
  });

  it("does not let a stale notification poll replace the active company's unread count", async () => {
    const owner = new RequestGeneration();
    let unreadCount = 2;
    const companyA = deferred<number>();
    const tokenA = owner.begin();
    const pollA = companyA.promise.then((count) => {
      if (owner.isCurrent(tokenA)) unreadCount = count;
    });
    owner.begin();
    unreadCount = 1;
    companyA.resolve(99);
    await pollA;
    assert.equal(unreadCount, 1);
  });

  it("lets the newest company-list lookup own state when lookups finish out of order", async () => {
    const owner = new RequestGeneration();
    let companies: string[] = [];
    const first = deferred<string[]>();
    const second = deferred<string[]>();
    const firstToken = owner.begin();
    const secondToken = owner.begin();
    const apply = async (request: Promise<string[]>, token: number) => {
      const value = await request;
      if (owner.isCurrent(token)) companies = value;
    };
    const firstWork = apply(first.promise, firstToken);
    const secondWork = apply(second.promise, secondToken);
    second.resolve(["B"]);
    await secondWork;
    first.resolve(["A"]);
    await firstWork;
    assert.deepEqual(companies, ["B"]);
  });
});
