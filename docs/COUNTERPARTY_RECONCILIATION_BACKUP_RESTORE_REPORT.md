# Counterparty Reconciliation — Backup & Restore Report

## 1. Coordinated Recovery Relationship
`StatementImportBatch` in PostgreSQL stores `storage_backend`, `storage_key`, and `file_hash` (SHA-256). Database backups alone cannot recover original statement files if the storage backend is wiped; PostgreSQL PITR/dump and storage bucket/disk snapshots must be restored to a consistent point in time.

## 2. Synthetic Restore Test (Verified)
- Tested in `CounterpartyStatementStorageTests.test_idempotent_migration_repair_and_coordinated_backup_restore`:
  1. Uploaded synthetic statement and migrated to `PERSISTENT_DISK`.
  2. Copied disk snapshot to backup directory, wiped `PERSISTENT_DISK` (verified download returns `404`).
  3. Restored disk snapshot, verified authorized download returns `200` with exact original bytes and SHA-256 match, and `repair_statement_storage` reports `missing=0 checksum_mismatch=0`.
