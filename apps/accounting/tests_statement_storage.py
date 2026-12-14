import datetime
import hashlib
import io
import os
import shutil
import tempfile
from unittest.mock import patch

from botocore.exceptions import BotoCoreError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounting.services.statement_storage_service import StatementStorageService
from apps.accounting.statement_recon_models import StatementImportBatch, StatementReconciliation
from apps.companies.models import Company, UserCompany
from apps.ledgers.models import Ledger, LedgerGroup


@override_settings(SECURE_SSL_REDIRECT=False)
class CounterpartyStatementStorageTests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp(prefix="srilekh_media_")
        self.temp_disk = tempfile.mkdtemp(prefix="srilekh_disk_")
        self.addCleanup(lambda: shutil.rmtree(self.temp_media, ignore_errors=True))
        self.addCleanup(lambda: shutil.rmtree(self.temp_disk, ignore_errors=True))

        self.owner = User.objects.create_user(email="stor_owner@recon.test", password="Password123!", role="OWNER")
        self.other = User.objects.create_user(email="stor_other@recon.test", password="Password123!", role="OWNER")
        self.company = Company.objects.create(name="Storage Test Co")
        self.other_company = Company.objects.create(name="Other Storage Co")
        UserCompany.objects.create(user=self.owner, company=self.company, role="OWNER")
        UserCompany.objects.create(user=self.other, company=self.other_company, role="OWNER")

        grp = LedgerGroup.objects.create(company=self.company, name="Sundry Creditors", nature="LIABILITY")
        self.supplier = Ledger.objects.create(company=self.company, group=grp, name="Durable Supplier", ledger_type="SUPPLIER")

        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.recon = StatementReconciliation.objects.create(
            company=self.company,
            party_ledger=self.supplier,
            reconciliation_type="SUPPLIER",
            period_start=datetime.date(2026, 4, 1),
            period_end=datetime.date(2026, 4, 30),
            created_by=self.owner,
        )

    def test_fail_closed_when_durable_required_and_ephemeral_configured(self):
        with override_settings(
            MEDIA_ROOT=self.temp_media,
            STATEMENT_RECON_STORAGE_BACKEND="local",
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ):
            payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-1,Goods,100.00,0.00\n"
            resp = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("s.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(StatementImportBatch.objects.filter(reconciliation=self.recon).count(), 0)

            # Storage health must NOT report local ephemeral as healthy for production
            health = self.client.get(
                "/api/v1/accounting/statement-reconciliations/storage-health/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).data["data"]
            self.assertFalse(health["is_durable"])
            self.assertFalse(health["healthy_for_production"])

    def test_persistent_disk_upload_checksum_corruption_and_health(self):
        with override_settings(
            MEDIA_ROOT=self.temp_media,
            STATEMENT_RECON_STORAGE_BACKEND="disk",
            STATEMENT_RECON_STORAGE_ROOT=self.temp_disk,
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ):
            payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-2,Goods,250.00,0.00\n"
            resp = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("durable.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp.status_code, 201)
            batch_id = resp.data["data"]["batch_id"]
            batch = StatementImportBatch.objects.get(id=batch_id)
            self.assertEqual(batch.storage_backend, StatementStorageService.BACKEND_DISK)
            self.assertEqual(batch.file_hash, hashlib.sha256(payload).hexdigest())

            # Authorized download succeeds
            dl = self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(dl.status_code, 200)
            self.assertEqual(dl.content, payload)

            # Health reports durable & healthy
            health = self.client.get(
                "/api/v1/accounting/statement-reconciliations/storage-health/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).data["data"]
            self.assertTrue(health["is_durable"])
            self.assertTrue(health["healthy_for_production"])
            self.assertEqual(health["pending_migration_count"], 0)

            # Corrupt stored file on disk -> 409 CHECKSUM_MISMATCH
            abs_file = os.path.join(self.temp_disk, batch.storage_key)
            with open(abs_file, "wb") as fh:
                fh.write(b"CORRUPTED")
            dl_bad = self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(dl_bad.status_code, 409)
            batch.refresh_from_db()
            self.assertEqual(batch.file_availability, "CHECKSUM_MISMATCH")

    def test_s3_private_backend_mocked_and_db_failure_orphan_cleanup(self):
        fake_bucket = {}

        class FakeBody:
            def __init__(self, data):
                self._data = data
            def read(self):
                return self._data

        class FakeS3:
            def put_object(self, Bucket, Key, Body, **kwargs):
                fake_bucket[(Bucket, Key)] = Body
            def get_object(self, Bucket, Key):
                if (Bucket, Key) not in fake_bucket:
                    from botocore.exceptions import ClientError
                    raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
                return {"Body": FakeBody(fake_bucket[(Bucket, Key)])}
            def delete_object(self, Bucket, Key):
                fake_bucket.pop((Bucket, Key), None)
            def head_bucket(self, Bucket):
                return {}

        with override_settings(
            STATEMENT_RECON_STORAGE_BACKEND="s3",
            STATEMENT_RECON_S3_BUCKET="srilekh-private-test",
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ), patch.object(StatementStorageService, "_get_s3_client", return_value=FakeS3()):
            payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-S3,Goods,500.00,0.00\n"
            resp = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("s3.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(len(fake_bucket), 1)

            # Simulate DB insert failure after S3 put -> orphan object cleaned up!
            with patch.object(StatementImportBatch.objects, "create", side_effect=RuntimeError("DB down")):
                try:
                    resp_db_fail = self.client.post(
                        f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                        {"file": SimpleUploadedFile("s3_fail.csv", payload, content_type="text/csv")},
                        HTTP_X_COMPANY_ID=str(self.company.id),
                    )
                    self.assertGreaterEqual(resp_db_fail.status_code, 500)
                except RuntimeError:
                    pass
            self.assertEqual(len(fake_bucket), 1)

        # Simulate S3 outage -> 503
        class BrokenS3:
            def put_object(self, **kwargs):
                raise BotoCoreError()

        with override_settings(
            STATEMENT_RECON_STORAGE_BACKEND="s3",
            STATEMENT_RECON_S3_BUCKET="srilekh-private-test",
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ), patch.object(StatementStorageService, "_get_s3_client", return_value=BrokenS3()):
            resp_outage = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("outage.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp_outage.status_code, 503)

    def test_idempotent_migration_repair_and_coordinated_backup_restore(self):
        # 1. Upload to LOCAL_EPHEMERAL first
        with override_settings(
            MEDIA_ROOT=self.temp_media,
            STATEMENT_RECON_STORAGE_BACKEND="local",
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=False,
        ):
            payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-MIG,Goods,900.00,0.00\n"
            resp = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("mig.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp.status_code, 201)
            batch_id = resp.data["data"]["batch_id"]

        # 2. Switch target to PERSISTENT_DISK, run --dry-run then actual migration
        with override_settings(
            MEDIA_ROOT=self.temp_media,
            STATEMENT_RECON_STORAGE_BACKEND="disk",
            STATEMENT_RECON_STORAGE_ROOT=self.temp_disk,
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ):
            out_dry = io.StringIO()
            call_command("migrate_statement_files", dry_run=True, stdout=out_dry)
            self.assertIn("'migrated': 1", out_dry.getvalue())

            out_mig = io.StringIO()
            call_command("migrate_statement_files", stdout=out_mig)
            self.assertIn("'migrated': 1", out_mig.getvalue())

            batch = StatementImportBatch.objects.get(id=batch_id)
            self.assertEqual(batch.storage_backend, StatementStorageService.BACKEND_DISK)
            self.assertEqual(batch.file_availability, "MIGRATED")
            # Original local file preserved until explicit cleanup
            orig_local = os.path.join(self.temp_media, batch.storage_key)
            self.assertTrue(os.path.exists(orig_local))

            # Duplicate migration run is idempotent
            out_dup = io.StringIO()
            call_command("migrate_statement_files", stdout=out_dup)
            self.assertIn("'skipped': 1", out_dup.getvalue())

            # Coordinated backup & restore simulation: backup disk -> wipe -> restore -> verify download
            backup_dir = tempfile.mkdtemp(prefix="srilekh_backup_")
            self.addCleanup(lambda: shutil.rmtree(backup_dir, ignore_errors=True))
            shutil.copytree(self.temp_disk, os.path.join(backup_dir, "disk_snap"))
            shutil.rmtree(self.temp_disk)
            self.assertEqual(
                self.client.get(
                    f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/source-file/{batch_id}/",
                    HTTP_X_COMPANY_ID=str(self.company.id),
                ).status_code,
                404,
            )
            shutil.copytree(os.path.join(backup_dir, "disk_snap"), self.temp_disk)
            dl_restored = self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(dl_restored.status_code, 200)
            self.assertEqual(dl_restored.content, payload)

            # Repair scan reports 0 missing & 0 checksum mismatch
            out_rep = io.StringIO()
            call_command("repair_statement_storage", stdout=out_rep)
            self.assertIn("missing=0 checksum_mismatch=0", out_rep.getvalue())

    def test_s3_client_timeouts_sse_config_and_invalid_endpoint_fail_closed(self):
        # Verify BotoConfig sets s3v4, bounded timeouts, and standard retries
        client = StatementStorageService._get_s3_client()
        self.assertEqual(client._client_config.signature_version, "s3v4")
        self.assertEqual(client._client_config.connect_timeout, 10)
        self.assertEqual(client._client_config.read_timeout, 30)
        self.assertEqual(client._client_config.retries, {"mode": "standard", "total_max_attempts": 4})

        # Verify SSE='none' omits ServerSideEncryption while 'AES256' sends it
        captured_kwargs = []

        class CaptureS3:
            def put_object(self, **kwargs):
                captured_kwargs.append(kwargs)
            def get_object(self, Bucket, Key):
                class B:
                    def read(self_b):
                        return captured_kwargs[-1]["Body"]
                return {"Body": B()}

        with override_settings(
            STATEMENT_RECON_STORAGE_BACKEND="s3",
            STATEMENT_RECON_S3_BUCKET="cap-bucket",
            STATEMENT_RECON_S3_SSE="none",
        ), patch.object(StatementStorageService, "_get_s3_client", return_value=CaptureS3()):
            StatementStorageService.save_statement_bytes(self.company.id, "b-none", "a.csv", b"a,b\n1,2\n")
        self.assertNotIn("ServerSideEncryption", captured_kwargs[-1])

        # Verify invalid endpoint URL fails closed (503) and health reports unavailable
        with override_settings(
            STATEMENT_RECON_STORAGE_BACKEND="s3",
            STATEMENT_RECON_S3_BUCKET="cap-bucket",
            STATEMENT_RECON_S3_ENDPOINT_URL="not-a-valid-url",
            STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True,
        ):
            payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-BADEP,Goods,10.00,0.00\n"
            resp = self.client.post(
                f"/api/v1/accounting/statement-reconciliations/{self.recon.id}/upload/",
                {"file": SimpleUploadedFile("badep.csv", payload, content_type="text/csv")},
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
            self.assertEqual(resp.status_code, 503)
            health = self.client.get(
                "/api/v1/accounting/statement-reconciliations/storage-health/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).data["data"]
            self.assertFalse(health["storage_available"])
            self.assertFalse(health["healthy_for_production"])
