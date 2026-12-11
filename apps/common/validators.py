import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, Iterable, Optional, Tuple
from urllib.parse import urlparse

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email as django_validate_email

from apps.gst.services.gstin_validator import GSTIN_REGEX, STATE_CODES

VALID_GST_STATE_CODES = set(STATE_CODES.keys()) | {"99"}

PAN_REGEX = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]$')
IFSC_REGEX = re.compile(r'^[A-Z]{4}0[A-Z0-9]{6}$')
UPI_REGEX = re.compile(r'^[a-zA-Z0-9._-]{2,256}@[a-zA-Z0-9.-]{2,64}$')
PINCODE_REGEX = re.compile(r'^[1-9][0-9]{5}$')
HSN_REGEX = re.compile(r'^\d{4,8}$')
BANK_ACCOUNT_REGEX = re.compile(r'^\d{6,20}$')

PHONE_ALLOWED_CHARS_REGEX = re.compile(r'^[0-9+\-\s()]+$')
INDIAN_MOBILE_REGEX = re.compile(r'^(?:\+?91|0)?[6-9]\d{9}$')
INDIAN_LANDLINE_REGEX = re.compile(r'^0[1-9]\d{8,9}$')
INDIAN_TOLL_FREE_REGEX = re.compile(r'^18[06]0\d{6,7}$')
INTL_E164_REGEX = re.compile(r'^\+(?!91)[1-9]\d{7,14}$')


def validate_text_field(
    value: Any,
    label: str,
    *,
    required: bool = False,
    max_length: int = 255,
) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", (f"{label} is required." if required else None)
    if len(clean) > max_length:
        return clean, f"{label} must be {max_length} characters or fewer."
    return clean, None


