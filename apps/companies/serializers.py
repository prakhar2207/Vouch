from rest_framework import serializers
from apps.common.validators import (
    validate_bank_account_number,
    validate_email,
    validate_gstin,
    validate_ifsc,
    validate_pan,
    validate_phone,
    validate_pincode,
    validate_state_code,
    validate_text_field,
    validate_upi_id,
    validate_website,
)
from .models import Company, UserCompany, CompanySettings

class CompanySettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanySettings
        fields = '__all__'

class CompanySerializer(serializers.ModelSerializer):
    settings = CompanySettingsSerializer(read_only=True)
    linked_bank_ledger_id = serializers.SerializerMethodField()
    linked_bank_ledger_name = serializers.SerializerMethodField()

    def get_linked_bank_ledger_id(self, obj):
        from apps.ledgers.models import Ledger
        if not obj.bank_account_number and not obj.bank_name:
            return None
        if obj.bank_account_number:
            l = Ledger.objects.filter(company=obj, ledger_type__in=['BANK', 'BANK_OD', 'BANK_OCC'], bank_account_number__iexact=obj.bank_account_number).first()
            if l:
                return str(l.id)
        if obj.bank_name:
            l = Ledger.objects.filter(company=obj, ledger_type__in=['BANK', 'BANK_OD', 'BANK_OCC'], name__icontains=obj.bank_name).first()
            if l:
                return str(l.id)
        return None

    def get_linked_bank_ledger_name(self, obj):
        from apps.ledgers.models import Ledger
        if not obj.bank_account_number and not obj.bank_name:
            return None
        if obj.bank_account_number:
            l = Ledger.objects.filter(company=obj, ledger_type__in=['BANK', 'BANK_OD', 'BANK_OCC'], bank_account_number__iexact=obj.bank_account_number).first()
            if l:
                return l.name
        if obj.bank_name:
            l = Ledger.objects.filter(company=obj, ledger_type__in=['BANK', 'BANK_OD', 'BANK_OCC'], name__icontains=obj.bank_name).first()
            if l:
                return l.name
        return None

    def validate(self, attrs):
        errors = {}

        if 'name' in attrs:
            val, err = validate_text_field(attrs.get('name'), "Company name", required=True, max_length=255)
            attrs['name'] = val
            if err:
                errors['name'] = err

        state_val = attrs.get('state_code')
        if 'state_code' in attrs:
            state_val, err = validate_state_code(state_val)
            attrs['state_code'] = state_val
            if err:
                errors['state_code'] = err

        if 'gstin' in attrs:
            val, err = validate_gstin(
                attrs.get('gstin'),
                expected_state_code=state_val if 'state_code' in attrs else None,
            )
            attrs['gstin'] = val
            if err:
                errors['gstin'] = err

        if 'pan' in attrs:
            val, err = validate_pan(attrs.get('pan'))
            attrs['pan'] = val
            if err:
                errors['pan'] = err

        if 'pincode' in attrs:
            val, err = validate_pincode(attrs.get('pincode'))
            attrs['pincode'] = val
            if err:
                errors['pincode'] = err

        if 'email' in attrs:
            val, err = validate_email(attrs.get('email'))
            attrs['email'] = val
            if err:
                errors['email'] = err

        if 'phone' in attrs:
            val, err = validate_phone(attrs.get('phone'))
            attrs['phone'] = val
            if err:
                errors['phone'] = err

        if 'proprietor_phone' in attrs:
            val, err = validate_phone(attrs.get('proprietor_phone'))
            attrs['proprietor_phone'] = val
            if err:
                errors['proprietor_phone'] = err

        if 'bank_account_number' in attrs:
            val, err = validate_bank_account_number(attrs.get('bank_account_number'))
            attrs['bank_account_number'] = val
            if err:
                errors['bank_account_number'] = err

        if 'bank_ifsc' in attrs:
            val, err = validate_ifsc(attrs.get('bank_ifsc'))
            attrs['bank_ifsc'] = val
            if err:
                errors['bank_ifsc'] = err

        if 'upi_id' in attrs:
            val, err = validate_upi_id(attrs.get('upi_id'))
            attrs['upi_id'] = val
            if err:
                errors['upi_id'] = err

        if 'website' in attrs:
            val, err = validate_website(attrs.get('website'))
            attrs['website'] = val
            if err:
                errors['website'] = err

        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    class Meta:
        model = Company
        fields = '__all__'

class UserCompanySerializer(serializers.ModelSerializer):
    company = CompanySerializer(read_only=True)
    
    class Meta:
        model = UserCompany
        fields = ['id', 'company', 'role', 'created_at']
