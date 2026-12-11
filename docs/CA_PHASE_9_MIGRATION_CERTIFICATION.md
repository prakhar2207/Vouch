# CA Phase 9 — Migration Certification

## Status: **PARTIAL** *(Static consistency & SQLite migration execution verified; live PostgreSQL migration execution blocked)*

## 1. Migration Consistency Check
- **Command:** `manage.py makemigrations --check --dry-run`
- **Result:** `No changes detected` (exit code `0`).

## 2. Phase 8 Migration Inspection (`0004_alter_taxworkspace_unique_together_and_more.py`)
- **Dependency:** `('ca_practice', '0003_compliancerule_breakglassaccessrecord_and_more')`
- **Operations:**
  1. Drops prior `unique_together` on `TaxWorkspace`.
  2. Adds `period_regime` (`NEW_ACT_TAX_YEAR` | `OLD_ACT_ASSESSMENT_YEAR`, `db_index=True`, `default='NEW_ACT_TAX_YEAR'`).
  3. Restores `unique_together` as `('engagement', 'tax_year', 'period_regime', 'form_code')`, preventing FY 2025–26 / AY 2026–27 from colliding with Tax Year 2026–27.
- **Safety:** Non-destructive, reversible (`RemoveField` + `AlterUniqueTogether`), and cleanly applied during test DB creation (`0001`–`0004`).
