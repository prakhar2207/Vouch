# SriLekh GST — Round 2.6 Test Evidence

**Branch:** `feat/gst-unified-workspace`  
**Verified Commit SHA:** `803b82ec4f6c1fbdc64c2bc67055a1c301ef7824`  
**CI Run:** `Stage Verification CI` Run `47663518332`

---

## 1. Evidence Distinction

| Layer | Implemented in Source | Tested Locally | Tested in CI (PG16) | Tested Against Live Provider Sandbox | Tested in Isolated Staging | Production Authorized |
|---|---|---|---|---|---|---|
| Dependency Audit (`npm audit --omit=dev`) | Yes | Yes (`0` vulns) | **PASS** (`146126199719`) | N/A | No | N/A |
| GSTR-1 & GSTR-3B Preparation + Draft OCC | Yes | Yes (SQLite) | **PASS** (`146126200041`) | No | No | Pending merge |
| Filing Lifecycle, Feature Flag & EVC Security | Yes | Yes (`5/5` + `1` PG skip) | **PASS** (`146126200041`, mocked EVC adapter) | **NOT VERIFIED** (no live EVC entitlement) | **NOT VERIFIED** | **NOT AUTHORIZED** (`GST_ENABLE_LIVE_EVC_FILING=False`) |
| DSC Signing | Blocked (`400 DSC_UNAVAILABLE`) | Yes | **PASS** | **NOT AVAILABLE** | **NOT AVAILABLE** | **NOT AVAILABLE** |

---

## 2. CI Run `47663518332` Exact Results

- **`GST Unified Workspace & Concurrency (PG16)` (`146126200041`):** **SUCCESS**
  - Fresh migrations including `gst.0032_gstfilingoperation` applied cleanly on `PostgreSQL 16.16`.
  - `Ran 48 tests in 30.774s — OK` (`apps.gst.tests_unified_workspace`, `apps.gst.tests_round2_4_7_gstr2b_sync`, `apps.gst.tests_round2_compliance`, `apps.gst.tests_round2_5_2_pg_concurrency`, `apps.gst.tests_round2_6_filing_lifecycle` including `test_concurrent_evc_verification_only_one_files`).
- **`Frontend Audit/Tests & Unsigned Android AAB/APK Compile (JDK 21 + SDK 36)` (`146126199719`):** **SUCCESS** (`npm audit --omit=dev`, `tsc --noEmit`, `npm test`, `npm run build`, `cap sync android`, `./gradlew assembleDebug bundleRelease`).
- **`Backend Audit, PG18 Binary DR & Redis/Celery Worker` (`146126199955`):** **SUCCESS**.
