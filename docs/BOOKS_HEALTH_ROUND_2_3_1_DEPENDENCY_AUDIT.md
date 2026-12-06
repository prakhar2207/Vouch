# Round 2.3.1 Dependency Audit

**Decision:** CONDITIONAL PASS — the identified development dependency finding is removed locally; exact-head GitHub CI is still required before release clearance.
**Baseline:** `b021b34309538be45794081685b800e922eff81f` (original Round 2.3 head)
**Current target main at review:** `4dbac9d82c5b66b95d44f10de8d7667ea4400ccb`
**Candidate source before this remediation commit:** `b021b34309538be45794081685b800e922eff81f`
**Review date:** 2026-12-06

## Finding and dependency path

The prior Round 2.3 audit reported one HIGH finding for `tar@7.5.24`. The matching official GitHub advisory is [GHSA-72fp-85cc-g945 / CVE-2026-140241](https://github.com/advisories/GHSA-72fp-85cc-g945): High (CVSS 7.1), affected `>=7.5.22 <8.0.0`, patched in `8.0.0`. The vulnerable path is an uncaught process crash while asynchronously listing/extracting a crafted zstd archive on Node releases without native zstd support.

Dependency chain before remediation:

```
frontend (dev dependency)
└── @capacitor/cli@8.6.3
    └── tar@7.5.24 (range ^7.5.3)
```

There was one installed `tar` version. Capacitor CLI uses `tar.extract({file, cwd})` to unpack its CLI template archive. This is reachable in development/build/Android tooling, not in SriLekh's normal server/browser runtime. It is not sourced from a SriLekh user's archive, but remains relevant to CI and package tooling and was not waived as harmless.

Official advisory: [GHSA-72fp-85cc-g945](https://github.com/advisories/GHSA-72fp-85cc-g945). The upstream [tar v8 migration notes](https://github.com/isaacs/node-tar#migration-from-version-7) document Node.js 22+ and promise-based `extract`; the CLI's actual call uses the same promise API and `file`/`cwd` options.

## Remediation

Added a narrowly scoped npm override under `@capacitor/cli` to resolve only its transitive `tar` to `8.1.3`. The root direct dependency and unrelated packages were not upgraded. The repository's CI pins Node 22; local verification used Node `v24.22.1`. `npx cap sync android` succeeded with the override.

The lockfile now resolves:

```
@capacitor/cli@8.6.3
└── tar@8.1.3 (overridden; engines >=22)
```

The lockfile diff removes tar 7's four transitive package records and changes the tar resolution/integrity/engine entry. No application runtime dependency was added.

## Audit evidence

| Command | Result |
|---|---|
| Baseline report at `b021b34` | 1 HIGH finding reported for `tar@7.5.24`; original raw JSON was not retained |
| `npm ci` after remediation | PASS; 558 packages installed; npm reported 0 vulnerabilities |
| `npm ls tar --all` | PASS; exactly `tar@8.1.3`, overridden under `@capacitor/cli@8.6.3` |
| `npm explain tar` | PASS; confirms the sole path through dev-only Capacitor CLI |
| `npm audit --json` | PASS; 0 info/low/moderate/high/critical, 654 dependency graph entries |
| `npm audit --omit=dev` | PASS; 0 vulnerabilities (also the exact frontend CI audit command) |

No audit check was disabled and no advisory was excluded. The lockfile was regenerated, then a clean `npm ci` succeeded.

## Remaining limitation

These are local checks on the proposed dependency tree. GitHub Actions has not yet run on the new commit. The dependency gate is **NOT VERIFIED for the final pushed SHA** until exact-head CI completes. The original `b021b34` CI result is not used as evidence for the dependency change.
