import hashlib
import os
import unittest
import uuid

from django.test import TestCase

from apps.accounting.services.statement_storage_service import (
    StatementStorageNotFoundError,
    StatementStorageService,
)


@unittest.skipUnless(
    os.environ.get("RUN_LIVE_S3_STORAGE_TESTS") == "1",
    "Live S3/R2 provider credentials not configured (set RUN_LIVE_S3_STORAGE_TESTS=1 with non-prod bucket).",
)
class LiveS3CompatibleStorageIntegrationTests(TestCase):
    """
    Real non-production S3/R2 integration test (runs only when RUN_LIVE_S3_STORAGE_TESTS=1).
    Uses synthetic files under an isolated test prefix and deletes test objects on cleanup.
    """

    def test_live_s3_upload_download_checksum_and_delete(self):
        company_id = f"live-test-{uuid.uuid4()}"
        samples = [
            ("stmt.csv", b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-1,Test,100.00,0.00\n"),
            ("stmt.xlsx", b"PK\x03\x04synthetic-xlsx-payload"),
            ("stmt.pdf", b"%PDF-1.4\n%synthetic-pdf-payload\n"),
        ]
        for fname, payload in samples:
            batch_id = str(uuid.uuid4())
            saved = StatementStorageService.save_statement_bytes(
                company_id=company_id,
                batch_id=batch_id,
                filename=fname,
                raw_bytes=payload,
                backend_override=StatementStorageService.BACKEND_S3,
            )
            self.addCleanup(
                lambda b=saved["storage_backend"], k=saved["storage_key"]: StatementStorageService.delete_object_best_effort(b, k)
            )
            downloaded = StatementStorageService.read_raw_bytes_from_location(
                saved["storage_backend"], saved["storage_key"]
            )
            self.assertEqual(downloaded, payload)
            self.assertEqual(hashlib.sha256(downloaded).hexdigest(), saved["file_hash"])

            StatementStorageService.delete_object_best_effort(saved["storage_backend"], saved["storage_key"])
            with self.assertRaises(StatementStorageNotFoundError):
                StatementStorageService.read_raw_bytes_from_location(saved["storage_backend"], saved["storage_key"])
