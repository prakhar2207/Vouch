import hashlib
import json
import re
import uuid
from datetime import timedelta
from typing import Any, Dict, Optional

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.companies.models import Company
from apps.gst.models import (
    CompanyGSTConfig,
    GSTFilingOperation,
    GSTFilingRecord,
    GSTRegistration,
    GSTReturnWorkspace,
)
from apps.gst.services.audit_service import GSTAuditService
from apps.gst.services.returns_service import GSTReturnsService

ARN_PATTERN = re.compile(r"^[A-Z]{2}\d{13}$")
PAN_PATTERN = re.compile(r"^[A-Z]{5}\d{4}[A-Z]$")


def is_valid_pan(pan: Optional[str]) -> bool:
    return bool(pan and PAN_PATTERN.match(pan.strip().upper()))


def is_genuine_arn(arn: Optional[str]) -> bool:
    if not arn or not isinstance(arn, str):
        return False
    val = arn.strip().upper()
    if val.startswith("REF-"):
        return False
    return bool(ARN_PATTERN.match(val))


class SandboxEVCProviderAdapter:
    """
    Production/Staging adapter bridging GSTReturnFilingService to SandboxGSTClient
    when GST_ENABLE_LIVE_EVC_FILING=True and an active taxpayer portal session exists.
    """

    def __init__(self, company: Company, registration: Optional[GSTRegistration] = None, user: Any = None):
        self.company = company
        self.registration = registration
        self.user = user

    def _get_client_and_token(self):
        from apps.gst.services.gst_sandbox_service import GSTPortalService
        from apps.gst.services.sandbox_client import SandboxGSTClient

        gstin = self.registration.gstin if self.registration else None
        sess = GSTPortalService.get_session_info(self.company, gstin)
        token = sess.get("auth_token")
        if not token or sess.get("is_expired") or sess.get("error_code"):
            return None, None, "Active GST Portal session is required before EVC filing."
        client = SandboxGSTClient(company=self.company, registration=sess.get("registration") or self.registration)
        if not client.is_configured():
            return None, None, "GST Gateway API credentials are not configured."
        return client, token, None

    @staticmethod
    def _split_period(norm_period: str):
        return norm_period[2:], norm_period[:2]  # (year, month) from MMYYYY

    def initiate_evc_challenge(self, gstin: str, return_type: str, return_period: str, signatory_pan: str, idempotency_key: str) -> Dict[str, Any]:
        if not is_valid_pan(signatory_pan):
            return {"success": False, "code": "INVALID_PAN", "error": "Authorized signatory PAN must be a valid 10-character PAN (e.g. ABCDE1234F)."}
        client, token, err = self._get_client_and_token()
        if err:
            return {"success": False, "code": "AUTHENTICATION_REQUIRED", "error": err}
        res = client.request_evc_otp(return_type=return_type, signatory_pan=signatory_pan, session_token=token, user=self.user)
        if not isinstance(res, dict):
            return {"success": False, "code": "MALFORMED_RESPONSE", "error": "Malformed response from GST gateway."}
        if not res.get("success"):
            return {"success": False, "code": res.get("code") or "EVC_INIT_FAILED", "error": res.get("error") or "Failed to trigger EVC OTP."}
        data = res.get("data") or {}
        if not isinstance(data, dict):
            return {"success": False, "code": "MALFORMED_RESPONSE", "error": "Malformed EVC challenge data from GST gateway."}
        return {
            "success": True,
            "provider_operation_ref": str(data.get("reference_id") or data.get("ref_id") or ""),
            "challenge_reference": str(data.get("txn") or data.get("challenge_id") or idempotency_key),
            "expires_in_seconds": int(data.get("expires_in") or 600),
        }

    def submit_evc_filing(self, gstin: str, return_type: str, return_period: str, signatory_pan: str, otp: str, challenge_reference: str, provider_operation_ref: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not is_valid_pan(signatory_pan):
            return {"success": False, "code": "INVALID_PAN", "error": "Authorized signatory PAN must be a valid 10-character PAN."}
        client, token, err = self._get_client_and_token()
        if err:
            return {"success": False, "code": "AUTHENTICATION_REQUIRED", "error": err}
        year, month = self._split_period(return_period)
        res = client.file_return_with_evc(
            return_type=return_type, year=year, month=month, signatory_pan=signatory_pan, otp=otp, payload=payload, session_token=token, user=self.user
        )
        if not isinstance(res, dict):
            raise RuntimeError("Malformed response from GST gateway during EVC filing.")
        if res.get("status_code") in (502, 503, 504) or "timeout" in str(res.get("error") or "").lower():
            raise TimeoutError(res.get("error") or "GST gateway timed out during EVC filing.")
        if not res.get("success"):
            return {"success": False, "code": res.get("code") or "INVALID_EVC", "error": res.get("error") or "EVC filing rejected."}
        data = res.get("data") or {}
        arn = (data.get("arn") or data.get("ack_num") or res.get("arn") or "") if isinstance(data, dict) else ""
        return {"success": True, "arn": arn}

    def get_filing_status(self, gstin: str, return_type: str, return_period: str, provider_operation_ref: str) -> Dict[str, Any]:
        client, token, err = self._get_client_and_token()
        if err or not provider_operation_ref:
            return {"status": "PENDING", "arn": ""}
        year, month = self._split_period(return_period)
        res = client.get_gstr_status(year=year, month=month, ref_id=provider_operation_ref, session_token=token, user=self.user)
        if not res.get("success"):
            return {"status": "PENDING", "arn": ""}
        data = res.get("data") or {}
        arn = data.get("arn") or data.get("ack_num") or ""
        status_cd = str(data.get("status_cd") or data.get("status") or "").upper()
        if status_cd in ("FILED", "P") and is_genuine_arn(arn):
            return {"status": "FILED", "arn": arn}
        if status_cd in ("ER", "FAILED", "REJECTED"):
            return {"status": "FAILED", "code": status_cd, "error": data.get("error_msg") or "Portal rejected filing."}
        return {"status": "PENDING", "arn": arn}


class GSTReturnFilingService:
    """
    Round 2.6 Provider-Neutral Return Filing, EVC/DSC Verification & Reconciliation Service.
    Enforces:
    - Feature flag gating (`GST_ENABLE_LIVE_EVC_FILING`, default False)
    - Explicit provider capability checks (DSC via USB token is disabled on headless cloud APIs)
    - Idempotent initiation & concurrency-safe state transitions via `select_for_update()`
    - Zero plaintext OTP storage or logging
    - Genuine ARN validation before transitioning to `FILED`
    """

    @classmethod
    def get_capabilities(cls, company: Company, registration: Optional[GSTRegistration] = None) -> Dict[str, Any]:
        config = CompanyGSTConfig.objects.filter(company=company).first()
        provider_name = config.provider if config else "SANDBOX_CO_IN"
        evc_flag_enabled = bool(getattr(settings, "GST_ENABLE_LIVE_EVC_FILING", False))
        # Sandbox.co.in headless APIs do not support hardware USB-token DSC signing
        dsc_supported = False
        return {
            "provider": provider_name,
            "evc_filing_enabled": evc_flag_enabled,
            "evc_documented": True,
            "evc_entitlement_confirmed": evc_flag_enabled,
            "dsc_supported": dsc_supported,
            "dsc_reason": "Hardware USB-token DSC (emSigner) is not supported via headless cloud GSP APIs; DSC-mandated entities must complete sign-off on services.gst.gov.in.",
            "gstr1_upload_supported": True,
            "gstr1_prepare_supported": True,
            "gstr3b_prepare_supported": True,
            "onboarding_required": not evc_flag_enabled,
            "onboarding_message": (
                "Live in-app EVC filing is disabled pending GSP/Sandbox.co.in production EVC & RETFILE account entitlement. "
                "Use Prepare, Validate, Official JSON Export, or Direct Portal Upload, then complete final sign-off on services.gst.gov.in."
                if not evc_flag_enabled
                else "In-app EVC filing is enabled."
            ),
        }

    @classmethod
    def _compute_payload_fingerprint(cls, company: Company, registration: Optional[GSTRegistration], return_type: str, norm_period: str) -> str:
        if return_type == "GSTR1":
            data = GSTReturnsService.prepare_gstr1(company, registration, norm_period)
            payload = data.get("official_gstr1_json") or data
        else:
            ws = GSTReturnWorkspace.objects.filter(
                company=company,
                gst_registration=registration,
                return_type="GSTR3B",
                return_period=norm_period,
            ).first()
            if ws and isinstance(ws.draft_payload, dict) and ws.draft_payload.get("official_gstr3b_json"):
                payload = ws.draft_payload["official_gstr3b_json"]
            else:
                baseline = GSTReturnsService.prepare_gstr3b(company, registration, norm_period)
                payload = baseline.get("official_gstr3b_json") or baseline
        canonical = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @classmethod
    def initiate_filing(
        cls,
        company: Company,
        registration: Optional[GSTRegistration],
        return_type: str,
        return_period: str,
        user: Any,
        filing_method: str = "EVC",
        idempotency_key: Optional[str] = None,
        signatory_pan: str = "",
        provider_adapter: Any = None,
    ) -> Dict[str, Any]:
        _, _, norm_period, fy = GSTReturnsService.parse_period(return_period)
        idem_key = (idempotency_key or "").strip() or f"FIL-{company.id}-{return_type}-{norm_period}-{uuid.uuid4().hex[:12]}"

        if filing_method == "DSC":
            return {
                "success": False,
                "status_code": 400,
                "code": "DSC_UNAVAILABLE",
                "error": "Hardware USB-token DSC signing is not available over headless cloud APIs. Export JSON or upload to the portal and complete DSC sign-off on services.gst.gov.in.",
            }

        caps = cls.get_capabilities(company, registration)
        if not caps["evc_filing_enabled"] and provider_adapter is None:
            GSTAuditService.log_action(
                company=company,
                gst_registration=registration,
                action=f"{return_type}_SUBMIT",
                endpoint=f"/api/v1/gst/filing/initiate/{company.id}/",
                http_method="POST",
                status_code=403,
                is_success=False,
                request_summary={"return_type": return_type, "period": norm_period, "filing_method": filing_method},
                error_message="Live EVC filing is disabled pending GSP entitlement.",
                user=user,
            )
            return {
                "success": False,
                "status_code": 403,
                "code": "PROVIDER_ENTITLEMENT_REQUIRED",
                "onboarding_required": True,
                "error": caps["onboarding_message"],
            }

        fingerprint = cls._compute_payload_fingerprint(company, registration, return_type, norm_period)

        with transaction.atomic():
            existing_idem = GSTFilingOperation.objects.select_for_update().filter(idempotency_key=idem_key).first()
            if existing_idem:
                if existing_idem.company_id != company.id:
                    return {"success": False, "status_code": 403, "code": "TENANT_VIOLATION", "error": "Operation belongs to another company."}
                return {
                    "success": True,
                    "status_code": 200,
                    "idempotent_replay": True,
                    "operation": cls.serialize_operation(existing_idem),
                }

            already_filed = GSTFilingOperation.objects.select_for_update().filter(
                company=company,
                gst_registration=registration,
                return_type=return_type,
                return_period=norm_period,
                lifecycle_state="FILED",
            ).first()
            if already_filed or GSTFilingRecord.objects.filter(
                company=company,
                gst_registration=registration,
                return_type=return_type,
                return_period=norm_period,
                status="FILED",
            ).exists():
                return {
                    "success": False,
                    "status_code": 409,
                    "code": "ALREADY_FILED",
                    "arn": already_filed.arn if already_filed else None,
                    "error": f"{return_type} for period {norm_period} is already FILED.",
                }

            pending_recon = GSTFilingOperation.objects.select_for_update().filter(
                company=company,
                gst_registration=registration,
                return_type=return_type,
                return_period=norm_period,
                lifecycle_state="RECONCILIATION_REQUIRED",
            ).first()
            if pending_recon:
                return {
                    "success": False,
                    "status_code": 409,
                    "code": "RECONCILIATION_REQUIRED",
                    "operation": cls.serialize_operation(pending_recon),
                    "error": "An uncertain filing operation exists for this period. Reconcile its status before initiating a new filing.",
                }

            op = GSTFilingOperation.objects.create(
                company=company,
                gst_registration=registration,
                return_type=return_type,
                return_period=norm_period,
                financial_year=fy,
                payload_fingerprint=fingerprint,
                provider=caps["provider"],
                idempotency_key=idem_key,
                lifecycle_state="SUBMISSION_INITIATED",
                filing_method=filing_method,
                initiated_by=user if getattr(user, "is_authenticated", False) else None,
            )

            if provider_adapter is None:
                provider_adapter = SandboxEVCProviderAdapter(company=company, registration=registration, user=user)

            # Call provider adapter to trigger EVC challenge (never stores OTP!)
            try:
                prov_res = provider_adapter.initiate_evc_challenge(
                    gstin=registration.gstin if registration else "",
                    return_type=return_type,
                    return_period=norm_period,
                    signatory_pan=signatory_pan,
                    idempotency_key=idem_key,
                )
            except Exception as exc:
                op.lifecycle_state = "SUBMISSION_FAILED"
                op.error_code = "PROVIDER_UNAVAILABLE"
                op.error_message = str(exc)[:300]
                op.save()
                return {"success": False, "status_code": 502, "code": "PROVIDER_UNAVAILABLE", "error": "GST gateway unavailable.", "operation": cls.serialize_operation(op)}

            if not isinstance(prov_res, dict):
                op.lifecycle_state = "RECONCILIATION_REQUIRED"
                op.error_code = "MALFORMED_RESPONSE"
                op.error_message = "Malformed gateway response; reconcile status before retrying."
                op.save()
                return {"success": False, "status_code": 502, "code": "RECONCILIATION_REQUIRED", "error": op.error_message, "operation": cls.serialize_operation(op)}

            if not prov_res.get("success"):
                op.lifecycle_state = "SUBMISSION_FAILED"
                op.error_code = str(prov_res.get("code") or "SUBMISSION_REJECTED")
                op.error_message = str(prov_res.get("error") or "Provider rejected filing initiation.")
                op.save()
                return {"success": False, "status_code": 400, "code": op.error_code, "error": op.error_message, "operation": cls.serialize_operation(op)}

            ttl_seconds = int(prov_res.get("expires_in_seconds") or 600)
            op.provider_operation_ref = str(prov_res.get("provider_operation_ref") or "")
            op.challenge_reference = str(prov_res.get("challenge_reference") or "")
            op.challenge_expires_at = timezone.now() + timedelta(seconds=ttl_seconds)
            op.lifecycle_state = "AWAITING_EVC_OR_DSC"
            op.save()

        GSTAuditService.log_action(
            company=company,
            gst_registration=registration,
            action=f"{return_type}_SUBMIT",
            endpoint=f"/api/v1/gst/filing/initiate/{company.id}/",
            http_method="POST",
            status_code=200,
            is_success=True,
            request_summary={"return_type": return_type, "period": norm_period, "filing_method": filing_method, "operation_id": str(op.id)},
            response_summary={"lifecycle_state": op.lifecycle_state, "challenge_reference": op.challenge_reference},
            user=user,
        )
        return {"success": True, "status_code": 200, "operation": cls.serialize_operation(op)}

    @classmethod
    def verify_evc_and_file(
        cls,
        company: Company,
        operation_id: str,
        otp: str,
        signatory_pan: str,
        user: Any,
        provider_adapter: Any = None,
    ) -> Dict[str, Any]:
        cleaned_otp = (otp or "").strip()
        if not cleaned_otp.isdigit() or len(cleaned_otp) != 6:
            return {"success": False, "status_code": 400, "code": "INVALID_OTP_FORMAT", "error": "EVC OTP must be a 6-digit numeric code."}

        if provider_adapter is None and not bool(getattr(settings, "GST_ENABLE_LIVE_EVC_FILING", False)):
            return {"success": False, "status_code": 403, "code": "PROVIDER_ENTITLEMENT_REQUIRED", "error": "Live EVC verification is disabled pending GSP entitlement."}

        with transaction.atomic():
            op = GSTFilingOperation.objects.select_for_update().filter(id=operation_id, company=company).first()
            if not op:
                return {"success": False, "status_code": 404, "code": "NOT_FOUND", "error": "Filing operation not found for this company."}

            if op.lifecycle_state == "FILED":
                return {"success": False, "status_code": 409, "code": "ALREADY_FILED", "error": "This filing operation is already completed.", "operation": cls.serialize_operation(op)}

            if op.lifecycle_state != "AWAITING_EVC_OR_DSC":
                return {"success": False, "status_code": 409, "code": "INVALID_STATE", "error": f"Cannot verify EVC in state '{op.lifecycle_state}'.", "operation": cls.serialize_operation(op)}

            if op.challenge_expires_at and timezone.now() > op.challenge_expires_at:
                op.lifecycle_state = "EXPIRED"
                op.error_code = "OTP_EXPIRED"
                op.error_message = "EVC challenge has expired. Initiate a new filing challenge."
                op.save()
                return {"success": False, "status_code": 400, "code": "OTP_EXPIRED", "error": op.error_message, "operation": cls.serialize_operation(op)}

            if op.attempt_count >= op.max_attempts:
                op.lifecycle_state = "VERIFICATION_FAILED"
                op.error_code = "RATE_LIMITED"
                op.error_message = "Maximum EVC verification attempts exceeded."
                op.save()
                return {"success": False, "status_code": 429, "code": "RATE_LIMITED", "error": op.error_message, "operation": cls.serialize_operation(op)}

            op.attempt_count += 1
            op.lifecycle_state = "VERIFICATION_IN_PROGRESS"
            op.save(update_fields=["attempt_count", "lifecycle_state", "updated_at"])

            if provider_adapter is None:
                provider_adapter = SandboxEVCProviderAdapter(company=company, registration=op.gst_registration, user=user)

            try:
                prov_res = provider_adapter.submit_evc_filing(
                    gstin=op.gst_registration.gstin if op.gst_registration else "",
                    return_type=op.return_type,
                    return_period=op.return_period,
                    signatory_pan=signatory_pan,
                    otp=cleaned_otp,
                    challenge_reference=op.challenge_reference,
                    provider_operation_ref=op.provider_operation_ref,
                )
            except TimeoutError:
                op.lifecycle_state = "RECONCILIATION_REQUIRED"
                op.error_code = "PROVIDER_TIMEOUT"
                op.error_message = "Gateway timed out during final EVC filing. Status reconciliation is required before retrying."
                op.save()
                return {"success": False, "status_code": 504, "code": "RECONCILIATION_REQUIRED", "error": op.error_message, "operation": cls.serialize_operation(op)}
            except Exception as exc:
                op.lifecycle_state = "RECONCILIATION_REQUIRED"
                op.error_code = "UNCERTAIN_RESPONSE"
                op.error_message = str(exc)[:300]
                op.save()
                return {"success": False, "status_code": 502, "code": "RECONCILIATION_REQUIRED", "error": "Uncertain gateway response; reconcile status before retrying.", "operation": cls.serialize_operation(op)}

            if not isinstance(prov_res, dict):
                op.lifecycle_state = "RECONCILIATION_REQUIRED"
                op.error_code = "MALFORMED_RESPONSE"
                op.error_message = "Malformed gateway response; reconcile status before retrying."
                op.save()
                return {"success": False, "status_code": 502, "code": "RECONCILIATION_REQUIRED", "error": op.error_message, "operation": cls.serialize_operation(op)}

            if not prov_res.get("success"):
                err_code = str(prov_res.get("code") or "INVALID_EVC")
                if err_code in ("INVALID_EVC", "INCORRECT_OTP") and op.attempt_count < op.max_attempts:
                    op.lifecycle_state = "AWAITING_EVC_OR_DSC"
                else:
                    op.lifecycle_state = "VERIFICATION_FAILED"
                op.error_code = err_code
                op.error_message = str(prov_res.get("error") or "EVC verification failed.")
                op.save()
                return {"success": False, "status_code": 400, "code": err_code, "error": op.error_message, "operation": cls.serialize_operation(op)}

            arn = (prov_res.get("arn") or "").strip().upper()
            if not is_genuine_arn(arn):
                op.lifecycle_state = "RECONCILIATION_REQUIRED"
                op.error_code = "MISSING_OR_INVALID_ARN"
                op.error_message = "Provider did not return a valid government ARN. Status reconciliation is required."
                op.save()
                return {"success": False, "status_code": 202, "code": "RECONCILIATION_REQUIRED", "error": op.error_message, "operation": cls.serialize_operation(op)}

            now = timezone.now()
            op.lifecycle_state = "FILED"
            op.arn = arn
            op.filed_at = now
            op.last_reconciled_at = now
            op.error_code = ""
            op.error_message = ""
            op.save()

            GSTFilingRecord.objects.update_or_create(
                company=company,
                gst_registration=op.gst_registration,
                return_type=op.return_type,
                return_period=op.return_period,
                defaults={
                    "financial_year": op.financial_year,
                    "status": "FILED",
                    "arn": arn,
                    "provider_reference": op.provider_operation_ref,
                    "payload_hash": op.payload_fingerprint,
                    "submitted_by": user if getattr(user, "is_authenticated", False) else None,
                    "filing_mode": "DIRECT_PORTAL",
                },
            )
            GSTReturnWorkspace.objects.filter(
                company=company,
                gst_registration=op.gst_registration,
                return_type=op.return_type,
                return_period=op.return_period,
            ).update(status="FILED")

        # Audit log NEVER contains OTP or signatory PAN
        GSTAuditService.log_action(
            company=company,
            gst_registration=op.gst_registration,
            action=f"{op.return_type}_SUBMIT",
            endpoint=f"/api/v1/gst/filing/verify-evc/{company.id}/",
            http_method="POST",
            status_code=200,
            is_success=True,
            request_summary={"operation_id": str(op.id), "return_type": op.return_type, "period": op.return_period},
            response_summary={"lifecycle_state": "FILED", "arn": op.arn},
            user=user,
        )
        return {"success": True, "status_code": 200, "operation": cls.serialize_operation(op)}

    @classmethod
    def reconcile_operation_status(
        cls,
        company: Company,
        operation_id: str,
        user: Any,
        provider_adapter: Any = None,
    ) -> Dict[str, Any]:
        with transaction.atomic():
            op = GSTFilingOperation.objects.select_for_update().filter(id=operation_id, company=company).first()
            if not op:
                return {"success": False, "status_code": 404, "code": "NOT_FOUND", "error": "Filing operation not found for this company."}

            # Invariant: a confirmed FILED state and genuine ARN must NEVER be overwritten by a late/stale response.
            if op.lifecycle_state == "FILED" and is_genuine_arn(op.arn):
                return {
                    "success": True,
                    "status_code": 200,
                    "operation": cls.serialize_operation(op),
                    "message": "Filing operation is already authoritatively FILED.",
                }

            if provider_adapter is None:
                if bool(getattr(settings, "GST_ENABLE_LIVE_EVC_FILING", False)) and op.provider_operation_ref:
                    provider_adapter = SandboxEVCProviderAdapter(company=company, registration=op.gst_registration, user=user)
                else:
                    op.last_reconciled_at = timezone.now()
                    op.save(update_fields=["last_reconciled_at", "updated_at"])
                    return {
                        "success": True,
                        "status_code": 200,
                        "operation": cls.serialize_operation(op),
                        "message": "Local status refreshed; live provider reconciliation requires GSP entitlement.",
                    }

            try:
                prov_res = provider_adapter.get_filing_status(
                    gstin=op.gst_registration.gstin if op.gst_registration else "",
                    return_type=op.return_type,
                    return_period=op.return_period,
                    provider_operation_ref=op.provider_operation_ref,
                )
            except Exception as exc:
                op.last_reconciled_at = timezone.now()
                op.error_code = "RECONCILIATION_ERROR"
                op.error_message = str(exc)[:300]
                op.save(update_fields=["last_reconciled_at", "error_code", "error_message", "updated_at"])
                return {
                    "success": False,
                    "status_code": 502,
                    "code": "RECONCILIATION_ERROR",
                    "error": "Unable to reconcile status with GST gateway; retry later.",
                    "operation": cls.serialize_operation(op),
                }

            if not isinstance(prov_res, dict):
                op.last_reconciled_at = timezone.now()
                op.save(update_fields=["last_reconciled_at", "updated_at"])
                return {
                    "success": False,
                    "status_code": 502,
                    "code": "MALFORMED_RESPONSE",
                    "error": "Malformed status response from GST gateway.",
                    "operation": cls.serialize_operation(op),
                }
            now = timezone.now()
            op.last_reconciled_at = now
            arn = (prov_res.get("arn") or "").strip().upper()
            if prov_res.get("status") == "FILED" and is_genuine_arn(arn):
                op.lifecycle_state = "FILED"
                op.arn = arn
                op.filed_at = op.filed_at or now
                op.error_code = ""
                op.error_message = ""
                GSTFilingRecord.objects.update_or_create(
                    company=company,
                    gst_registration=op.gst_registration,
                    return_type=op.return_type,
                    return_period=op.return_period,
                    defaults={
                        "financial_year": op.financial_year,
                        "status": "FILED",
                        "arn": arn,
                        "provider_reference": op.provider_operation_ref,
                        "payload_hash": op.payload_fingerprint,
                        "submitted_by": user if getattr(user, "is_authenticated", False) else None,
                        "filing_mode": "DIRECT_PORTAL",
                    },
                )
                GSTReturnWorkspace.objects.filter(
                    company=company,
                    gst_registration=op.gst_registration,
                    return_type=op.return_type,
                    return_period=op.return_period,
                ).update(status="FILED")
            elif prov_res.get("status") in ("FAILED", "REJECTED"):
                op.lifecycle_state = "SUBMISSION_FAILED"
                op.error_code = str(prov_res.get("code") or "FILING_REJECTED")
                op.error_message = str(prov_res.get("error") or "Provider reported filing failure.")
            op.save()

        return {"success": True, "status_code": 200, "operation": cls.serialize_operation(op)}

    @staticmethod
    def serialize_operation(op: GSTFilingOperation) -> Dict[str, Any]:
        return {
            "id": str(op.id),
            "return_type": op.return_type,
            "return_period": op.return_period,
            "financial_year": op.financial_year,
            "registration_id": str(op.gst_registration_id) if op.gst_registration_id else None,
            "gstin": op.gst_registration.gstin if op.gst_registration else None,
            "provider": op.provider,
            "provider_operation_ref": op.provider_operation_ref,
            "idempotency_key": op.idempotency_key,
            "lifecycle_state": op.lifecycle_state,
            "filing_method": op.filing_method,
            "challenge_reference": op.challenge_reference,
            "challenge_expires_at": op.challenge_expires_at.isoformat() if op.challenge_expires_at else None,
            "attempt_count": op.attempt_count,
            "max_attempts": op.max_attempts,
            "arn": op.arn,
            "filed_at": op.filed_at.isoformat() if op.filed_at else None,
            "last_reconciled_at": op.last_reconciled_at.isoformat() if op.last_reconciled_at else None,
            "error_code": op.error_code,
            "error_message": op.error_message,
            "created_at": op.created_at.isoformat() if op.created_at else None,
            "updated_at": op.updated_at.isoformat() if op.updated_at else None,
        }