def validate_phone(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("Phone number is required." if required else None)
    if len(clean) > 20:
        return clean, "Phone number must be 20 characters or fewer."
    if not PHONE_ALLOWED_CHARS_REGEX.match(clean):
        return clean, "Phone number may only contain digits, spaces, hyphens, parentheses, and a leading +."
    if '+' in clean[1:]:
        return clean, "Enter a valid phone number (+ may appear only at the beginning)."

    compact = re.sub(r'[\s()-]', '', clean)
    digits_only = re.sub(r'\D', '', compact)
    if not digits_only or digits_only == '0' * len(digits_only):
        return clean, "Enter a valid 10-digit Indian mobile or STD landline number."
    if len(digits_only) > 15:
        return clean, "Phone number cannot exceed 15 digits."

    is_valid = bool(
        INDIAN_MOBILE_REGEX.match(compact)
        or INDIAN_LANDLINE_REGEX.match(compact)
        or INDIAN_TOLL_FREE_REGEX.match(compact)
        or INTL_E164_REGEX.match(compact)
    )
    if not is_valid:
        return clean, "Enter a valid 10-digit mobile (e.g. 9876543210), +91 mobile, or STD landline (e.g. 011-23456789)."
    return clean, None


def validate_email(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("Email address is required." if required else None)
    if len(clean) > 254:
        return clean, "Email address must be 254 characters or fewer."
    if '..' in clean:
        return clean, "Enter a valid email address (e.g. name@company.com)."
    try:
        django_validate_email(clean)
    except DjangoValidationError:
        return clean, "Enter a valid email address (e.g. name@company.com)."
    return clean, None


def validate_state_code(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("Please select a valid State / Union Territory." if required else None)
    padded = clean.zfill(2) if clean.isdigit() and len(clean) == 1 else clean
    if padded not in VALID_GST_STATE_CODES:
        return clean, f"Invalid GST state code '{clean}'."
    return padded, None


def validate_gstin(
    value: Any,
    *,
    expected_state_code: Optional[str] = None,
    required: bool = False,
) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip().upper()
    if not clean:
        return "", ("15-digit GSTIN is required." if required else None)
    if len(clean) != 15 or not GSTIN_REGEX.match(clean):
        return clean, "GSTIN must be a valid 15-character format (e.g. 27AADCB2230M1ZT)."
    gst_state = clean[:2]
    if gst_state not in VALID_GST_STATE_CODES:
        return clean, f"GSTIN state code '{gst_state}' is not a valid Indian GST state code."
    if expected_state_code:
        exp_padded = str(expected_state_code).strip().zfill(2)
        if exp_padded and exp_padded != gst_state:
            return clean, f"GSTIN state code '{gst_state}' does not match selected state code '{exp_padded}'."
    return clean, None


def validate_pan(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip().upper()
    if not clean:
        return "", ("10-character PAN is required." if required else None)
    if not PAN_REGEX.match(clean):
        return clean, "Enter a valid 10-character PAN (e.g. AADCB2230M)."
    return clean, None


def validate_ifsc(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip().upper()
    if not clean:
        return "", ("IFSC code is required." if required else None)
    if not IFSC_REGEX.match(clean):
        return clean, "Enter a valid 11-character IFSC (e.g. HDFC0001234)."
    return clean, None


def validate_upi_id(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("UPI ID / VPA is required." if required else None)
    if len(clean) > 100 or not UPI_REGEX.match(clean):
        return clean, "Enter a valid UPI ID / VPA (e.g. business@okhdfcbank)."
    return clean, None


def validate_bank_account_number(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = re.sub(r'\s+', '', str(value or '').strip())
    if not clean:
        return "", ("Bank account number is required." if required else None)
    if not BANK_ACCOUNT_REGEX.match(clean):
        return clean, "Bank account number must contain 6 to 20 digits only."
    return clean, None


def validate_pincode(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("PIN code is required." if required else None)
    if not PINCODE_REGEX.match(clean):
        return clean, "Enter a valid 6-digit Indian PIN code."
    return clean, None


def validate_website(value: Any, *, required: bool = False) -> Tuple[str, Optional[str]]:
    clean = str(value or '').strip()
    if not clean:
        return "", ("Website URL is required." if required else None)
    if len(clean) > 255:
        return clean, "Website URL must be 255 characters or fewer."
    normalized = clean if re.match(r'^https?://', clean, re.IGNORECASE) else f"https://{clean}"
    parsed = urlparse(normalized)
    if not parsed.netloc or '.' not in parsed.netloc:
        return clean, "Enter a valid website URL (e.g. https://www.company.com)."
    return clean, None


def validate_decimal_range(
    value: Any,
    label: str,
    *,
    min_val: Optional[Decimal] = None,
    max_val: Optional[Decimal] = None,
    default: Optional[Decimal] = None,
) -> Tuple[Optional[Decimal], Optional[str]]:
    if value is None or str(value).strip() == '':
        return default, None
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None, f"{label} must be a valid number."
    if not dec.is_finite():
        return None, f"{label} must be a finite number."
    if min_val is not None and dec < min_val:
        return None, f"{label} cannot be less than {min_val}."
    if max_val is not None and dec > max_val:
        return None, f"{label} cannot exceed {max_val}."
    return dec, None


def validate_party_payload(data: Dict[str, Any], *, partial: bool = False) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """
    Validates party/ledger create and update payloads cleanly.
    Returns (normalized_fields, field_errors).
    """
    cleaned: Dict[str, Any] = {}
    errors: Dict[str, str] = {}

    if not partial or 'name' in data:
        name_val, name_err = validate_text_field(data.get('name'), "Party/Ledger name", required=True, max_length=255)
        cleaned['name'] = name_val
        if name_err:
            errors['name'] = name_err

    state_val = None
    if not partial or 'state_code' in data:
        state_val, state_err = validate_state_code(data.get('state_code'))
        cleaned['state_code'] = state_val
        if state_err:
            errors['state_code'] = state_err

    if not partial or 'gstin' in data:
        gstin_val, gstin_err = validate_gstin(data.get('gstin'), expected_state_code=state_val)
        cleaned['gstin'] = gstin_val
        if gstin_err:
            errors['gstin'] = gstin_err

    if not partial or 'phone' in data:
        phone_val, phone_err = validate_phone(data.get('phone'))
        cleaned['phone'] = phone_val
        if phone_err:
            errors['phone'] = phone_err

    if not partial or 'email' in data:
        email_val, email_err = validate_email(data.get('email'))
        cleaned['email'] = email_val
        if email_err:
            errors['email'] = email_err

    if not partial or 'address' in data:
        addr_val, addr_err = validate_text_field(data.get('address'), "Address", required=False, max_length=1000)
        cleaned['address'] = addr_val
        if addr_err:
            errors['address'] = addr_err

    if not partial or 'pan' in data:
        pan_val, pan_err = validate_pan(data.get('pan'))
        cleaned['pan'] = pan_val
        if pan_err:
            errors['pan'] = pan_err

    if not partial or 'bank_account_number' in data:
        acct_val, acct_err = validate_bank_account_number(data.get('bank_account_number'))
        cleaned['bank_account_number'] = acct_val
        if acct_err:
            errors['bank_account_number'] = acct_err

    if not partial or 'bank_ifsc' in data:
        ifsc_val, ifsc_err = validate_ifsc(data.get('bank_ifsc'))
        cleaned['bank_ifsc'] = ifsc_val
        if ifsc_err:
            errors['bank_ifsc'] = ifsc_err

    if not partial or 'upi_id' in data:
        upi_val, upi_err = validate_upi_id(data.get('upi_id'))
        cleaned['upi_id'] = upi_val
        if upi_err:
            errors['upi_id'] = upi_err

    if 'discount_percent' in data or not partial:
        disc_val, disc_err = validate_decimal_range(
            data.get('discount_percent'),
            "Default discount (%)",
            min_val=Decimal('0'),
            max_val=Decimal('100'),
            default=Decimal('0.00'),
        )
        cleaned['discount_percent'] = disc_val
        if disc_err:
            errors['discount_percent'] = disc_err

    if 'credit_limit' in data or not partial:
        limit_val, limit_err = validate_decimal_range(
            data.get('credit_limit'),
            "Credit limit",
            min_val=Decimal('0'),
            default=None,
        )
        cleaned['credit_limit'] = limit_val
        if limit_err:
            errors['credit_limit'] = limit_err

    if 'credit_period_days' in data or not partial:
        raw_days = data.get('credit_period_days')
        if raw_days is None or str(raw_days).strip() == '':
            cleaned['credit_period_days'] = 0
        else:
            try:
                days_int = int(str(raw_days).strip())
                if days_int < 0 or days_int > 3650:
                    errors['credit_period_days'] = "Credit period (days) must be between 0 and 3650."
                else:
                    cleaned['credit_period_days'] = days_int
            except (ValueError, TypeError):
                errors['credit_period_days'] = "Credit period (days) must be a valid whole number."

    if 'opening_balance' in data or not partial:
        op_val, op_err = validate_decimal_range(
            data.get('opening_balance'),
            "Opening balance",
            min_val=Decimal('0'),
            default=Decimal('0.00'),
        )
        cleaned['opening_balance'] = op_val
        if op_err:
            errors['opening_balance'] = op_err

    return cleaned, errors
