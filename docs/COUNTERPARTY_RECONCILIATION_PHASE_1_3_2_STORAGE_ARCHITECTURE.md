# Counterparty Reconciliation — Phase 1.3.2 Storage Architecture

## 1. Architecture Comparison
| Criterion | Option A: Render Persistent Disk | Option B: Private Object Storage (S3 / R2 via `boto3`) |
|---|---|---|
| **Multi-instance / Web + Worker** | Single-instance only; cannot be shared across `web` + `worker` Render services | Full multi-instance & `web` + `worker` shared access |
| **Durability & Versioning** | Tied to single disk + manual Render snapshots | 11 9s durability, server-side encryption (AES256), bucket versioning |
| **Existing Dependencies** | Requires Render `disks:` paid add-on & instance pinning | `boto3` already in `requirements.txt`; `AWS_*` settings already in `config/settings.py` |
| **Security** | OS filesystem permissions | Private bucket, IAM credentials, zero public URLs, Django-authorized streaming |

## 2. Selected Architecture
**Dedicated `StatementStorageService`** ([`statement_storage_service.py`](../apps/accounting/services/statement_storage_service.py)) supporting:
1. **`S3_PRIVATE` (Recommended Production):** Private S3/R2-compatible bucket via `boto3` (`ServerSideEncryption="AES256"`), zero public URLs, SHA-256 verified on write and read.
2. **`PERSISTENT_DISK` (Alternative):** Explicit mounted disk path `STATEMENT_RECON_STORAGE_ROOT` (separate from ephemeral `MEDIA_ROOT`).
3. **`LOCAL_EPHEMERAL` (Dev/Test Only):** Default in local dev/test; **fails closed (`503`)** when `STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True` (default in `production`).

Profile images, bank statements, GST files, and unrelated uploads are **untouched**.
