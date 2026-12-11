# SriLekh GST — Round 2.5.3 Frontend Dependency Security Audit

**Repository:** `prakhar2207/Vouch`  
**Branch:** `feat/gst-unified-workspace`  
**Pre-Remediation Commit:** `ae3688895d194185d1871885783328de4a30b9a8`  
**Audit Command:** `npm audit --package-lock-only --omit=dev --json`

---

## Findings Identified

| Package | Advisory / GHSA | Severity | Affected Range | Patched Version | Direct / Transitive | Parent Dependency Chain | Production Bundle? | Reachability in SriLekh |
|---|---|---|---|---|---|---|---|---|
| `dompurify` | `GHSA-qm7q-q8h9-jg8q` (`CWE-79`, `CWE-1336`, CVSS 6.1), `GHSA-hrxw-jjj6-2g2j` (`CWE-79`, `CWE-1336`) | **High** | `<=3.4.18` (`<3.5.0`) | `3.5.1` (`>=3.5.0`) | Transitive (`overrides` pinned `^3.4.17`) | `jspdf@4.2.1` (`optionalDependencies`: `dompurify: ^3.3.1`) -> `dompurify@3.4.17` | Yes (client PDF export when `jspdf.html()` is used) | `SAFE_FOR_TEMPLATES` bypass on reparsed HTML; upgrading `dompurify` to `3.5.1` eliminates exposure without changing `jspdf`. |
| `minimatch` | `GHSA-3924-r96c-gp9w` (`CWE-1321`, CVSS 3.7) | **Low** | `11.0.6 - 11.0.9` | `11.0.10` (`>=11.0.10`) | Transitive (`overrides.glob.minimatch` pinned `^11.0.8`) | `@serwist/next@9.5.13` -> `glob` (overridden `^14.0.6`) -> `minimatch@11.0.8` | Build-time (`@serwist/next` / `glob`) | Cache-key weighting bypass in `minimatch`; upgrading `overrides.glob.minimatch` to `^11.0.10` eliminates exposure. |
