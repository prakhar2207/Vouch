import hashlib
import logging
import os
import re
from typing import Any, Dict, Optional, Tuple

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger("apps.accounting.statement_storage")


class StatementStorageError(Exception):
    """Base error for counterparty statement storage operations."""


class StatementStorageUnavailableError(StatementStorageError):
    """Raised when durable storage is required or the configured backend is unavailable."""


class StatementStorageNotFoundError(StatementStorageError):
    """Raised when the stored statement object cannot be found."""


class StatementStorageCorruptionError(StatementStorageError):
    """Raised when a stored statement fails SHA-256 integrity verification."""


def _validate_rel_key(key: str) -> str:
    if not key or not isinstance(key, str):
        raise StatementStorageNotFoundError("Missing statement storage key.")
    norm = key.replace("\\", "/")
    if "\x00" in norm or norm.startswith("/") or ".." in norm.split("/"):
        raise StatementStorageNotFoundError("Unsafe statement storage key rejected.")
    return norm


def _safe_filename(filename: str) -> str:
    base = os.path.basename(filename or "statement")
    return re.sub(r"[^A-Za-z0-9._-]", "_", base)[:120] or "statement"


class StatementStorageService:
    """
    Dedicated private storage abstraction for Counterparty Statement Reconciliation source files.
    Supports:
      - S3_PRIVATE (`STATEMENT_RECON_STORAGE_BACKEND='s3'`)
      - PERSISTENT_DISK (`STATEMENT_RECON_STORAGE_BACKEND='disk'`)
      - LOCAL_EPHEMERAL (`STATEMENT_RECON_STORAGE_BACKEND='local'`, dev/test only)
    Never exposes public URLs; every download is authorized by Django and verified by SHA-256.
    """

    BACKEND_S3 = "S3_PRIVATE"
    BACKEND_DISK = "PERSISTENT_DISK"
    BACKEND_LOCAL = "LOCAL_EPHEMERAL"

    @classmethod
    def resolve_backend_config(cls) -> Tuple[str, bool, Optional[str]]:
        mode = (getattr(settings, "STATEMENT_RECON_STORAGE_BACKEND", "local") or "local").strip().lower()
        if mode in ("s3", "s3_private", "r2"):
            bucket = getattr(settings, "STATEMENT_RECON_S3_BUCKET", None) or getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
            if not bucket:
                return cls.BACKEND_S3, True, "STATEMENT_RECON_S3_BUCKET is not configured for S3_PRIVATE backend."
            return cls.BACKEND_S3, True, None
        if mode in ("disk", "persistent_disk"):
            root = getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", "") or ""
            if not root:
                return cls.BACKEND_DISK, True, "STATEMENT_RECON_STORAGE_ROOT is not configured for PERSISTENT_DISK backend."
            return cls.BACKEND_DISK, True, None
        return cls.BACKEND_LOCAL, False, None

    @classmethod
    def assert_durable_ready(cls) -> Tuple[str, bool]:
        backend, is_durable, cfg_err = cls.resolve_backend_config()
        require_durable = bool(getattr(settings, "STATEMENT_RECON_REQUIRE_DURABLE_STORAGE", False))
        if cfg_err:
            logger.error("Statement storage configuration invalid (backend=%s): %s", backend, cfg_err)
            raise StatementStorageUnavailableError(cfg_err)
        if require_durable and not is_durable:
            msg = (
                "Durable private storage is required in this environment "
                "(STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True), but backend resolved to LOCAL_EPHEMERAL. "
                "Configure S3_PRIVATE or PERSISTENT_DISK."
            )
            logger.error("Statement upload blocked: %s", msg)
            raise StatementStorageUnavailableError(msg)
        return backend, is_durable

    @staticmethod
    def _get_s3_client():
        boto_cfg = BotoConfig(
            signature_version="s3v4",
            connect_timeout=10,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": getattr(settings, "STATEMENT_RECON_S3_ADDRESSING_STYLE", "auto") or "auto"},
        )
        kwargs: Dict[str, Any] = {
            "region_name": getattr(settings, "AWS_S3_REGION_NAME", "ap-south-1") or "ap-south-1",
            "config": boto_cfg,
        }
        ak = getattr(settings, "AWS_ACCESS_KEY_ID", None)
        sk = getattr(settings, "AWS_SECRET_ACCESS_KEY", None)
        if ak and sk:
            kwargs["aws_access_key_id"] = ak
            kwargs["aws_secret_access_key"] = sk
        endpoint = getattr(settings, "STATEMENT_RECON_S3_ENDPOINT_URL", None)
        if endpoint:
            kwargs["endpoint_url"] = endpoint
        return boto3.client("s3", **kwargs)

    @classmethod
    def build_object_key(cls, backend: str, company_id, batch_id, filename: str) -> str:
        safe_name = _safe_filename(filename)
        if backend == cls.BACKEND_S3:
            prefix = (getattr(settings, "STATEMENT_RECON_S3_PREFIX", "private/statement_reconciliations") or "private/statement_reconciliations").strip("/")
            return f"{prefix}/{company_id}/{batch_id}/{safe_name}"
        return f"statement_reconciliations/{company_id}/{batch_id}/{safe_name}"

    @classmethod
    def _disk_abs_path(cls, root_dir: str, rel_key: str) -> str:
        safe_rel = _validate_rel_key(rel_key)
        root_abs = os.path.abspath(root_dir)
        target_abs = os.path.abspath(os.path.join(root_abs, safe_rel))
        if not target_abs.startswith(root_abs + os.sep) and target_abs != root_abs:
            raise StatementStorageNotFoundError("Path traversal outside storage root rejected.")
        return target_abs

    @classmethod
    def save_statement_bytes(
        cls,
        company_id,
        batch_id,
        filename: str,
        raw_bytes: bytes,
        backend_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        if backend_override:
            backend = backend_override
        else:
            backend, _ = cls.assert_durable_ready()

        expected_hash = hashlib.sha256(raw_bytes).hexdigest()
        key = cls.build_object_key(backend, company_id, batch_id, filename)

        try:
            if backend == cls.BACKEND_S3:
                bucket = getattr(settings, "STATEMENT_RECON_S3_BUCKET", None) or getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
                if not bucket:
                    raise StatementStorageUnavailableError("Missing S3 bucket configuration.")
                client = cls._get_s3_client()
                put_kwargs: Dict[str, Any] = {
                    "Bucket": bucket,
                    "Key": key,
                    "Body": raw_bytes,
                    "Metadata": {"company_id": str(company_id), "batch_id": str(batch_id), "sha256": expected_hash},
                }
                sse = getattr(settings, "STATEMENT_RECON_S3_SSE", "AES256")
                if sse and str(sse).strip().lower() not in ("none", "off", "false", ""):
                    put_kwargs["ServerSideEncryption"] = str(sse).strip()
                client.put_object(**put_kwargs)
                # Verify destination bytes checksum immediately after upload
                obj = client.get_object(Bucket=bucket, Key=key)
                dest_bytes = obj["Body"].read()
            elif backend == cls.BACKEND_DISK:
                root = getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", "")
                if not root:
                    raise StatementStorageUnavailableError("Missing STATEMENT_RECON_STORAGE_ROOT.")
                abs_path = cls._disk_abs_path(root, key)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, "wb") as fh:
                    fh.write(raw_bytes)
                with open(abs_path, "rb") as fh:
                    dest_bytes = fh.read()
            else:
                abs_path = cls._disk_abs_path(settings.MEDIA_ROOT, key)
                os.makedirs(os.path.dirname(abs_path), exist_ok=True)
                with open(abs_path, "wb") as fh:
                    fh.write(raw_bytes)
                with open(abs_path, "rb") as fh:
                    dest_bytes = fh.read()
        except (BotoCoreError, ClientError, OSError, ValueError) as exc:
            logger.error("Statement upload storage failure (backend=%s company_id=%s batch_id=%s): %s", backend, company_id, batch_id, exc)
            raise StatementStorageUnavailableError(f"Statement storage backend unavailable: {exc}") from exc

        actual_hash = hashlib.sha256(dest_bytes).hexdigest()
        if actual_hash != expected_hash:
            cls.delete_object_best_effort(backend, key)
            logger.error("Statement upload checksum mismatch (backend=%s company_id=%s batch_id=%s)", backend, company_id, batch_id)
            raise StatementStorageCorruptionError("Uploaded statement failed destination SHA-256 verification.")

        logger.info("Statement upload stored & verified (backend=%s company_id=%s batch_id=%s size=%s)", backend, company_id, batch_id, len(raw_bytes))
        return {
            "storage_backend": backend,
            "storage_key": key,
            "storage_path": key,
            "file_hash": expected_hash,
            "file_size": len(raw_bytes),
        }

    @classmethod
    def read_raw_bytes_from_location(cls, backend: str, key: str) -> bytes:
        safe_key = _validate_rel_key(key)
        try:
            if backend == cls.BACKEND_S3:
                bucket = getattr(settings, "STATEMENT_RECON_S3_BUCKET", None) or getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
                if not bucket:
                    raise StatementStorageUnavailableError("Missing S3 bucket configuration.")
                client = cls._get_s3_client()
                obj = client.get_object(Bucket=bucket, Key=safe_key)
                return obj["Body"].read()
            elif backend == cls.BACKEND_DISK:
                root = getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", "")
                if not root:
                    raise StatementStorageUnavailableError("Missing STATEMENT_RECON_STORAGE_ROOT.")
                abs_path = cls._disk_abs_path(root, safe_key)
                if not os.path.exists(abs_path):
                    raise StatementStorageNotFoundError("Stored file missing from persistent disk.")
                with open(abs_path, "rb") as fh:
                    return fh.read()
            else:
                abs_path = cls._disk_abs_path(settings.MEDIA_ROOT, safe_key)
                if not os.path.exists(abs_path):
                    raise StatementStorageNotFoundError("Stored file missing from local storage.")
                with open(abs_path, "rb") as fh:
                    return fh.read()
        except (StatementStorageError,):
            raise
        except ClientError as exc:
            code = (exc.response or {}).get("Error", {}).get("Code", "")
            if code in ("NoSuchKey", "404", "NotFound"):
                raise StatementStorageNotFoundError("Stored file not found in object storage.") from exc
            raise StatementStorageUnavailableError(f"Object storage read failure: {exc}") from exc
        except (BotoCoreError, OSError, ValueError) as exc:
            raise StatementStorageUnavailableError(f"Storage read failure: {exc}") from exc

    @classmethod
    def read_and_verify_statement_bytes(cls, batch, update_status: bool = True) -> bytes:
        key = batch.storage_key or batch.storage_path
        backend = batch.storage_backend or cls.BACKEND_LOCAL
        try:
            data = cls.read_raw_bytes_from_location(backend, key)
        except StatementStorageNotFoundError:
            logger.warning("Missing statement source file (batch_id=%s company_id=%s backend=%s)", batch.id, batch.company_id, backend)
            if update_status and batch.file_availability != "MISSING":
                batch.file_availability = "MISSING"
                batch.save(update_fields=["file_availability"])
            raise

        actual_hash = hashlib.sha256(data).hexdigest()
        if batch.file_hash and actual_hash != batch.file_hash:
            logger.error("Statement checksum mismatch on read (batch_id=%s company_id=%s)", batch.id, batch.company_id)
            if update_status and batch.file_availability != "CHECKSUM_MISMATCH":
                batch.file_availability = "CHECKSUM_MISMATCH"
                batch.save(update_fields=["file_availability"])
            raise StatementStorageCorruptionError("Stored statement failed SHA-256 integrity verification.")

        if update_status:
            batch.last_verified_at = timezone.now()
            if batch.file_availability in ("MISSING", "CHECKSUM_MISMATCH"):
                batch.file_availability = "AVAILABLE"
            batch.save(update_fields=["last_verified_at", "file_availability"])
        return data

    @classmethod
    def delete_object_best_effort(cls, backend: str, key: str) -> None:
        if not key:
            return
        try:
            safe_key = _validate_rel_key(key)
            if backend == cls.BACKEND_S3:
                bucket = getattr(settings, "STATEMENT_RECON_S3_BUCKET", None) or getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
                if bucket:
                    cls._get_s3_client().delete_object(Bucket=bucket, Key=safe_key)
            elif backend == cls.BACKEND_DISK:
                root = getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", "")
                if root:
                    p = cls._disk_abs_path(root, safe_key)
                    if os.path.exists(p):
                        os.remove(p)
            else:
                p = cls._disk_abs_path(settings.MEDIA_ROOT, safe_key)
                if os.path.exists(p):
                    os.remove(p)
        except Exception as exc:
            logger.warning("Best-effort storage cleanup failed (backend=%s): %s", backend, exc)

    @classmethod
    def check_storage_health(cls, company=None) -> Dict[str, Any]:
        from apps.accounting.statement_recon_models import StatementImportBatch

        backend, is_durable, cfg_err = cls.resolve_backend_config()
        require_durable = bool(getattr(settings, "STATEMENT_RECON_REQUIRE_DURABLE_STORAGE", False))
        rw_ok = False
        available = False
        probe_error = cfg_err

        if not cfg_err:
            try:
                if backend == cls.BACKEND_S3:
                    bucket = getattr(settings, "STATEMENT_RECON_S3_BUCKET", None) or getattr(settings, "AWS_STORAGE_BUCKET_NAME", None)
                    cls._get_s3_client().head_bucket(Bucket=bucket)
                    available = True
                    rw_ok = True
                elif backend == cls.BACKEND_DISK:
                    root = getattr(settings, "STATEMENT_RECON_STORAGE_ROOT", "")
                    os.makedirs(root, exist_ok=True)
                    available = os.path.isdir(root) and os.access(root, os.W_OK | os.R_OK)
                    rw_ok = available
                else:
                    os.makedirs(settings.MEDIA_ROOT, exist_ok=True)
                    available = os.path.isdir(settings.MEDIA_ROOT) and os.access(settings.MEDIA_ROOT, os.W_OK | os.R_OK)
                    rw_ok = available
            except Exception as exc:
                probe_error = str(exc)

        qs = StatementImportBatch.objects.exclude(file_type="MANUAL")
        if company is not None:
            qs = qs.filter(company=company)

        return {
            "configured_backend": backend,
            "is_durable": is_durable,
            "durable_storage_required": require_durable,
            "healthy_for_production": bool(is_durable and available and rw_ok),
            "storage_available": available,
            "read_write_ok": rw_ok,
            "probe_error": probe_error,
            "total_batches": qs.count(),
            "missing_files_count": qs.filter(file_availability="MISSING").count(),
            "checksum_mismatches_count": qs.filter(file_availability="CHECKSUM_MISMATCH").count(),
            "pending_migration_count": qs.filter(storage_backend=cls.BACKEND_LOCAL).count(),
        }
