"use client";
import React, { useEffect, useState, useMemo } from 'react';
import api, { API_BASE_URL } from '@/utils/api';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { isAuthenticated, removeTokens } from '@/utils/auth';
import { useRole } from '@/hooks/useRole';
import { useCompany, Company } from '@/context/CompanyContext';
import DashboardLayout from '@/components/DashboardLayout';
import { formatIndianDateTime } from '@/lib/format/indianFormat';
import StateSelect from '@/components/StateSelect';
import { getStateName } from '@/utils/gstStates';
import { useFinancialYear } from '@/context/FinancialYearContext';
import { useAccountingPeriod } from '@/context/PeriodContext';
import { useToast } from '@/context/ToastContext';
import { getDeviceCounterCode, setDeviceCounterCode } from '@/lib/sync/sequence-service';
import ProformaDocumentSheet from '@/components/documents/ProformaDocumentSheet';
import { BillingSettingsView } from '@/components/billing/BillingSettingsView';
import GSTRegistrationsView from '@/components/settings/GSTRegistrationsView';
import { FieldError, getFieldBorderClass } from '@/components/ui/FieldError';
import { getStateByCode } from '@/utils/gstStates';
import {
  FORM_MAX_LENGTHS,
  getFirstValidationError,
  sanitizeDigitsInput,
  sanitizeGstinInput,
  sanitizeIfscInput,
  sanitizePhoneInput,
  validateBankAccountNumber,
  validateEmail,
  validateGSTIN,
  validateIFSC,
  validatePassword,
  validatePhone,
  validateStateCode,
  validateTextField,
  validateUPI,
  validateWebsiteUrl,
} from '@/lib/validation/form-validators';
import {
  Users,
  ShieldCheck,
  UserPlus,
  Trash2,
  Wrench,
  AlertTriangle,
  RefreshCw,
  CheckCircle2,
  Lock,
  Building,
  Sliders,
  Database,
  Upload,
  ArrowRight,
  X,
  ImageIcon,
  Palette,
  Stamp,
  Globe,
  Eye,
  FileText,
  Check,
  Sparkles,
  QrCode,
  Smartphone,
  Monitor,
  Key,
  Send,
  User as UserIcon,
  Briefcase,
  Plus,
  Save,
  ChevronRight,
  ChevronDown,
  Calendar,
  CreditCard,
  Package,
  CheckCircle,
  ExternalLink,
  Shield,
  ShieldAlert,
  Landmark,
  LogOut,
  Activity,
  Info
} from 'lucide-react';

export default function SettingsPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { user, role: currentUserRole, isAdmin, canManageSettings, isReadOnly, refreshUser } = useRole();
  const { activeCompany, availableCompanies, setActiveCompany, refreshCompanies } = useCompany();
  const { availableFYs, activeFY, setActiveFY, setIsClosingModalOpen } = useFinancialYear();
  const { setIsSplitModalOpen } = useAccountingPeriod();

  // Active Navigation Tab
  // Options: 'account-profile' | 'account-companies' | 'firm-profile' | 'branding' | 'invoicing-inventory' | 'gst-portal' | 'team' | 'financial-years' | 'maintenance' | 'danger-zone'
  const [activeTab, setActiveTab] = useState<string>('account-profile');

  // Currently Selected Company for Company Settings
  const [selectedCompanyId, setSelectedCompanyId] = useState<string>('');
  const [company, setCompany] = useState<any>(null);
  const [loadingCompany, setLoadingCompany] = useState<boolean>(false);

  // Active / selected company fallback resolution ensuring settings pane is never blank
  const currentCompany = useMemo(() => {
    if (company && (!selectedCompanyId || company.id === selectedCompanyId)) {
      return company;
    }
    if (selectedCompanyId) {
      const found = availableCompanies?.find(c => c.id === selectedCompanyId);
      if (found) return found;
      if (activeCompany?.id === selectedCompanyId) return activeCompany;
    }
    return activeCompany || availableCompanies?.[0] || company || null;
  }, [company, selectedCompanyId, availableCompanies, activeCompany]);

  // User Profile State (Account Settings)
  const [userFirstName, setUserFirstName] = useState('');
  const [userLastName, setUserLastName] = useState('');
  const [userPassword, setUserPassword] = useState('');
  const [userConfirmPassword, setUserConfirmPassword] = useState('');
  const [savingUser, setSavingUser] = useState(false);

  // Add Company Modal State
  const [isAddCompanyModalOpen, setIsAddCompanyModalOpen] = useState(false);
  const [newCompName, setNewCompName] = useState('');
  const [newCompGstin, setNewCompGstin] = useState('');
  const [newCompStateCode, setNewCompStateCode] = useState('');
  const [newCompPhone, setNewCompPhone] = useState('');
  const [newCompEmail, setNewCompEmail] = useState('');
  const [newCompAddress, setNewCompAddress] = useState('');
  const [newCompProprietor, setNewCompProprietor] = useState('');
  const [creatingCompany, setCreatingCompany] = useState(false);

  // Company Profile State
  const [name, setName] = useState('');
  const [gstin, setGstin] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('');
  const [website, setWebsite] = useState('');
  const [address, setAddress] = useState('');
  const [stateCode, setStateCode] = useState('');
  const [proprietorName, setProprietorName] = useState('');
  const [proprietorPhone, setProprietorPhone] = useState('');
  const [signature, setSignature] = useState<File | null>(null);
  const [signaturePreview, setSignaturePreview] = useState<string | null>(null);
  const [stamp, setStamp] = useState<File | null>(null);
  const [stampPreview, setStampPreview] = useState<string | null>(null);
  const [logo, setLogo] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState<string | null>(null);
  
  const [tagline, setTagline] = useState('');
  const [bankName, setBankName] = useState('');
  const [bankAccountNumber, setBankAccountNumber] = useState('');
  const [bankIfsc, setBankIfsc] = useState('');
  const [bankBranch, setBankBranch] = useState('');
  const [upiId, setUpiId] = useState('');

  // GST Portal OTP Direct Connect State
  const [portalConnected, setPortalConnected] = useState(false);
  const [portalUsername, setPortalUsername] = useState('');
  const [portalExpiresAt, setPortalExpiresAt] = useState<string | null>(null);
  const [portalOtp, setPortalOtp] = useState('');
  const [portalTxnId, setPortalTxnId] = useState('');
  const [portalStep, setPortalStep] = useState<'idle' | 'otp' | 'connected'>('idle');
  const [portalLoading, setPortalLoading] = useState(false);
  const [portalError, setPortalError] = useState<string | null>(null);
  const [portalErrorCode, setPortalErrorCode] = useState<string | null>(null);
  const [portalSuccess, setPortalSuccess] = useState<string | null>(null);
  const [portalPreflight, setPortalPreflight] = useState<any | null>(null);

  const [mounted, setMounted] = useState<boolean>(false);
  const [otpCooldown, setOtpCooldown] = useState<number>(0);

  // Validation Error States
  const [userFormErrors, setUserFormErrors] = useState<Record<string, string | undefined>>({});
  const [newCompErrors, setNewCompErrors] = useState<Record<string, string | undefined>>({});
  const [firmErrors, setFirmErrors] = useState<Record<string, string | undefined>>({});
  const [inviteEmailError, setInviteEmailError] = useState<string | undefined>();

  // Branding State
  const [accentColor, setAccentColor] = useState('#0f172a');
  const [logoPosition, setLogoPosition] = useState<'left' | 'center'>('left');
  const [logoHeight, setLogoHeight] = useState<number>(52);
  const [showLogo, setShowLogo] = useState(true);
  const [showBrand, setShowBrand] = useState(true);
  const [showItemDescription, setShowItemDescription] = useState(true);
  const [firmHeaderSize, setFirmHeaderSize] = useState<'DEFAULT' | 'XL' | 'COMPACT'>('DEFAULT');
  const [itemSortOrder, setItemSortOrder] = useState<'ORIGINAL' | 'ASC' | 'DESC'>('ORIGINAL');
  const [defaultQrMode, setDefaultQrMode] = useState<'SMART' | 'UPI'>('SMART');
  const [watermarkEnabled, setWatermarkEnabled] = useState(true);
  const [showBankDetails, setShowBankDetails] = useState(true);
  const [showUpiQr, setShowUpiQr] = useState(true);
  const [showTerms, setShowTerms] = useState(true);
  const [showAmountInWords, setShowAmountInWords] = useState(true);
  const [showHsnSummary, setShowHsnSummary] = useState(true);
  const [defaultTermsConditions, setDefaultTermsConditions] = useState(
    "1. Goods once sold will not be taken back or exchanged.\n2. Payment terms: 100% advance or as agreed.\n3. Quotation / Proforma valid for 30 days from date of issue."
  );
  const [defaultNotes, setDefaultNotes] = useState(
    "Thank you for considering our commercial proposal. Please reach out for any clarifications."
  );
  const [showPromoFooter, setShowPromoFooter] = useState(false);
  const [promoTagline, setPromoTagline] = useState('');
  const [promoWebsite, setPromoWebsite] = useState('');
  const [promoSocial, setPromoSocial] = useState('');
  const [promoSupportPhone, setPromoSupportPhone] = useState('');
  const [promoSupportEmail, setPromoSupportEmail] = useState('');
  const [promoMessage, setPromoMessage] = useState('');
  const [promoQrUrl, setPromoQrUrl] = useState('');
  const [previewDevice, setPreviewDevice] = useState<'desktop' | 'mobile'>('desktop');

  // Controls & Settings State
  const [enableLedgerMapping, setEnableLedgerMapping] = useState(false);
  const [enableManualInvoice, setEnableManualInvoice] = useState(false);
  const [enableAdvancedItemCreation, setEnableAdvancedItemCreation] = useState(false);
  const [enableBarcodeScanning, setEnableBarcodeScanning] = useState(false);
  const [complexityLevel, setComplexityLevel] = useState(1);
  const [allowNegativeStock, setAllowNegativeStock] = useState(true);
  const [salesInvoicePrefix, setSalesInvoicePrefix] = useState('');
  const [purchaseInvoicePrefix, setPurchaseInvoicePrefix] = useState('');
  const [deviceCounterCode, setDeviceCounterCodeState] = useState('');
  const [saving, setSaving] = useState(false);

  // Team & RBAC State
  const [members, setMembers] = useState<any[]>([]);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [isInviteModalOpen, setIsInviteModalOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('EMPLOYEE');
  const [inviting, setInviting] = useState(false);

  // Diagnostics State
  const [syncingTax, setSyncingTax] = useState(false);
  const [rebuildingBalances, setRebuildingBalances] = useState(false);

  // Danger Zone State
  const [isDeleteModalOpen, setIsDeleteModalOpen] = useState(false);
  const [deleteConfirmName, setDeleteConfirmName] = useState('');
  const [deletingCompany, setDeletingCompany] = useState(false);

  // Read URL query params on load (supports ?tab=... and ?action=new)
  useEffect(() => {
    setMounted(true);
    if (!isAuthenticated()) {
      router.push('/login');
      return;
    }
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const tabParam = params.get('tab');
      if (tabParam) {
        setActiveTab(tabParam);
      }
      if (params.get('action') === 'new' || params.get('new') === '1') {
        setIsAddCompanyModalOpen(true);
      }
    }
  }, [router]);

  // Live OTP Resend Cooldown Timer
  useEffect(() => {
    if (otpCooldown <= 0) return;
    const interval = setInterval(() => {
      setOtpCooldown((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => clearInterval(interval);
  }, [otpCooldown]);

  // Synchronize User state
  useEffect(() => {
    if (user) {
      setUserFirstName(user.first_name || '');
      setUserLastName(user.last_name || '');
    }
  }, [user]);

  // Synchronize company list and active selection
  useEffect(() => {
    const targetCid = selectedCompanyId || activeCompany?.id || (availableCompanies && availableCompanies.length > 0 ? availableCompanies[0].id : '');
    if (!targetCid) return;

    if (selectedCompanyId !== targetCid) {
      setSelectedCompanyId(targetCid);
    }

    // Immediately seed company state from activeCompany or availableCompanies cache
    if (!company || company.id !== targetCid) {
      const cached = (activeCompany?.id === targetCid ? activeCompany : null) ||
                     availableCompanies?.find(c => c.id === targetCid) ||
                     availableCompanies?.[0];
      if (cached) {
        setCompany(cached);
        populateCompanyFields(cached);
      }
      loadCompanyData(targetCid);
    }
  }, [availableCompanies, activeCompany, selectedCompanyId]);

  const loadCompanyData = async (compId: string) => {
    if (!compId) return;
    setLoadingCompany(true);
    try {
      const compRes = await api.get(`/api/v1/companies/${compId}/`);
      const comp = compRes.data?.data || compRes.data;
      if (comp) {
        setCompany(comp);
        populateCompanyFields(comp);
        fetchGSTConfig(comp.id);
        fetchMembers(comp.id);
      }
    } catch (err) {
      console.error('Failed to load company details from API:', err);
      // Fallback to in-memory activeCompany or availableCompanies cache if not yet set
      const fallback = (activeCompany?.id === compId ? activeCompany : null) ||
                       availableCompanies?.find(c => c.id === compId);
      if (fallback) {
        setCompany((prev: any) => prev || fallback);
        populateCompanyFields(fallback);
      }
    } finally {
      setLoadingCompany(false);
    }
  };

  const populateCompanyFields = (comp: any) => {
    setName(comp.name || '');
    setGstin(comp.gstin || '');
    setEmail(comp.email || '');
    setPhone(comp.phone || '');
    setAddress(comp.address || '');
    setStateCode(comp.state_code || '');
    setProprietorName(comp.proprietor_name || '');
    setProprietorPhone(comp.proprietor_phone || '');
    setWebsite(comp.website || '');
    setTagline(comp.tagline || '');
    setBankName(comp.bank_name || '');
    setBankAccountNumber(comp.bank_account_number || '');
    setBankIfsc(comp.bank_ifsc || '');
    setBankBranch(comp.bank_branch || '');
    setUpiId(comp.upi_id || '');

    if (comp.signature_data) {
      setSignaturePreview(comp.signature_data);
    } else if (comp.proprietor_signature) {
      const base = API_BASE_URL.endsWith('/') ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
      const cleanPath = comp.proprietor_signature.startsWith('/') ? comp.proprietor_signature : `/${comp.proprietor_signature}`;
      setSignaturePreview(`${base}${cleanPath}`);
    } else {
      setSignaturePreview(null);
    }

    if (comp.stamp_data) {
      setStampPreview(comp.stamp_data);
    } else if (comp.stamp) {
      const base = API_BASE_URL.endsWith('/') ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
      const cleanPath = comp.stamp.startsWith('/') ? comp.stamp : `/${comp.stamp}`;
      setStampPreview(`${base}${cleanPath}`);
    } else {
      setStampPreview(null);
    }

    if (comp.logo_data) {
      setLogoPreview(comp.logo_data);
    } else if (comp.logo) {
      const base = API_BASE_URL.endsWith('/') ? API_BASE_URL.slice(0, -1) : API_BASE_URL;
      const cleanPath = comp.logo.startsWith('/') ? comp.logo : `/${comp.logo}`;
      setLogoPreview(`${base}${cleanPath}`);
    } else {
      setLogoPreview(null);
    }

    // Populate document branding
    const branding = comp.settings?.document_branding || {};
    setAccentColor(branding.accent_color || '#0f172a');
    setLogoPosition(branding.logo_position || 'left');
    setLogoHeight(branding.logo_height || 52);
    setShowLogo(branding.show_logo !== false);
    setShowBrand(branding.show_brand !== false);
    setShowItemDescription(branding.show_item_description !== false);
    setFirmHeaderSize(branding.firm_header_size || 'DEFAULT');
    setItemSortOrder(branding.item_sort_order || 'ORIGINAL');
    setDefaultQrMode(branding.default_qr_mode || 'SMART');
    setWatermarkEnabled(branding.watermark_enabled !== false);
    setShowBankDetails(branding.show_bank_details !== false);
    setShowUpiQr(branding.show_upi_qr !== false);
    setShowTerms(branding.show_terms !== false);
    setShowAmountInWords(branding.show_amount_in_words !== false);
    setShowHsnSummary(branding.show_hsn_summary !== false);
    setDefaultTermsConditions(branding.default_terms_conditions || "1. Goods once sold will not be taken back or exchanged.\n2. Payment terms: 100% advance or as agreed.\n3. Quotation / Proforma valid for 30 days from date of issue.");
    setDefaultNotes(branding.default_notes || "Thank you for considering our commercial proposal. Please reach out for any clarifications.");
    setShowPromoFooter(Boolean(branding.show_promo_footer));
    setPromoTagline(branding.promo_tagline || '');
    setPromoWebsite(branding.promo_website || '');
    setPromoSocial(branding.promo_social || '');
    setPromoSupportPhone(branding.promo_support_phone || '');
    setPromoSupportEmail(branding.promo_support_email || '');
    setPromoMessage(branding.promo_message || '');
    setPromoQrUrl(branding.promo_qr_url || '');

    // Populate settings
    setEnableLedgerMapping(comp.settings?.enable_ledger_mapping || false);
    setEnableManualInvoice(comp.settings?.enable_manual_invoice_number || false);
    setEnableAdvancedItemCreation(comp.settings?.enable_advanced_item_creation || false);
    setEnableBarcodeScanning(comp.settings?.enable_barcode_scanning || false);
    setComplexityLevel(comp.settings?.complexity_level || 1);
    setAllowNegativeStock(comp.settings?.allow_negative_stock !== false);
    setSalesInvoicePrefix(comp.settings?.sales_invoice_prefix || '');
    setPurchaseInvoicePrefix(comp.settings?.purchase_invoice_prefix || '');
    setDeviceCounterCodeState(getDeviceCounterCode(comp.id));
  };

  const handleTabChange = (newTab: string) => {
    setActiveTab(newTab);
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.set('tab', newTab);
      window.history.replaceState({}, '', url.toString());
    }
  };

  const fetchMembers = async (compId?: string) => {
    const cid = compId || currentCompany?.id || selectedCompanyId;
    if (!cid) return;
    setLoadingMembers(true);
    try {
      const res = await api.get(`/api/v1/companies/${cid}/members/`);
      if (res.data?.success) {
        setMembers(res.data.data || []);
      }
    } catch (err) {
      console.error('Failed to fetch company members:', err);
    } finally {
      setLoadingMembers(false);
    }
  };

  const fetchGSTConfig = async (companyId: string) => {
    try {
      const [configRes, preflightRes] = await Promise.allSettled([
        api.get(`/api/v1/gst/config/${companyId}/`),
        api.get(`/api/v1/gst/portal/preflight/${companyId}/`)
      ]);

      if (configRes.status === 'fulfilled' && configRes.value.data?.success && configRes.value.data.config) {
        const c = configRes.value.data.config;
        setPortalConnected(Boolean(c.is_portal_connected));
        setPortalUsername(c.portal_username || c.eway_username || '');
        setPortalExpiresAt(c.token_expires_at || null);
        setPortalOtp('');
        setPortalTxnId('');
        setPortalError(null);
        setPortalErrorCode(null);
        setPortalSuccess(null);
        if (c.is_portal_connected) {
          setPortalStep('connected');
        } else {
          setPortalStep('idle');
        }
      }

      if (preflightRes.status === 'fulfilled' && preflightRes.value.data?.success && preflightRes.value.data.preflight) {
        const pf = preflightRes.value.data.preflight;
        setPortalPreflight(pf);
        if (pf.code === 'GSTIN_MISSING' || pf.code === 'GSTIN_INVALID_FORMAT') {
          setPortalErrorCode(pf.code);
          setPortalError(pf.message);
        }
      }
    } catch (e) {
      console.warn("Could not fetch GST config", e);
    }
  };

  // User Profile Update (Account Settings)
  const handleSaveUserProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string | undefined> = {};
    if (userPassword.trim()) {
      const pwErr = validatePassword(userPassword, { required: true, minLength: 8 });
      if (pwErr) errs.password = pwErr;
      if (userPassword !== userConfirmPassword) {
        errs.confirmPassword = "Passwords do not match.";
      }
    }
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setUserFormErrors(errs);
      toast.error("Invalid password details", firstErr);
      return;
    }
    setUserFormErrors({});
    setSavingUser(true);
    try {
      const payload: any = {
        first_name: userFirstName.trim(),
        last_name: userLastName.trim()
      };
      if (userPassword.trim()) {
        if (userPassword !== userConfirmPassword) {
          toast.error("Passwords do not match", "Please make sure password confirmation matches.");
          setSavingUser(false);
          return;
        }
        payload.password = userPassword;
      }
      const res = await api.patch(`/api/v1/auth/me/`, payload);
      if (res.data?.success) {
        toast.success("Profile Updated", "Your personal details have been saved.");
        setUserPassword('');
        setUserConfirmPassword('');
        await refreshUser();
      }
    } catch (err: any) {
      toast.error("Failed to update profile", err.response?.data?.error || err.message);
    } finally {
      setSavingUser(false);
    }
  };

  // Create New Company Handler
  const handleCreateCompany = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string | undefined> = {
      name: validateTextField(newCompName, "Company / Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }),
      gstin: validateGSTIN(newCompGstin, { stateCode: newCompStateCode }),
      stateCode: validateStateCode(newCompStateCode),
      phone: validatePhone(newCompPhone),
      email: validateEmail(newCompEmail),
    };
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setNewCompErrors(errs);
      toast.error("Please fix company details", firstErr);
      return;
    }
    setNewCompErrors({});
    setCreatingCompany(true);
    try {
      const payload = {
        name: newCompName.trim(),
        legal_name: newCompName.trim(),
        gstin: newCompGstin.trim().toUpperCase(),
        state_code: newCompStateCode.trim(),
        phone: newCompPhone.trim(),
        email: newCompEmail.trim(),
        address: newCompAddress.trim(),
        proprietor_name: newCompProprietor.trim()
      };
      const res = await api.post(`/api/v1/companies/`, payload);
      const created = res.data?.data || res.data;
      if (created && created.id) {
        toast.success("Company Created Successfully!", `${created.name} is now ready with pre-configured accounts.`);
        setIsAddCompanyModalOpen(false);
        setNewCompName('');
        setNewCompGstin('');
        setNewCompStateCode('');
        setNewCompPhone('');
        setNewCompEmail('');
        setNewCompAddress('');
        setNewCompProprietor('');
        await refreshCompanies();
        setActiveCompany(created);
        setSelectedCompanyId(created.id);
        await loadCompanyData(created.id);
        handleTabChange('firm-profile');
      }
    } catch (err: any) {
      toast.error("Failed to create company", err.response?.data?.error || err.message);
    } finally {
      setCreatingCompany(false);
    }
  };

  // Save Company Settings & Branding
  const saveCompanySettings = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    if (activeTab === 'firm-profile') {
      const errs: Record<string, string | undefined> = {
        name: validateTextField(name, "Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }),
        gstin: validateGSTIN(gstin, { stateCode }),
        stateCode: validateStateCode(stateCode),
        email: validateEmail(email),
        phone: validatePhone(phone),
        website: validateWebsiteUrl(website),
        proprietorPhone: validatePhone(proprietorPhone),
        bankAccountNumber: validateBankAccountNumber(bankAccountNumber),
        bankIfsc: validateIFSC(bankIfsc),
        upiId: validateUPI(upiId),
      };
      const firstErr = getFirstValidationError(errs);
      if (firstErr) {
        setFirmErrors(errs);
        toast.error("Please fix firm profile errors", firstErr);
        return;
      }
      setFirmErrors({});
    }
    setSaving(true);
    try {
      // 1. Update Settings & Document Branding
      await api.patch(`/api/v1/companies/${comp.id}/update_settings/`, {
        enable_ledger_mapping: enableLedgerMapping,
        enable_manual_invoice_number: enableManualInvoice,
        enable_advanced_item_creation: enableAdvancedItemCreation,
        enable_barcode_scanning: enableBarcodeScanning,
        complexity_level: complexityLevel,
        allow_negative_stock: allowNegativeStock,
        sales_invoice_prefix: salesInvoicePrefix,
        purchase_invoice_prefix: purchaseInvoicePrefix,
        document_branding: {
          accent_color: accentColor,
          logo_position: logoPosition,
          logo_height: Number(logoHeight),
          show_logo: showLogo,
          show_brand: showBrand,
          show_item_description: showItemDescription,
          firm_header_size: firmHeaderSize,
          item_sort_order: itemSortOrder,
          default_qr_mode: defaultQrMode,
          watermark_enabled: watermarkEnabled,
          show_bank_details: showBankDetails,
          show_upi_qr: showUpiQr,
          show_terms: showTerms,
          show_amount_in_words: showAmountInWords,
          show_hsn_summary: showHsnSummary,
          default_terms_conditions: defaultTermsConditions,
          default_notes: defaultNotes,
          show_promo_footer: showPromoFooter,
          promo_tagline: promoTagline,
          promo_website: promoWebsite,
          promo_social: promoSocial,
          promo_support_phone: promoSupportPhone,
          promo_support_email: promoSupportEmail,
          promo_message: promoMessage,
          promo_qr_url: promoQrUrl,
        }
      });

      // 2. Update Profile & Legal Info
      const formData = new FormData();
      formData.append('name', name);
      formData.append('gstin', gstin);
      formData.append('email', email);
      formData.append('phone', phone);
      formData.append('website', website);
      formData.append('address', address);
      formData.append('state_code', stateCode);
      const sName = getStateName(stateCode);
      if (sName) {
        formData.append('state_name', sName);
      }
      formData.append('proprietor_name', proprietorName);
      formData.append('proprietor_phone', proprietorPhone);
      if (signature) {
        formData.append('proprietor_signature', signature);
      }
      if (signaturePreview) {
        formData.append('signature_data', signaturePreview);
      } else {
        formData.append('signature_data', '');
      }

      if (stamp) {
        formData.append('stamp', stamp);
      }
      if (stampPreview) {
        formData.append('stamp_data', stampPreview);
      } else {
        formData.append('remove_stamp', 'true');
        formData.append('stamp_data', '');
      }

      if (logo) {
        formData.append('logo', logo);
      }
      if (logoPreview) {
        formData.append('logo_data', logoPreview);
      } else {
        formData.append('remove_logo', 'true');
        formData.append('logo_data', '');
      }

      formData.append('tagline', tagline);
      formData.append('bank_name', bankName);
      formData.append('bank_account_number', bankAccountNumber);
      formData.append('bank_ifsc', bankIfsc);
      formData.append('bank_branch', bankBranch);
      formData.append('upi_id', upiId);
      
      await api.patch(`/api/v1/companies/${comp.id}/`, formData, { 
        headers: {
          'Content-Type': 'multipart/form-data'
        }
      });
      
      if (comp?.id) {
        setDeviceCounterCode(deviceCounterCode, comp.id);
        if (salesInvoicePrefix) {
          localStorage.setItem(`vouch_company_prefix_${comp.id}`, salesInvoicePrefix.trim());
        }
        localStorage.setItem('vouch_show_brand_in_sales_invoice', String(showBrand));
        localStorage.setItem('vouch_show_item_desc_in_sales_invoice', String(showItemDescription));
        localStorage.setItem('vouch_print_firm_header_size', firmHeaderSize);
        localStorage.setItem('vouch_print_item_sort_order', itemSortOrder);
        localStorage.setItem('vouch_print_qr_mode', defaultQrMode);
      }

      toast.success('Settings Saved Successfully', `Changes saved for ${name || comp.name}.`);
      await refreshCompanies();
      loadCompanyData(comp.id);
    } catch (err: any) {
      console.error(err);
      toast.error('Failed to update settings', err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleLogoChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setLogo(file);
      const reader = new FileReader();
      reader.onloadend = () => {
        if (typeof reader.result === 'string') {
          setLogoPreview(reader.result);
        }
      };
      reader.readAsDataURL(file);
    }
  };

  const handleStampChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setStamp(file);
      const reader = new FileReader();
      reader.onloadend = () => {
        if (typeof reader.result === 'string') {
          setStampPreview(reader.result);
        }
      };
      reader.readAsDataURL(file);
    }
  };

  const handleSignatureChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      setSignature(file);
      const reader = new FileReader();
      reader.onloadend = () => {
        if (typeof reader.result === 'string') {
          setSignaturePreview(reader.result);
        }
      };
      reader.readAsDataURL(file);
    }
  };

  // Team RBAC Handlers
  const handleInviteMember = async (e: React.FormEvent) => {
    e.preventDefault();
    const compId = currentCompany?.id;
    const emailErr = validateEmail(inviteEmail, { required: true });
    if (emailErr) {
      setInviteEmailError(emailErr);
      toast.error('Invalid email address', emailErr);
      return;
    }
    if (!compId) return;
    setInviteEmailError(undefined);
    setInviting(true);
    try {
      const res = await api.post(
        `/api/v1/companies/${compId}/members/`,
        { email: inviteEmail.trim(), role: inviteRole }
      );
      if (res.data?.success) {
        toast.success('Team member invited', res.data.message);
        setIsInviteModalOpen(false);
        setInviteEmail('');
        fetchMembers(compId);
      }
    } catch (err: any) {
      toast.error('Failed to invite member', err.response?.data?.error || err.message);
    } finally {
      setInviting(false);
    }
  };

  const handleUpdateRole = async (memberId: string, newRole: string) => {
    const compId = currentCompany?.id;
    if (!compId) return;
    try {
      const res = await api.patch(
        `/api/v1/companies/${compId}/members/${memberId}/`,
        { role: newRole }
      );
      if (res.data?.success) {
        toast.success('Role updated', `Member role changed to ${newRole}`);
        fetchMembers(compId);
      }
    } catch (err: any) {
      toast.error('Failed to update role', err.response?.data?.error || err.message);
    }
  };

  const handleRemoveMember = async (memberId: string, memberEmail: string) => {
    const compId = currentCompany?.id;
    if (!compId) return;
    if (!confirm(`Are you sure you want to remove ${memberEmail} from this company?`)) return;
    try {
      const res = await api.delete(
        `/api/v1/companies/${compId}/members/${memberId}/`
      );
      if (res.data?.success) {
        toast.success('Member removed', `${memberEmail} has been removed.`);
        fetchMembers(compId);
      }
    } catch (err: any) {
      toast.error('Failed to remove member', err.response?.data?.error || err.message);
    }
  };

  // Diagnostics Handlers
  const handleSyncTaxLedgers = async () => {
    const compId = currentCompany?.id;
    if (!compId) return;
    setSyncingTax(true);
    try {
      const res = await api.post(`/api/v1/accounting/sync-tax-ledgers/${compId}/`, {});
      if (res.data?.success) {
        toast.success('Tax ledgers aligned', res.data.message || 'CGST, SGST, IGST ledgers verified.');
      } else {
        toast.error('Tax sync failed', res.data?.error);
      }
    } catch (err: any) {
      toast.error('Tax alignment failed', err.response?.data?.error || err.message);
    } finally {
      setSyncingTax(false);
    }
  };

  const handleRebuildBalances = async () => {
    const compId = currentCompany?.id;
    if (!compId) return;
    setRebuildingBalances(true);
    try {
      const res = await api.post(`/api/v1/accounting/rebuild-balances/${compId}/`, {});
      if (res.data?.success) {
        toast.success('Ledger balances rebuilt', res.data.message || 'All balances recomputed from entries.');
      } else {
        toast.error('Rebuild failed', res.data?.error);
      }
    } catch (err: any) {
      toast.error('Rebuild failed', err.response?.data?.error || err.message);
    } finally {
      setRebuildingBalances(false);
    }
  };

  // GST Portal OTP Handlers
  const handleRequestPortalOTP = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    setPortalLoading(true);
    setPortalError(null);
    setPortalErrorCode(null);
    setPortalSuccess(null);
    try {
      const res = await api.post(`/api/v1/gst/portal/request-otp/`, {
        company_id: comp.id,
        gstin: gstin || comp.gstin,
        username: (portalUsername || gstin || comp.gstin || '').trim(),
      });
      if (res.data?.success) {
        setPortalTxnId(res.data.txn_id || '');
        setPortalStep('otp');
        setOtpCooldown(res.data.cooldown_seconds || 30);
        setPortalSuccess(res.data.message || "A verification OTP has been sent to your registered GST Portal mobile and email.");
        toast.success("GST Portal OTP Requested", "Check your registered mobile number for the OTP.");
      } else {
        setPortalError(res.data?.error || "We couldn't send the OTP. Please verify your GST Portal username and try again.");
        if (res.data?.code) setPortalErrorCode(res.data.code);
      }
    } catch (err: any) {
      const data = err.response?.data;
      const backendError = data?.error || data?.message;
      setPortalError(backendError || "We couldn't connect to the GST Portal right now. Please try again.");
      if (data?.code) setPortalErrorCode(data.code);
    } finally {
      setPortalLoading(false);
    }
  };

  const handleVerifyPortalOTP = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    setPortalLoading(true);
    setPortalError(null);
    setPortalErrorCode(null);
    try {
      const res = await api.post(`/api/v1/gst/portal/verify-otp/`, {
        company_id: comp.id,
        otp: portalOtp.trim(),
        txn_id: portalTxnId,
        gstin: gstin || comp.gstin,
        username: (portalUsername || gstin || comp.gstin || '').trim(),
      });
      if (res.data?.success) {
        setPortalConnected(true);
        setPortalStep('connected');
        setPortalSuccess("Your GST Portal account is connected successfully.");
        toast.success("GST Portal Connected", "Your account is verified and securely connected.");
        fetchGSTConfig(comp.id);
      } else {
        setPortalError(res.data?.error || "The OTP entered is incorrect or has expired. Please check and try again.");
        if (res.data?.code) setPortalErrorCode(res.data.code);
      }
    } catch (err: any) {
      const data = err.response?.data;
      const backendError = data?.error || data?.message;
      setPortalError(backendError || "The OTP entered is incorrect or has expired. Please check and try again.");
      if (data?.code) setPortalErrorCode(data.code);
    } finally {
      setPortalLoading(false);
    }
  };

  const handleDisconnectPortalSession = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    setPortalLoading(true);
    setPortalError(null);
    try {
      const res = await api.post(`/api/v1/gst/portal/disconnect/`, {
        company_id: comp.id
      });
      if (res.data?.success) {
        setPortalConnected(false);
        setPortalExpiresAt(null);
        setPortalStep('idle');
        setPortalSuccess(null);
        setPortalOtp('');
        toast.success("GST Session Disconnected", "Active portal session has been logged out.");
      } else {
        toast.error("Failed to disconnect", res.data?.error || "Error revoking session.");
      }
    } catch (err: any) {
      toast.error("Failed to disconnect", err.response?.data?.error || "Unable to revoke session.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleRefreshPortalSession = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    setPortalLoading(true);
    setPortalError(null);
    try {
      const res = await api.post(`/api/v1/gst/portal/refresh/`, {
        company_id: comp.id
      });
      if (res.data?.success) {
        setPortalConnected(true);
        setPortalExpiresAt(res.data.token_expires_at || null);
        toast.success("GST Session Refreshed", res.data.message || "Active portal session extended successfully.");
        fetchGSTConfig(comp.id);
      } else {
        toast.error("Refresh Failed", res.data?.error || "Could not refresh session.");
      }
    } catch (err: any) {
      toast.error("Refresh Failed", err.response?.data?.error || "Unable to refresh session.");
    } finally {
      setPortalLoading(false);
    }
  };

  // Delete Company Handler
  const handleDeleteCompany = async () => {
    const comp = currentCompany;
    if (!comp?.id) return;
    if (deleteConfirmName.trim() !== comp.name.trim()) {
      toast.error('Company name does not match', 'Please type the exact company name to confirm deletion.');
      return;
    }
    setDeletingCompany(true);
    try {
      const res = await api.delete(`/api/v1/companies/${comp.id}/`);
      if (res.data?.success || res.status === 200 || res.status === 204) {
        toast.success('Company deleted', 'Company data has been archived/deleted.');
        await refreshCompanies();
        if (availableCompanies.length > 1) {
          const next = availableCompanies.find(c => c.id !== company.id) || availableCompanies[0];
          setActiveCompany(next);
          setSelectedCompanyId(next.id);
          loadCompanyData(next.id);
          setIsDeleteModalOpen(false);
        } else {
          removeTokens();
          router.push('/login');
        }
      }
    } catch (err: any) {
      toast.error('Deletion failed', err.response?.data?.error || err.message);
    } finally {
      setDeletingCompany(false);
    }
  };

  const sampleDoc = useMemo(() => ({
    id: 'preview-sample',
    proforma_number: 'PI-26-27-0042',
    date: new Date().toISOString().split('T')[0],
    valid_until: new Date(Date.now() + 30 * 86400000).toISOString().split('T')[0],
    proforma_type: 'PROFORMA',
    status: 'SENT',
    buyer_name: 'Acme Technologies Pvt Ltd',
    buyer_address: '402 Cyber City, DLF Phase 2, Gurugram, Haryana - 122002',
    buyer_gstin: '06AAACA1234A1Z5',
    buyer_state_code: '06',
    buyer_phone: '+91 98765 43210',
    buyer_email: 'accounts@acmetech.com',
    subtotal: 125000,
    taxable_amount: 125000,
    cgst_amount: 11250,
    sgst_amount: 11250,
    igst_amount: 0,
    total_tax: 22500,
    cartage_amount: 500,
    round_off: 0,
    total_amount: 148000,
    terms_and_conditions: defaultTermsConditions,
    customer_notes: defaultNotes,
    items: [
      {
        item_name: 'Industrial Transmission Belts (Size 42)',
        description: 'Heavy-duty synthetic rubber transmission belt with polyester cord.',
        hsn_code: '40103990',
        quantity: 100,
        unit: 'PCS',
        rate: 1000,
        discount_percent: 0,
        taxable_amount: 100000,
        gst_rate: 18,
        total_amount: 118000,
      },
      {
        item_name: 'High-Temperature Industrial Conveyor Belt',
        description: 'Multi-ply heat resistant conveyor belt with vulcanized edges.',
        hsn_code: '40101290',
        quantity: 1,
        unit: 'MTR',
        rate: 25000,
        discount_percent: 0,
        taxable_amount: 25000,
        gst_rate: 18,
        total_amount: 29500,
      }
    ]
  }), [defaultTermsConditions, defaultNotes]);

  // Is current tab an editable company form tab?
  const isCompanyFormTab = ['firm-profile', 'branding', 'invoicing-inventory'].includes(activeTab);

  return (
    <DashboardLayout>
      <div className="pb-16 max-w-7xl mx-auto space-y-6">
        
        {/* HEADER BREADCRUMB & TITLE */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3 border-b border-border/40 pb-4">
          <div>
            <div className="flex items-center gap-2">
              <span className="px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider bg-primary/10 text-primary border border-primary/20 rounded-md">
                Settings & Workspaces
              </span>
            </div>
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-foreground mt-1">
              Settings
            </h1>
            <p className="text-xs text-muted-foreground mt-0.5">
              Manage your personal user account, multi-company workspaces, and entity billing rules
            </p>
          </div>

          {/* Top Actions: Save button or Add Company button */}
          <div className="flex items-center gap-2">
            {isCompanyFormTab && !isReadOnly && (
              <button
                onClick={saveCompanySettings}
                disabled={saving}
                className="px-4 py-2 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold shadow-sm transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50"
              >
                <Save className={`w-3.5 h-3.5 ${saving ? 'animate-spin' : ''}`} />
                <span>{saving ? 'Saving Changes...' : 'Save Settings'}</span>
              </button>
            )}
            <button
              onClick={() => setIsAddCompanyModalOpen(true)}
              className="px-3.5 py-2 rounded-xl border border-primary/30 bg-primary/10 hover:bg-primary/20 text-primary text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer shadow-2xs"
            >
              <Plus className="w-3.5 h-3.5 stroke-[2.5]" />
              <span>Add New Company</span>
            </button>
          </div>
        </div>

        {/* READ ONLY NOTIFICATION IF VIEWER */}
        {isReadOnly && (
          <div className="bg-amber-500/10 border border-amber-500/30 text-amber-500 p-3.5 rounded-xl text-xs flex items-center gap-2">
            <Lock className="w-4 h-4 shrink-0" />
            <span>You are currently viewing settings in read-only mode with the Viewer role. Changes cannot be saved.</span>
          </div>
        )}

        {/* TWO-COLUMN LAYOUT: SIDEBAR NAVIGATION + CONTENT PANE */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          
          {/* ================= LEFT COLUMN: SETTINGS SIDEBAR ================= */}
          <div className="lg:col-span-4 xl:col-span-3 space-y-5">
            
            {/* GROUP 1: ACCOUNT SETTINGS */}
            <div className="bg-card border border-border/50 rounded-2xl p-3 shadow-2xs space-y-1">
              <div className="px-3 py-1.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/70 flex items-center gap-1.5">
                <UserIcon className="w-3 h-3 text-primary" />
                <span>Account Settings</span>
              </div>

              <button
                onClick={() => handleTabChange('account-profile')}
                className={`w-full text-left px-3 py-2 rounded-xl text-xs transition-all flex items-center justify-between cursor-pointer ${
                  activeTab === 'account-profile'
                    ? 'bg-primary/10 text-primary font-bold border border-primary/20 shadow-2xs'
                    : 'text-muted-foreground hover:text-foreground hover:bg-muted/60 font-medium'
                }`}
              >
                <div className="flex items-center gap-2.5 truncate">
                  <ShieldCheck className="w-4 h-4 shrink-0" />
                  <span className="truncate">My Profile & Security</span>
                </div>
                <ChevronRight className="w-3 h-3 text-muted-foreground/60 shrink-0" />
              </button>

              <button
                onClick={() => handleTabChange('account-companies')}
                className={`w-full text-left px-3 py-2 rounded-xl text-xs transition-all flex items-center justify-between cursor-pointer ${
                  activeTab === 'account-companies'
                    ? 'bg-primary/10 text-primary font-bold border border-primary/20 shadow-2xs'
                    : 'text-muted-foreground hover:text-foreground hover:bg-muted/60 font-medium'
                }`}
              >
                <div className="flex items-center gap-2.5 truncate">
                  <Briefcase className="w-4 h-4 shrink-0" />
                  <span className="truncate">Companies & Entities</span>
                </div>
                <span className="px-1.5 py-0.5 rounded-full text-[10px] font-mono font-bold bg-muted text-foreground">
                  {availableCompanies.length}
                </span>
              </button>
            </div>

            {/* GROUP 2: COMPANY SETTINGS (WITH INLINE ENTITY PICKER) */}
            <div className="bg-card border border-border/50 rounded-2xl p-3 shadow-2xs space-y-2">
              <div className="px-3 py-1.5 flex items-center justify-between">
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground/70 flex items-center gap-1.5">
                  <Building className="w-3 h-3 text-blue-500" />
                  <span>Company Settings</span>
                </span>
              </div>

              {/* Entity Context Switcher Box */}
              <div className="p-2.5 rounded-xl bg-muted/40 border border-border/40 space-y-1">
                <div className="text-[10px] text-muted-foreground font-semibold flex items-center justify-between">
                  <span>Selected Firm:</span>
                  <span className="font-mono text-[9px] uppercase px-1.5 py-0.2 rounded bg-primary/10 text-primary">
                    {currentCompany?.gstin ? 'GST Registered' : 'Active'}
                  </span>
                </div>
                <select
                  value={selectedCompanyId || currentCompany?.id || ''}
                  onChange={(e) => {
                    const cid = e.target.value;
                    setSelectedCompanyId(cid);
                    const found = availableCompanies.find(c => c.id === cid);
                    if (found) {
                      setActiveCompany(found);
                      setCompany(found);
                      populateCompanyFields(found);
                    }
                    loadCompanyData(cid);
                  }}
                  className="w-full text-xs font-bold text-foreground bg-card border border-border/60 rounded-lg p-2 outline-none focus:ring-1 focus:ring-primary cursor-pointer truncate"
                >
                  {availableCompanies.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name} {activeCompany?.id === c.id ? '(Active)' : ''}
                    </option>
                  ))}
                </select>
              </div>

              {/* Company Sub-Navigation Items */}
              <div className="space-y-0.5 pt-1">
                {[
                  { id: 'firm-profile', label: 'Firm Details & Profile', icon: Building },
                  { id: 'gst-registrations', label: 'GST Registrations (Multi-GSTIN)', icon: ShieldCheck },
                  { id: 'branding', label: 'Document Branding', icon: Palette },
                  { id: 'invoicing-inventory', label: 'Invoicing & Inventory', icon: Sliders },
                  { id: 'gst-portal', label: 'GST Portal Direct Connect', icon: Globe },
                  { id: 'team', label: 'Team & Roles (RBAC)', icon: Users },
                  { id: 'financial-years', label: 'Financial Year & Period', icon: Calendar },
                  { id: 'billing', label: 'Billing & Subscriptions', icon: CreditCard },
                  { id: 'maintenance', label: 'Diagnostics & Balancing', icon: Wrench },
                  { id: 'danger-zone', label: 'Danger Zone', icon: AlertTriangle, danger: true },
                ].map((item) => {
                  const Icon = item.icon;
                  const isActive = activeTab === item.id;
                  return (
                    <button
                      key={item.id}
                      onClick={() => handleTabChange(item.id)}
                      className={`w-full text-left px-3 py-2 rounded-xl text-xs transition-all flex items-center justify-between cursor-pointer ${
                        isActive
                          ? item.danger
                            ? 'bg-rose-500/10 text-rose-500 font-bold border border-rose-500/30'
                            : 'bg-primary/10 text-primary font-bold border border-primary/20 shadow-2xs'
                          : item.danger
                          ? 'text-rose-500/80 hover:text-rose-500 hover:bg-rose-500/5 font-medium'
                          : 'text-muted-foreground hover:text-foreground hover:bg-muted/60 font-medium'
                      }`}
                    >
                      <div className="flex items-center gap-2.5 truncate">
                        <Icon className={`w-4 h-4 shrink-0 ${item.danger ? 'text-rose-500' : ''}`} />
                        <span className="truncate">{item.label}</span>
                      </div>
                      <ChevronRight className="w-3 h-3 text-muted-foreground/60 shrink-0" />
                    </button>
                  );
                })}
              </div>
            </div>

          </div>

          {/* ================= RIGHT COLUMN: SETTINGS CONTENT PANE ================= */}
          <div className="lg:col-span-8 xl:col-span-9 space-y-6">

            {/* FALLBACK WHEN NO COMPANY IS LOADED YET FOR COMPANY SETTINGS */}
            {!currentCompany && activeTab !== 'account-profile' && activeTab !== 'account-companies' && (
              <div className="bg-card border border-border/50 rounded-2xl p-12 text-center space-y-4 shadow-2xs animate-in fade-in duration-200">
                <div className="w-12 h-12 rounded-2xl bg-primary/10 text-primary flex items-center justify-center mx-auto">
                  <Building className="w-6 h-6 animate-pulse" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-foreground">Loading Company Profile...</h3>
                  <p className="text-xs text-muted-foreground mt-1 max-w-sm mx-auto">
                    Retrieving statutory settings, multi-GSTIN registrations, and company preferences.
                  </p>
                </div>
              </div>
            )}

            {/* TAB 1: MY PROFILE & SECURITY (ACCOUNT SETTINGS) */}
            {activeTab === 'account-profile' && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-6">
                  <div className="flex items-center gap-3 border-b border-border/40 pb-4">
                    <div className="p-2.5 rounded-xl bg-primary/10 text-primary">
                      <UserIcon className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-foreground">User Profile & Account</h2>
                      <p className="text-xs text-muted-foreground">Manage your personal details and authentication credentials</p>
                    </div>
                  </div>

                  <form onSubmit={handleSaveUserProfile} noValidate className="space-y-5">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">First Name</label>
                        <input
                          type="text"
                          maxLength={100}
                          value={userFirstName}
                          onChange={(e) => setUserFirstName(e.target.value)}
                          placeholder="Your first name"
                          className="w-full bg-muted/30 border border-input text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">Last Name</label>
                        <input
                          type="text"
                          maxLength={100}
                          value={userLastName}
                          onChange={(e) => setUserLastName(e.target.value)}
                          placeholder="Your last name"
                          className="w-full bg-muted/30 border border-input text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">Registered Email</label>
                        <input
                          type="email"
                          value={user?.email || ''}
                          disabled
                          className="w-full bg-muted/60 border border-input text-muted-foreground text-sm p-2.5 rounded-xl outline-none cursor-not-allowed font-mono"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">Global System Role</label>
                        <div className="flex items-center gap-2 h-[42px] px-3 bg-muted/30 border border-input rounded-xl">
                          <Shield className="w-4 h-4 text-primary" />
                          <span className="text-xs font-mono font-bold text-foreground uppercase">{currentUserRole || 'OWNER'}</span>
                        </div>
                      </div>
                    </div>

                    {/* Change Password Block */}
                    <div className="pt-4 border-t border-border/40 space-y-4">
                      <div>
                        <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Change Password</h3>
                        <p className="text-[11px] text-muted-foreground mt-0.5">Leave blank if you do not wish to update your login password.</p>
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div>
                          <label className="block text-xs font-semibold text-muted-foreground mb-1">New Password</label>
                          <input
                            type="password"
                            value={userPassword}
                            onChange={(e) => {
                              setUserPassword(e.target.value);
                              if (userFormErrors.password) setUserFormErrors((p) => ({ ...p, password: e.target.value ? validatePassword(e.target.value, { minLength: 8 }) : undefined }));
                            }}
                            placeholder="••••••••••••"
                            aria-invalid={Boolean(userFormErrors.password)}
                            className={`w-full bg-muted/30 border ${getFieldBorderClass(userFormErrors.password)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                          />
                          <FieldError message={userFormErrors.password} />
                        </div>
                        <div>
                          <label className="block text-xs font-semibold text-muted-foreground mb-1">Confirm New Password</label>
                          <input
                            type="password"
                            value={userConfirmPassword}
                            onChange={(e) => {
                              setUserConfirmPassword(e.target.value);
                              if (userFormErrors.confirmPassword) setUserFormErrors((p) => ({ ...p, confirmPassword: e.target.value !== userPassword ? 'Passwords do not match.' : undefined }));
                            }}
                            placeholder="••••••••••••"
                            aria-invalid={Boolean(userFormErrors.confirmPassword)}
                            className={`w-full bg-muted/30 border ${getFieldBorderClass(userFormErrors.confirmPassword)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                          />
                          <FieldError message={userFormErrors.confirmPassword} />
                        </div>
                      </div>
                    </div>

                    <div className="flex justify-end pt-2">
                      <button
                        type="submit"
                        disabled={savingUser}
                        className="px-5 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold shadow-sm transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50"
                      >
                        <Save className={`w-3.5 h-3.5 ${savingUser ? 'animate-spin' : ''}`} />
                        <span>{savingUser ? 'Updating Profile...' : 'Update Account Profile'}</span>
                      </button>
                    </div>
                  </form>
                </div>

                {/* Permanent User Account Deletion (In-App + Web Link) */}
                <div className="bg-card border border-rose-500/30 rounded-2xl p-6 shadow-2xs flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                  <div className="space-y-1">
                    <h3 className="text-sm font-bold text-rose-600 dark:text-rose-400 flex items-center gap-2">
                      <Trash2 className="w-4 h-4 shrink-0" />
                      <span>Permanent Account Deletion</span>
                    </h3>
                    <p className="text-xs text-muted-foreground leading-relaxed max-w-xl">
                      Permanently anonymize your user profile, revoke all active sessions, and detach
                      or archive eligible single-user workspaces in accordance with privacy and
                      accounting retention rules.
                    </p>
                  </div>
                  <Link
                    href="/delete-account"
                    className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold transition-colors shrink-0"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete My Account</span>
                  </Link>
                </div>
              </div>
            )}

            {/* TAB 2: COMPANIES & ENTITIES HUB (ACCOUNT SETTINGS) */}
            {activeTab === 'account-companies' && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border/40 pb-4">
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 rounded-xl bg-blue-500/10 text-blue-500">
                        <Briefcase className="w-5 h-5" />
                      </div>
                      <div>
                        <h2 className="text-base font-bold text-foreground">Companies & Workspaces Hub</h2>
                        <p className="text-xs text-muted-foreground">Manage multi-entity businesses, switch active workspace, or register a new firm</p>
                      </div>
                    </div>

                    <button
                      onClick={() => setIsAddCompanyModalOpen(true)}
                      className="px-3.5 py-2 rounded-xl bg-primary text-primary-foreground hover:bg-primary/90 text-xs font-bold flex items-center gap-1.5 cursor-pointer shadow-sm transition-all shrink-0"
                    >
                      <Plus className="w-3.5 h-3.5 stroke-[2.5]" />
                      <span>Add New Company</span>
                    </button>
                  </div>

                  {/* List of Companies */}
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {availableCompanies.map((comp) => {
                      const isCurrentActive = activeCompany?.id === comp.id;
                      const isBeingEdited = selectedCompanyId === comp.id;
                      return (
                        <div
                          key={comp.id}
                          className={`p-4 rounded-2xl border transition-all space-y-3 ${
                            isCurrentActive
                              ? 'bg-primary/5 border-primary/40 shadow-xs'
                              : 'bg-card border-border/60 hover:border-border'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="flex items-center gap-2.5 min-w-0">
                              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-primary/20 to-primary/5 border border-primary/20 flex items-center justify-center text-sm font-bold text-primary shrink-0 uppercase">
                                {comp.name[0]}
                              </div>
                              <div className="min-w-0">
                                <h3 className="font-bold text-sm text-foreground truncate">{comp.name}</h3>
                                <p className="text-[11px] font-mono text-muted-foreground truncate">
                                  {comp.gstin || 'Unregistered / Composition'}
                                </p>
                              </div>
                            </div>

                            {isCurrentActive && (
                              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border border-emerald-500/25 shrink-0 flex items-center gap-1">
                                <CheckCircle className="w-2.5 h-2.5" />
                                <span>Active</span>
                              </span>
                            )}
                          </div>

                          <div className="text-[11px] text-muted-foreground space-y-1 pt-1 border-t border-border/30">
                            <div className="truncate"><strong>State:</strong> {comp.state_code ? `${comp.state_code} (${getStateName(comp.state_code)})` : 'N/A'}</div>
                            {comp.address && <div className="truncate"><strong>Address:</strong> {comp.address}</div>}
                          </div>

                          <div className="flex items-center gap-2 pt-2">
                            {!isCurrentActive ? (
                              <button
                                onClick={() => {
                                  setActiveCompany(comp);
                                  setSelectedCompanyId(comp.id);
                                  loadCompanyData(comp.id);
                                  toast.success(`Switched to ${comp.name}`);
                                }}
                                className="flex-1 py-1.5 px-3 rounded-xl border border-border/60 bg-muted/30 hover:bg-muted text-xs font-semibold text-foreground transition-all cursor-pointer text-center"
                              >
                                Switch Workspace
                              </button>
                            ) : (
                              <div className="flex-1 py-1.5 px-3 rounded-xl bg-emerald-500/10 text-emerald-600 text-xs font-semibold text-center">
                                Current Workspace
                              </div>
                            )}

                            <button
                              onClick={() => {
                                setSelectedCompanyId(comp.id);
                                loadCompanyData(comp.id);
                                handleTabChange('firm-profile');
                              }}
                              className="py-1.5 px-3 rounded-xl bg-primary/10 hover:bg-primary/20 text-primary text-xs font-semibold transition-all cursor-pointer flex items-center gap-1"
                              title="Edit this company's profile & settings"
                            >
                              <span>Configure</span>
                              <ChevronRight className="w-3 h-3" />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {/* TAB 3: FIRM PROFILE & DETAILS (COMPANY SETTINGS) */}
            {activeTab === 'firm-profile' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-6">
                  <div className="flex items-center gap-3 border-b border-border/40 pb-4">
                    <div className="p-2.5 rounded-xl bg-primary/10 text-primary">
                      <Building className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-foreground">Firm Details & Profile</h2>
                      <p className="text-xs text-muted-foreground">Statutory business registration, address, and settlement bank accounts</p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Firm Name *</label>
                      <input
                        type="text"
                        maxLength={FORM_MAX_LENGTHS.name}
                        value={name}
                        onChange={(e) => {
                          setName(e.target.value);
                          if (firmErrors.name) setFirmErrors((p) => ({ ...p, name: validateTextField(e.target.value, "Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
                        }}
                        onBlur={() => setFirmErrors((p) => ({ ...p, name: validateTextField(name, "Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }))}
                        aria-invalid={Boolean(firmErrors.name)}
                        className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.name)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                      />
                      <FieldError message={firmErrors.name} />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">GSTIN</label>
                      <input
                        type="text"
                        maxLength={FORM_MAX_LENGTHS.gstin}
                        value={gstin}
                        onChange={(e) => {
                          const val = sanitizeGstinInput(e.target.value);
                          setGstin(val);
                          if (val.length >= 2 && !stateCode && getStateByCode(val.slice(0, 2))) {
                            setStateCode(val.slice(0, 2));
                          }
                          if (firmErrors.gstin || val.length === 15 || val.length === 0) {
                            setFirmErrors((p) => ({ ...p, gstin: validateGSTIN(val, { stateCode }) }));
                          }
                        }}
                        onBlur={() => setFirmErrors((p) => ({ ...p, gstin: validateGSTIN(gstin, { stateCode }) }))}
                        aria-invalid={Boolean(firmErrors.gstin)}
                        className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.gstin)} text-foreground text-sm p-2.5 rounded-xl outline-none uppercase font-mono focus:ring-1 focus:ring-primary`}
                      />
                      <FieldError message={firmErrors.gstin} />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Email</label>
                      <input
                        type="email"
                        maxLength={FORM_MAX_LENGTHS.email}
                        value={email}
                        onChange={(e) => {
                          setEmail(e.target.value);
                          if (firmErrors.email) setFirmErrors((p) => ({ ...p, email: validateEmail(e.target.value) }));
                        }}
                        onBlur={() => setFirmErrors((p) => ({ ...p, email: validateEmail(email) }))}
                        aria-invalid={Boolean(firmErrors.email)}
                        className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.email)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                      />
                      <FieldError message={firmErrors.email} />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Phone</label>
                      <input
                        type="tel"
                        inputMode="tel"
                        maxLength={FORM_MAX_LENGTHS.phone}
                        value={phone}
                        onChange={(e) => {
                          const v = sanitizePhoneInput(e.target.value);
                          setPhone(v);
                          if (firmErrors.phone) setFirmErrors((p) => ({ ...p, phone: validatePhone(v) }));
                        }}
                        onBlur={() => setFirmErrors((p) => ({ ...p, phone: validatePhone(phone) }))}
                        aria-invalid={Boolean(firmErrors.phone)}
                        className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.phone)} text-foreground text-sm p-2.5 rounded-xl outline-none font-mono focus:ring-1 focus:ring-primary`}
                      />
                      <FieldError message={firmErrors.phone} />
                    </div>
                    <div>
                      <StateSelect
                        value={stateCode}
                        onChange={(code) => {
                          setStateCode(code);
                          setFirmErrors((p) => ({ ...p, stateCode: validateStateCode(code), gstin: validateGSTIN(gstin, { stateCode: code }) }));
                        }}
                        label="State / Union Territory"
                        placeholder="Search state by name or code (e.g. 09 / Uttar Pradesh)"
                      />
                      <FieldError message={firmErrors.stateCode} />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Company Website</label>
                      <input
                        type="text"
                        maxLength={FORM_MAX_LENGTHS.website}
                        value={website}
                        onChange={(e) => {
                          setWebsite(e.target.value);
                          if (firmErrors.website) setFirmErrors((p) => ({ ...p, website: validateWebsiteUrl(e.target.value) }));
                        }}
                        onBlur={() => setFirmErrors((p) => ({ ...p, website: validateWebsiteUrl(website) }))}
                        aria-invalid={Boolean(firmErrors.website)}
                        placeholder="e.g. https://www.yourcompany.com"
                        className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.website)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                      />
                      <FieldError message={firmErrors.website} />
                    </div>
                    <div className="sm:col-span-2">
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Full Billing Address</label>
                      <textarea
                        rows={2}
                        value={address}
                        onChange={(e) => setAddress(e.target.value)}
                        className="w-full bg-muted/30 border border-input text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary"
                      />
                    </div>
                  </div>

                  {/* Signatory & Proprietor Details */}
                  <div className="pt-4 border-t border-border/40 space-y-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">
                          Authorized Signatory & Proprietor Details
                        </h3>
                        <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-500/10 text-amber-500 border border-amber-500/20">
                          REQUIRED FOR INVOICING
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-0.5">
                        Statutory seller information printed on invoice signature blocks and communication headers (GST Rule 46).
                      </p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-semibold text-foreground mb-1">
                          Proprietor / Signatory Name <span className="text-rose-500">*</span>
                        </label>
                        <input
                          type="text"
                          placeholder="e.g. Rajesh Sharma"
                          value={proprietorName}
                          onChange={(e) => setProprietorName(e.target.value)}
                          className="w-full bg-muted/30 border border-input text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary"
                        />
                        <p className="text-[11px] text-muted-foreground mt-1">
                          Printed on invoice bottom right under &quot;Authorised Signatory&quot;.
                        </p>
                      </div>

                      <div>
                        <label className="block text-xs font-semibold text-foreground mb-1">
                          Proprietor / Contact Phone <span className="text-rose-500">*</span>
                        </label>
                        <input
                          type="tel"
                          inputMode="tel"
                          maxLength={FORM_MAX_LENGTHS.phone}
                          placeholder="e.g. +91 98765 43210"
                          value={proprietorPhone}
                          onChange={(e) => {
                            const v = sanitizePhoneInput(e.target.value);
                            setProprietorPhone(v);
                            if (firmErrors.proprietorPhone) setFirmErrors((p) => ({ ...p, proprietorPhone: validatePhone(v) }));
                          }}
                          onBlur={() => setFirmErrors((p) => ({ ...p, proprietorPhone: validatePhone(proprietorPhone) }))}
                          aria-invalid={Boolean(firmErrors.proprietorPhone)}
                          className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.proprietorPhone)} text-foreground text-sm p-2.5 rounded-xl outline-none font-mono focus:ring-1 focus:ring-primary`}
                        />
                        <p className="text-[11px] text-muted-foreground mt-1">
                          Seller contact number displayed on invoice header.
                        </p>
                        <FieldError message={firmErrors.proprietorPhone} />
                      </div>
                    </div>
                  </div>

                  {/* Banking Details */}
                  <div className="pt-4 border-t border-border/40 space-y-3">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                      <div>
                        <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider flex items-center gap-1.5">
                          <Landmark className="w-3.5 h-3.5 text-blue-500" />
                          <span>Bank Account & Settlement Details (Printed on Invoices)</span>
                        </h3>
                        <p className="text-[11px] text-muted-foreground mt-0.5">
                          Saving these bank details automatically creates & syncs your <strong>Bank Account Ledger</strong> for statement reconciliation and dynamic invoice QR codes.
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {((company as any)?.linked_bank_ledger_name || (company as any)?.bank_account_number) && (
                          <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 shrink-0 flex items-center gap-1">
                            <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                            <span>Auto-Linked to Ledger</span>
                          </span>
                        )}
                        <Link
                          href="/banking"
                          className="text-[11px] font-semibold text-blue-400 hover:text-blue-300 flex items-center gap-1 shrink-0 hover:underline"
                        >
                          <span>Reconciliation</span>
                          <ArrowRight className="w-3 h-3" />
                        </Link>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3">
                      <div>
                        <label className="block text-xs text-muted-foreground mb-1">Bank Name</label>
                        <input
                          type="text"
                          value={bankName}
                          onChange={(e) => setBankName(e.target.value)}
                          placeholder="e.g. HDFC Bank"
                          className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                        />
                      </div>
                      <div>
                        <label className="block text-xs text-muted-foreground mb-1">Account Number</label>
                        <input
                          type="text"
                          inputMode="numeric"
                          maxLength={FORM_MAX_LENGTHS.bankAccount}
                          value={bankAccountNumber}
                          onChange={(e) => {
                            const v = sanitizeDigitsInput(e.target.value, FORM_MAX_LENGTHS.bankAccount);
                            setBankAccountNumber(v);
                            if (firmErrors.bankAccountNumber) setFirmErrors((p) => ({ ...p, bankAccountNumber: validateBankAccountNumber(v) }));
                          }}
                          onBlur={() => setFirmErrors((p) => ({ ...p, bankAccountNumber: validateBankAccountNumber(bankAccountNumber) }))}
                          aria-invalid={Boolean(firmErrors.bankAccountNumber)}
                          className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.bankAccountNumber)} text-foreground text-xs p-2.5 rounded-xl outline-none font-mono`}
                        />
                        <FieldError message={firmErrors.bankAccountNumber} />
                      </div>
                      <div>
                        <label className="block text-xs text-muted-foreground mb-1">IFSC Code</label>
                        <input
                          type="text"
                          maxLength={FORM_MAX_LENGTHS.ifsc}
                          value={bankIfsc}
                          onChange={(e) => {
                            const v = sanitizeIfscInput(e.target.value);
                            setBankIfsc(v);
                            if (firmErrors.bankIfsc) setFirmErrors((p) => ({ ...p, bankIfsc: validateIFSC(v) }));
                          }}
                          onBlur={() => setFirmErrors((p) => ({ ...p, bankIfsc: validateIFSC(bankIfsc) }))}
                          aria-invalid={Boolean(firmErrors.bankIfsc)}
                          className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.bankIfsc)} text-foreground text-xs p-2.5 rounded-xl outline-none uppercase font-mono`}
                        />
                        <FieldError message={firmErrors.bankIfsc} />
                      </div>
                      <div>
                        <label className="block text-xs text-muted-foreground mb-1">Branch Name</label>
                        <input
                          type="text"
                          value={bankBranch}
                          onChange={(e) => setBankBranch(e.target.value)}
                          className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="block text-xs text-muted-foreground mb-1">UPI ID / VPA (For Dynamic QR Code)</label>
                        <input
                          type="text"
                          maxLength={FORM_MAX_LENGTHS.upiId}
                          value={upiId}
                          onChange={(e) => {
                            setUpiId(e.target.value);
                            if (firmErrors.upiId) setFirmErrors((p) => ({ ...p, upiId: validateUPI(e.target.value) }));
                          }}
                          onBlur={() => setFirmErrors((p) => ({ ...p, upiId: validateUPI(upiId) }))}
                          aria-invalid={Boolean(firmErrors.upiId)}
                          placeholder="e.g. business@okhdfcbank"
                          className={`w-full bg-muted/30 border ${getFieldBorderClass(firmErrors.upiId)} text-foreground text-xs p-2.5 rounded-xl outline-none font-mono`}
                        />
                        <FieldError message={firmErrors.upiId} />
                      </div>
                    </div>
                  </div>

                  <div className="flex justify-end pt-2">
                    <button
                      onClick={saveCompanySettings}
                      disabled={saving || isReadOnly}
                      className="px-5 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold shadow-sm transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50"
                    >
                      <Save className={`w-3.5 h-3.5 ${saving ? 'animate-spin' : ''}`} />
                      <span>{saving ? 'Saving...' : 'Save Firm Details'}</span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* TAB 4: BRANDING & DOCUMENT DESIGN (COMPANY SETTINGS) */}
            {activeTab === 'branding' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-6">
                  <div className="flex items-center gap-3 border-b border-border/40 pb-4">
                    <div className="p-2.5 rounded-xl bg-purple-500/10 text-purple-500">
                      <Palette className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-foreground">Document Branding & Invoicing Design</h2>
                      <p className="text-xs text-muted-foreground">Configure company logo, authorized signatures, stamp, color theme, and proforma preview</p>
                    </div>
                  </div>

                  {/* Logo, Signature & Stamp Upload Row */}
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    {/* Brand Logo */}
                    <div className="p-4 rounded-xl border border-border/50 bg-muted/20 space-y-3">
                      <div className="text-xs font-bold text-foreground flex items-center gap-2">
                        <ImageIcon className="w-4 h-4 text-primary" />
                        <span>Company Logo</span>
                      </div>
                      <div className="flex items-center justify-center h-28 border border-dashed border-border/60 rounded-xl overflow-hidden bg-card">
                        {logoPreview ? (
                          <img src={logoPreview} alt="Logo" className="max-h-full max-w-full object-contain p-2" />
                        ) : (
                          <span className="text-xs text-muted-foreground">No logo uploaded</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="flex-1 py-1.5 px-3 bg-muted hover:bg-muted/80 text-foreground text-xs font-semibold rounded-lg text-center cursor-pointer transition-colors">
                          <span>{logoPreview ? 'Change' : 'Upload'}</span>
                          <input type="file" accept="image/*" onChange={handleLogoChange} className="hidden" />
                        </label>
                        {logoPreview && (
                          <button
                            type="button"
                            onClick={() => { setLogo(null); setLogoPreview(null); }}
                            className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg cursor-pointer"
                            title="Remove logo"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Digital Signature */}
                    <div className="p-4 rounded-xl border border-border/50 bg-muted/20 space-y-3">
                      <div className="text-xs font-bold text-foreground flex items-center gap-2">
                        <Sparkles className="w-4 h-4 text-amber-500" />
                        <span>Proprietor Signature</span>
                      </div>
                      <div className="flex items-center justify-center h-28 border border-dashed border-border/60 rounded-xl overflow-hidden bg-card">
                        {signaturePreview ? (
                          <img src={signaturePreview} alt="Signature" className="max-h-full max-w-full object-contain p-2" />
                        ) : (
                          <span className="text-xs text-muted-foreground">No signature uploaded</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="flex-1 py-1.5 px-3 bg-muted hover:bg-muted/80 text-foreground text-xs font-semibold rounded-lg text-center cursor-pointer transition-colors">
                          <span>{signaturePreview ? 'Change' : 'Upload'}</span>
                          <input type="file" accept="image/*" onChange={handleSignatureChange} className="hidden" />
                        </label>
                        {signaturePreview && (
                          <button
                            type="button"
                            onClick={() => { setSignature(null); setSignaturePreview(null); }}
                            className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg cursor-pointer"
                            title="Remove signature"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Official Stamp */}
                    <div className="p-4 rounded-xl border border-border/50 bg-muted/20 space-y-3">
                      <div className="text-xs font-bold text-foreground flex items-center gap-2">
                        <Stamp className="w-4 h-4 text-blue-500" />
                        <span>Official Seal / Stamp</span>
                      </div>
                      <div className="flex items-center justify-center h-28 border border-dashed border-border/60 rounded-xl overflow-hidden bg-card">
                        {stampPreview ? (
                          <img src={stampPreview} alt="Stamp" className="max-h-full max-w-full object-contain p-2" />
                        ) : (
                          <span className="text-xs text-muted-foreground">No stamp uploaded</span>
                        )}
                      </div>
                      <div className="flex items-center gap-2">
                        <label className="flex-1 py-1.5 px-3 bg-muted hover:bg-muted/80 text-foreground text-xs font-semibold rounded-lg text-center cursor-pointer transition-colors">
                          <span>{stampPreview ? 'Change' : 'Upload'}</span>
                          <input type="file" accept="image/*" onChange={handleStampChange} className="hidden" />
                        </label>
                        {stampPreview && (
                          <button
                            type="button"
                            onClick={() => { setStamp(null); setStampPreview(null); }}
                            className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg cursor-pointer"
                            title="Remove stamp"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Theme Accent Color & Sizing Controls */}
                  <div className="pt-4 border-t border-border/40 grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Document Accent Color</label>
                      <div className="flex items-center gap-2">
                        <input
                          type="color"
                          value={accentColor}
                          onChange={(e) => setAccentColor(e.target.value)}
                          className="w-10 h-10 rounded-xl cursor-pointer bg-transparent border border-border/60 p-0.5"
                        />
                        <input
                          type="text"
                          value={accentColor}
                          onChange={(e) => setAccentColor(e.target.value)}
                          className="flex-1 bg-muted/30 border border-input text-foreground text-xs p-2 rounded-xl font-mono uppercase"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Logo Placement</label>
                      <select
                        value={logoPosition}
                        onChange={(e: any) => setLogoPosition(e.target.value)}
                        className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                      >
                        <option value="left">Left Aligned</option>
                        <option value="center">Centered Header</option>
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Logo Print Height ({logoHeight}px)</label>
                      <input
                        type="range"
                        min="30"
                        max="90"
                        value={logoHeight}
                        onChange={(e) => setLogoHeight(Number(e.target.value))}
                        className="w-full mt-2 accent-primary cursor-pointer"
                      />
                    </div>
                  </div>

                  {/* Document Visibility Checkboxes */}
                  <div className="pt-4 border-t border-border/40 space-y-3">
                    <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Document Visibility Controls</h3>
                    <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3 text-xs">
                      {[
                        { label: 'Show Brand Logo', val: showLogo, set: setShowLogo },
                        { label: 'Product Brand Name', val: showBrand, set: setShowBrand },
                        { label: 'Item Descriptions', val: showItemDescription, set: setShowItemDescription },
                        { label: 'Watermark Background', val: watermarkEnabled, set: setWatermarkEnabled },
                        { label: 'Bank Settlement Box', val: showBankDetails, set: setShowBankDetails },
                        { label: 'UPI Payment QR', val: showUpiQr, set: setShowUpiQr },
                        { label: 'Terms & Conditions', val: showTerms, set: setShowTerms },
                        { label: 'Amount in Words', val: showAmountInWords, set: setShowAmountInWords },
                        { label: 'HSN Tax Summary Table', val: showHsnSummary, set: setShowHsnSummary },
                        { label: 'Promotional Footer', val: showPromoFooter, set: setShowPromoFooter },
                      ].map((item, idx) => (
                        <label key={idx} className="flex items-center gap-2 p-2 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                          <input
                            type="checkbox"
                            checked={item.val}
                            onChange={(e) => item.set(e.target.checked)}
                            className="rounded text-primary focus:ring-primary w-4 h-4"
                          />
                          <span className="font-medium text-foreground">{item.label}</span>
                        </label>
                      ))}
                    </div>
                  </div>

                  {/* Default Document Layout, Header & QR Preferences */}
                  <div className="pt-4 border-t border-border/40 space-y-4">
                    <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Default Layout, Header & QR Controls</h3>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                      {/* Firm Name Header Size */}
                      <div className="space-y-1.5 p-3 rounded-xl bg-muted/20 border border-border/40">
                        <label className="block text-xs font-semibold text-foreground">Firm Legal Header Size</label>
                        <p className="text-[11px] text-muted-foreground mb-2">Size of company legal name on printed and downloaded A4 bills</p>
                        <div className="grid grid-cols-3 gap-1 p-1 bg-muted/40 rounded-lg border border-border/40 text-xs font-semibold">
                          {(['COMPACT', 'DEFAULT', 'XL'] as const).map((sz) => (
                            <button
                              key={sz}
                              type="button"
                              onClick={() => setFirmHeaderSize(sz)}
                              className={`py-1 rounded-md transition-all text-center cursor-pointer ${
                                firmHeaderSize === sz ? 'bg-primary text-primary-foreground shadow-xs font-bold' : 'text-muted-foreground hover:text-foreground'
                              }`}
                            >
                              {sz === 'COMPACT' ? 'Compact' : sz === 'DEFAULT' ? 'Large' : 'XL Banner'}
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* Default Item Sort Order */}
                      <div className="space-y-1.5 p-3 rounded-xl bg-muted/20 border border-border/40">
                        <label className="block text-xs font-semibold text-foreground">Default Item Sort Order</label>
                        <p className="text-[11px] text-muted-foreground mb-2">Sorting order of goods on PDF downloads and share links</p>
                        <div className="grid grid-cols-3 gap-1 p-1 bg-muted/40 rounded-lg border border-border/40 text-xs font-semibold">
                          {(['ORIGINAL', 'ASC', 'DESC'] as const).map((ord) => (
                            <button
                              key={ord}
                              type="button"
                              onClick={() => setItemSortOrder(ord)}
                              className={`py-1 rounded-md transition-all text-center cursor-pointer ${
                                itemSortOrder === ord ? 'bg-primary text-primary-foreground shadow-xs font-bold' : 'text-muted-foreground hover:text-foreground'
                              }`}
                            >
                              {ord === 'ORIGINAL' ? 'Original' : ord === 'ASC' ? 'A → Z' : 'Z → A'}
                            </button>
                          ))}
                        </div>
                      </div>

                      {/* Default Document QR Code */}
                      <div className="space-y-1.5 p-3 rounded-xl bg-muted/20 border border-border/40">
                        <label className="block text-xs font-semibold text-foreground">Default Document QR Code</label>
                        <p className="text-[11px] text-muted-foreground mb-2">QR rendered on bills for 1-click customer interaction</p>
                        <div className="grid grid-cols-2 gap-1 p-1 bg-muted/40 rounded-lg border border-border/40 text-xs font-semibold">
                          {(['SMART', 'UPI'] as const).map((qMode) => (
                            <button
                              key={qMode}
                              type="button"
                              onClick={() => setDefaultQrMode(qMode)}
                              className={`py-1 rounded-md transition-all text-center cursor-pointer ${
                                defaultQrMode === qMode ? 'bg-primary text-primary-foreground shadow-xs font-bold' : 'text-muted-foreground hover:text-foreground'
                              }`}
                            >
                              {qMode === 'SMART' ? 'Smart Link QR' : 'UPI Payment QR'}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Terms & Notes Textareas */}
                  <div className="pt-4 border-t border-border/40 grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Default Terms & Conditions</label>
                      <textarea
                        rows={3}
                        value={defaultTermsConditions}
                        onChange={(e) => setDefaultTermsConditions(e.target.value)}
                        className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Default Document Notes</label>
                      <textarea
                        rows={3}
                        value={defaultNotes}
                        onChange={(e) => setDefaultNotes(e.target.value)}
                        className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                      />
                    </div>
                  </div>

                  {/* Promo Footer Fields (if enabled) */}
                  {showPromoFooter && (
                    <div className="pt-4 border-t border-border/40 space-y-3">
                      <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Promotional Footer Banner Details</h3>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                        <input
                          type="text"
                          placeholder="Promo Tagline (e.g. Leading Belting Specialists)"
                          value={promoTagline}
                          onChange={(e) => setPromoTagline(e.target.value)}
                          className="bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                        />
                        <input
                          type="text"
                          placeholder="Website or Catalog Link"
                          value={promoWebsite}
                          onChange={(e) => setPromoWebsite(e.target.value)}
                          className="bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                        />
                        <input
                          type="text"
                          placeholder="Support Phone / WhatsApp"
                          value={promoSupportPhone}
                          onChange={(e) => setPromoSupportPhone(e.target.value)}
                          className="bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                        />
                      </div>
                    </div>
                  )}

                  {/* Interactive Proforma Document Live Preview */}
                  <div className="pt-6 border-t border-border/40 space-y-3">
                    <div className="flex items-center justify-between">
                      <div>
                        <h3 className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Live Document Preview</h3>
                        <p className="text-[11px] text-muted-foreground">Interactive preview of official proforma invoice rendered with your active branding settings.</p>
                      </div>
                      <div className="flex items-center gap-1.5 bg-muted/40 p-1 rounded-xl border border-border/40">
                        <button
                          type="button"
                          onClick={() => setPreviewDevice('desktop')}
                          className={`p-1.5 rounded-lg text-xs flex items-center gap-1 cursor-pointer ${
                            previewDevice === 'desktop' ? 'bg-card text-foreground font-bold shadow-2xs' : 'text-muted-foreground'
                          }`}
                        >
                          <Monitor className="w-3.5 h-3.5" />
                          <span>Desktop</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => setPreviewDevice('mobile')}
                          className={`p-1.5 rounded-lg text-xs flex items-center gap-1 cursor-pointer ${
                            previewDevice === 'mobile' ? 'bg-card text-foreground font-bold shadow-2xs' : 'text-muted-foreground'
                          }`}
                        >
                          <Smartphone className="w-3.5 h-3.5" />
                          <span>Mobile</span>
                        </button>
                      </div>
                    </div>

                    <div className="border border-border/60 rounded-2xl p-4 bg-muted/10 overflow-x-auto flex justify-center">
                      <div className={previewDevice === 'mobile' ? 'w-[380px]' : 'w-full max-w-[850px]'}>
                        <ProformaDocumentSheet
                          doc={sampleDoc as any}
                          company={{
                            ...company,
                            name,
                            gstin,
                            email,
                            phone,
                            address,
                            state_code: stateCode,
                            proprietor_name: proprietorName,
                            proprietor_phone: proprietorPhone,
                            bank_name: bankName,
                            bank_account_number: bankAccountNumber,
                            bank_ifsc: bankIfsc,
                            bank_branch: bankBranch,
                            upi_id: upiId,
                            logo_data: logoPreview,
                            signature_data: signaturePreview,
                            stamp_data: stampPreview,
                            settings: {
                              document_branding: {
                                accent_color: accentColor,
                                logo_position: logoPosition,
                                logo_height: logoHeight,
                                show_logo: showLogo,
                                show_brand: showBrand,
                                show_item_description: showItemDescription,
                                firm_header_size: firmHeaderSize,
                                item_sort_order: itemSortOrder,
                                default_qr_mode: defaultQrMode,
                                watermark_enabled: watermarkEnabled,
                                show_bank_details: showBankDetails,
                                show_upi_qr: showUpiQr,
                                show_terms: showTerms,
                                show_amount_in_words: showAmountInWords,
                                show_hsn_summary: showHsnSummary,
                                default_terms_conditions: defaultTermsConditions,
                                default_notes: defaultNotes,
                                show_promo_footer: showPromoFooter,
                                promo_tagline: promoTagline,
                                promo_website: promoWebsite,
                                promo_support_phone: promoSupportPhone,
                              }
                            }
                          }}
                        />
                      </div>
                    </div>
                  </div>

                  <div className="flex justify-end pt-2">
                    <button
                      onClick={saveCompanySettings}
                      disabled={saving || isReadOnly}
                      className="px-5 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold shadow-sm transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50"
                    >
                      <Save className={`w-3.5 h-3.5 ${saving ? 'animate-spin' : ''}`} />
                      <span>{saving ? 'Saving...' : 'Save Branding'}</span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* TAB 5: INVOICING & INVENTORY CONTROLS (COMPANY SETTINGS) */}
            {activeTab === 'invoicing-inventory' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-6">
                  <div className="flex items-center gap-3 border-b border-border/40 pb-4">
                    <div className="p-2.5 rounded-xl bg-emerald-500/10 text-emerald-500">
                      <Sliders className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-foreground">Invoicing & Inventory Controls</h2>
                      <p className="text-xs text-muted-foreground">Invoice sequence prefixes, numbering methods, stock safety limits, and item master complexity</p>
                    </div>
                  </div>

                  {/* Invoicing Controls */}
                  <div className="space-y-4">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">Sales Invoice Prefix</label>
                        <input
                          type="text"
                          value={salesInvoicePrefix}
                          onChange={(e) => setSalesInvoicePrefix(e.target.value)}
                          placeholder="e.g. INV/26-27/ or MAP/"
                          className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl font-mono"
                        />
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-muted-foreground mb-1">Purchase Invoice Prefix</label>
                        <input
                          type="text"
                          value={purchaseInvoicePrefix}
                          onChange={(e) => setPurchaseInvoicePrefix(e.target.value)}
                          placeholder="e.g. BILL/ or PUR/"
                          className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl font-mono"
                        />
                      </div>
                    </div>

                    {/* Multi-Counter POS Billing Series (GST Rule 46b) */}
                    <div className="p-4 rounded-xl bg-blue-50/60 dark:bg-blue-950/25 border border-blue-200/70 dark:border-blue-900/40 space-y-3">
                      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                        <div>
                          <div className="text-xs font-bold text-foreground flex items-center gap-1.5">
                            <span className="w-2 h-2 rounded-full bg-blue-500 animate-pulse" />
                            Multi-Counter POS Billing Series (GST Rule 46b)
                          </div>
                          <p className="text-[11px] text-muted-foreground mt-0.5">
                            Assign a unique Counter / Terminal ID to this device to prevent invoice number clashes when multiple billing counters operate offline simultaneously.
                          </p>
                        </div>
                        {deviceCounterCode && (
                          <span className="self-start sm:self-auto inline-flex items-center px-2 py-0.5 rounded text-[11px] font-mono font-bold bg-blue-100 text-blue-800 dark:bg-blue-900/60 dark:text-blue-200 border border-blue-300 dark:border-blue-700">
                            Counter: {deviceCounterCode}
                          </span>
                        )}
                      </div>

                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
                        <div>
                          <label className="block text-[11px] font-semibold text-muted-foreground mb-1">
                            This Device Counter Code
                          </label>
                          <input
                            type="text"
                            value={deviceCounterCode}
                            onChange={(e) => setDeviceCounterCodeState(e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, ''))}
                            placeholder="e.g. A, B, C1, MOB1"
                            maxLength={6}
                            className="w-full bg-background border border-input text-foreground text-xs p-2 rounded-lg font-mono uppercase tracking-wider font-semibold"
                          />
                        </div>

                        <div className="sm:col-span-2">
                          <label className="block text-[11px] font-semibold text-muted-foreground mb-1">
                            Quick Select Preset Counter
                          </label>
                          <div className="flex flex-wrap gap-1.5">
                            {[
                              { label: 'Single Counter (Default)', val: '' },
                              { label: 'Counter A', val: 'A' },
                              { label: 'Counter B', val: 'B' },
                              { label: 'Counter C', val: 'C' },
                              { label: 'Mobile 1', val: 'MOB1' },
                            ].map((preset) => (
                              <button
                                key={preset.val}
                                type="button"
                                onClick={() => setDeviceCounterCodeState(preset.val)}
                                className={`text-[11px] px-2.5 py-1 rounded-md border font-medium transition-colors ${
                                  deviceCounterCode === preset.val
                                    ? 'bg-blue-600 text-white border-blue-600 shadow-sm'
                                    : 'bg-background hover:bg-muted text-muted-foreground border-border'
                                }`}
                              >
                                {preset.label}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>

                      <div className="pt-2 border-t border-blue-200/50 dark:border-blue-900/40 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                        <span className="text-muted-foreground">
                          Sample Continuous Series on this Device:
                        </span>
                        <span className="font-mono font-bold text-blue-700 dark:text-blue-300 bg-white/80 dark:bg-black/40 px-2 py-0.5 rounded border border-blue-200 dark:border-blue-800">
                          {deviceCounterCode
                            ? `${salesInvoicePrefix ? salesInvoicePrefix.replace(/\/+$/, '') : 'INV'}/26-27/${deviceCounterCode}-0145`
                            : `${salesInvoicePrefix ? salesInvoicePrefix.replace(/\/+$/, '') : 'INV'}/26-27/0145`}
                        </span>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={allowNegativeStock}
                          onChange={(e) => setAllowNegativeStock(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground">Allow Negative Stock</div>
                          <div className="text-[11px] text-muted-foreground">Permit recording sales invoices even when recorded warehouse stock is zero</div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={enableManualInvoice}
                          onChange={(e) => setEnableManualInvoice(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground">Manual Invoice Numbering</div>
                          <div className="text-[11px] text-muted-foreground">Allow users to enter custom voucher numbers instead of automated sequence</div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={enableLedgerMapping}
                          onChange={(e) => setEnableLedgerMapping(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground">Enable Ledger Mapping</div>
                          <div className="text-[11px] text-muted-foreground">Advanced accounts mapping for automated sales & purchase ledger routing</div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={enableAdvancedItemCreation}
                          onChange={(e) => setEnableAdvancedItemCreation(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground">Advanced Item Options</div>
                          <div className="text-[11px] text-muted-foreground">Enable custom product attributes, batch tracking, and multi-warehouse selection</div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={showBrand}
                          onChange={(e) => setShowBrand(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground flex items-center gap-1.5">
                            <span>Show Product Brand on Invoices</span>
                            <span className="text-[9px] px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-500 font-bold border border-blue-500/20">Brand ON/OFF</span>
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            Print manufacturer brand names (e.g. FENNER, PIX, GATES) below item lines on sales bills and PDFs.
                          </div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={showItemDescription}
                          onChange={(e) => setShowItemDescription(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground flex items-center gap-1.5">
                            <span>Show Item Description on Invoices</span>
                            <span className="text-[9px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-600 font-bold border border-emerald-500/20">Print PDF</span>
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            Print item category specifications and descriptions below product names on invoices. Keep off for compact 1-line billing.
                          </div>
                        </div>
                      </label>

                      <label className="flex items-start gap-3 p-3 rounded-xl bg-muted/20 border border-border/40 cursor-pointer hover:bg-muted/40">
                        <input
                          type="checkbox"
                          checked={enableBarcodeScanning}
                          onChange={(e) => setEnableBarcodeScanning(e.target.checked)}
                          className="mt-0.5 rounded text-primary focus:ring-primary w-4 h-4"
                        />
                        <div>
                          <div className="font-semibold text-xs text-foreground flex items-center gap-1.5">
                            <span>Enable Barcode & Serial Scanning</span>
                            <span className="text-[9px] px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-500 font-bold border border-blue-500/20">F11 / POS</span>
                          </div>
                          <div className="text-[11px] text-muted-foreground">
                            Enables USB barcode scanner listener, camera scanning, duplicate item auto-increment, and IMEI / Serial recording. Keep OFF for standard clean invoicing.
                          </div>
                        </div>
                      </label>
                    </div>

                    <div className="pt-2">
                      <label className="block text-xs font-semibold text-muted-foreground mb-1">Inventory Master Complexity Level ({complexityLevel})</label>
                      <input
                        type="range"
                        min="1"
                        max="3"
                        value={complexityLevel}
                        onChange={(e) => setComplexityLevel(Number(e.target.value))}
                        className="w-full max-w-xs accent-primary cursor-pointer"
                      />
                      <div className="text-[11px] text-muted-foreground mt-1">Level 1: Simple SKU & Pricing • Level 2: Multi-Category & HSN • Level 3: Full Multi-Unit & Batch</div>
                    </div>
                  </div>

                  <div className="flex justify-end pt-2">
                    <button
                      onClick={saveCompanySettings}
                      disabled={saving || isReadOnly}
                      className="px-5 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold shadow-sm transition-all flex items-center gap-2 cursor-pointer disabled:opacity-50"
                    >
                      <Save className={`w-3.5 h-3.5 ${saving ? 'animate-spin' : ''}`} />
                      <span>{saving ? 'Saving...' : 'Save Invoicing Controls'}</span>
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* TAB: GST REGISTRATIONS (MULTI-GSTIN) */}
            {activeTab === 'gst-registrations' && currentCompany && (
              <GSTRegistrationsView companyId={currentCompany.id} companyName={currentCompany.name} />
            )}

            {/* TAB 6: GOVERNMENT GST PORTAL INTEGRATION (COMPANY SETTINGS) */}
            {activeTab === 'gst-portal' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-6">
                  {/* Header */}
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-border/40 gap-3">
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                        <Globe className="w-5 h-5" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2">
                          <h2 className="text-base font-bold text-foreground">Government GST Portal</h2>
                          {portalConnected ? (
                            <span className="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                              <CheckCircle2 className="w-3 h-3" />
                              <span>Connected</span>
                            </span>
                          ) : (
                            <span className="px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-muted text-muted-foreground border border-border/40">
                              Not Connected
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          Connect your GST Portal account securely to access supported GST services directly through SriLekh.
                        </p>
                      </div>
                    </div>
                  </div>

                  {/* Connected State */}
                  {portalConnected ? (
                    <div className="space-y-5">
                      <div className="p-5 rounded-2xl bg-emerald-500/5 border border-emerald-500/20 space-y-4">
                        <div className="flex items-center gap-2.5 text-emerald-700 dark:text-emerald-300">
                          <CheckCircle2 className="w-5 h-5 shrink-0" />
                          <div>
                            <h3 className="text-sm font-bold">GST Portal Connected</h3>
                            <p className="text-xs opacity-90">Your GST Portal account is connected successfully.</p>
                          </div>
                        </div>

                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2 border-t border-emerald-500/15">
                          <div>
                            <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">Registered Entity</span>
                            <div className="text-sm font-bold text-foreground mt-0.5">{currentCompany.name}</div>
                          </div>
                          <div>
                            <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">GSTIN</span>
                            <div className="text-xs font-mono font-bold text-emerald-700 dark:text-emerald-300 mt-0.5">
                              {gstin || currentCompany.gstin || 'Not configured'}
                            </div>
                          </div>
                          {portalExpiresAt && (
                            <div className="sm:col-span-2">
                              <span className="text-[11px] uppercase tracking-wider text-muted-foreground font-semibold">Session Status</span>
                              <div className="text-xs text-muted-foreground mt-0.5" suppressHydrationWarning>
                                Active session expires: {mounted ? formatIndianDateTime(portalExpiresAt, '') : ''}
                              </div>
                            </div>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-3 pt-3 border-t border-emerald-500/15">
                          <button
                            type="button"
                            onClick={handleDisconnectPortalSession}
                            disabled={portalLoading}
                            className="px-4 py-2 rounded-xl border border-rose-500/30 text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 text-xs font-semibold flex items-center gap-2 transition-all cursor-pointer disabled:opacity-50"
                          >
                            <LogOut className="w-3.5 h-3.5" />
                            <span>{portalLoading ? 'Disconnecting...' : 'Disconnect Account'}</span>
                          </button>
                          <button
                            type="button"
                            onClick={handleRefreshPortalSession}
                            disabled={portalLoading}
                            className="px-4 py-2 rounded-xl border border-border/50 text-foreground hover:bg-muted/40 text-xs font-medium flex items-center gap-2 transition-all cursor-pointer disabled:opacity-50"
                          >
                            <RefreshCw className={`w-3.5 h-3.5 ${portalLoading ? 'animate-spin' : ''}`} />
                            <span>{portalLoading ? 'Refreshing...' : 'Extend Session'}</span>
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              setPortalStep('idle');
                              setPortalConnected(false);
                            }}
                            className="px-4 py-2 rounded-xl border border-border/50 text-foreground hover:bg-muted/40 text-xs font-medium flex items-center gap-2 transition-all cursor-pointer"
                          >
                            <RefreshCw className="w-3.5 h-3.5" />
                            <span>Reconnect with New OTP</span>
                          </button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    /* Not Connected / OTP Verification State */
                    <div className="space-y-5">
                      {/* Step 1 Preflight: Check GSTIN Presence */}
                      {!(gstin || currentCompany.gstin) && (
                        <div className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/20 text-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3 animate-in fade-in duration-150">
                          <div className="flex items-center gap-2 text-amber-700 dark:text-amber-300">
                            <AlertTriangle className="w-4 h-4 shrink-0" />
                            <span>No GSTIN configured for this entity. A valid 15-character GSTIN is required to connect to the GST Portal.</span>
                          </div>
                          <button
                            type="button"
                            onClick={() => setActiveTab('firm-profile')}
                            className="px-3.5 py-1.5 bg-background border border-border/60 hover:bg-muted text-xs font-semibold rounded-lg shrink-0 cursor-pointer text-foreground"
                          >
                            Configure GSTIN in Firm Details
                          </button>
                        </div>
                      )}

                      {/* Step 3 & 5 Guided Onboarding Card: Always visible before connecting to guide the taxpayer */}
                      <div className={`p-5 rounded-2xl space-y-4 transition-all duration-200 ${
                        (portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING')
                          ? 'bg-amber-500/10 border border-amber-500/30'
                          : 'bg-muted/30 border border-border/50'
                      }`}>
                        <div className="flex items-start gap-3">
                          <div className={`p-2 rounded-xl shrink-0 ${
                            (portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING')
                              ? 'bg-amber-500/20 text-amber-600 dark:text-amber-400'
                              : 'bg-primary/10 text-primary'
                          }`}>
                            {(portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING') ? (
                              <ShieldAlert className="w-5 h-5" />
                            ) : (
                              <Globe className="w-5 h-5" />
                            )}
                          </div>
                          <div className="space-y-1">
                            <h3 className="text-sm font-bold text-foreground">
                              {(portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING')
                                ? 'Action Required on Government GST Portal'
                                : '1-Time Setup: Enable API Access on Government GST Portal'}
                            </h3>
                            <p className="text-xs text-muted-foreground leading-relaxed">
                              {(portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING')
                                ? (portalError || "GST API access is currently disabled for this GST registration. Please ensure 'Enable API Request' is set to 'Yes' in your GST Portal profile.")
                                : "Before connecting, please ensure API access is enabled in your official GST Common Portal profile (services.gst.gov.in):"}
                            </p>
                          </div>
                        </div>

                        <div className={`border rounded-xl p-4 space-y-2.5 text-xs text-foreground ${
                          (portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING')
                            ? 'bg-background/80 dark:bg-background/40 border-amber-500/20'
                            : 'bg-background/60 border-border/40'
                        }`}>
                          <div className="font-bold text-[11px] uppercase tracking-wider text-muted-foreground">Follow these 4 simple steps:</div>
                          <ol className="list-decimal list-inside space-y-2 text-muted-foreground font-normal">
                            <li><span className="text-foreground font-medium">Sign in to your GST Portal account</span> at <span className="font-mono text-foreground font-semibold">services.gst.gov.in</span></li>
                            <li>Go to <span className="text-foreground font-medium">My Profile</span> &gt; <span className="text-foreground font-medium">Manage API Access</span></li>
                            <li>
                              Set the master toggle <span className="text-foreground font-bold">&apos;Enable API Request&apos;</span> to <span className="text-foreground font-bold text-emerald-600 dark:text-emerald-400">Yes</span> and select duration <span className="text-foreground font-medium">30 days</span>
                              <div className="text-[11px] text-amber-700 dark:text-amber-400 font-medium mt-1 ml-4 bg-amber-500/10 dark:bg-amber-500/15 p-2 rounded-lg border border-amber-500/20">
                                ⚠️ <strong>Crucial:</strong> Even if Quicko / Sandbox is already in your Access History table, the master radio button <strong>&apos;Enable API Request&apos;</strong> at the top must be toggled to <strong>&apos;Yes&apos;</strong> and saved.
                              </div>
                            </li>
                            <li>If adding a new GSP, choose <span className="text-foreground font-bold text-primary">Quicko Infosoft Private Limited</span> (ASP: Sandbox Financial Technologies)</li>
                          </ol>
                        </div>

                        <div className="flex flex-wrap items-center gap-3 pt-1">
                          <a
                            href="https://services.gst.gov.in"
                            target="_blank"
                            rel="noopener noreferrer"
                            className="px-4 py-2.5 bg-amber-600 hover:bg-amber-700 text-white rounded-xl text-xs font-bold transition-all shadow-sm flex items-center gap-2 cursor-pointer"
                          >
                            <ExternalLink className="w-3.5 h-3.5" />
                            <span>Open Government GST Portal ↗</span>
                          </a>
                          {(portalErrorCode === 'API_ACCESS_DISABLED' || portalErrorCode === 'GSP_AUTH_MISSING') && (
                            <button
                              type="button"
                              onClick={handleRequestPortalOTP}
                              disabled={portalLoading}
                              className="px-4 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold transition-all disabled:opacity-50 flex items-center gap-2 cursor-pointer"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 ${portalLoading ? 'animate-spin' : ''}`} />
                              <span>{portalLoading ? 'Connecting...' : "I've enabled API access — Try Connecting Again"}</span>
                            </button>
                          )}
                        </div>
                      </div>

                      {portalStep === 'idle' ? (
                        <div className="p-5 rounded-2xl bg-muted/20 border border-border/40 space-y-4">
                          <div className="space-y-1">
                            <label className="text-xs font-bold text-foreground">GST Portal Username</label>
                            <p className="text-xs text-muted-foreground">
                              Enter your registered GST Portal login username. We will request a one-time OTP directly from the Government GST Portal to your registered mobile and email:
                            </p>
                          </div>

                          <div className="flex flex-col sm:flex-row items-center gap-3 max-w-xl">
                            <input
                              type="text"
                              value={portalUsername}
                              onChange={(e) => setPortalUsername(e.target.value)}
                              placeholder={gstin || currentCompany.gstin || "Enter GST Portal Username"}
                              className="flex-1 w-full bg-background border border-input text-foreground text-xs p-2.5 rounded-xl outline-none focus:ring-2 focus:ring-primary/20 font-mono"
                            />
                            <button
                              type="button"
                              onClick={handleRequestPortalOTP}
                              disabled={portalLoading || !(gstin || currentCompany.gstin)}
                              className="w-full sm:w-auto px-5 py-2.5 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold transition-all disabled:opacity-50 cursor-pointer flex items-center justify-center gap-2 shrink-0 shadow-sm"
                            >
                              <Key className={`w-3.5 h-3.5 ${portalLoading ? 'animate-spin' : ''}`} />
                              <span>{portalLoading ? 'Connecting...' : 'Request Portal OTP'}</span>
                            </button>
                          </div>

                          <div className="flex flex-col gap-1.5 text-[11px] text-muted-foreground pt-1">
                            <div>
                              <span className="font-semibold text-foreground">Note:</span> Enter the login username you use to sign in to <span className="font-mono text-foreground font-semibold">services.gst.gov.in</span>. If you haven&apos;t created a separate username, it may be your 15-character GSTIN.
                            </div>
                            <div className="flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400 font-medium">
                              <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                              <span>Secure &amp; Encrypted: SriLekh never asks for your GST Portal password. Direct connection uses official Government OTP verification.</span>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <div className="p-5 rounded-2xl bg-primary/5 border border-primary/20 space-y-4">
                          <div className="space-y-1">
                            <div className="flex items-center gap-2 text-foreground font-bold text-sm">
                              <ShieldCheck className="w-4 h-4 text-primary" />
                              <span>Verify your GST Portal account</span>
                            </div>
                            <p className="text-xs text-muted-foreground">
                              {portalSuccess || "We've requested an OTP for your registered GST Portal account. Enter the OTP to continue."}
                            </p>
                          </div>

                          <div className="flex flex-col sm:flex-row items-center gap-3 max-w-lg">
                            <input
                              type="text"
                              inputMode="numeric"
                              maxLength={6}
                              value={portalOtp}
                              onChange={(e) => setPortalOtp(e.target.value.replace(/\D/g, ''))}
                              placeholder="6-digit OTP"
                              className="w-full sm:w-44 bg-background border border-input text-foreground text-center font-mono tracking-widest text-base p-2.5 rounded-xl outline-none focus:ring-2 focus:ring-primary/20"
                            />
                            <button
                              type="button"
                              onClick={handleVerifyPortalOTP}
                              disabled={portalLoading || portalOtp.length < 4}
                              className="w-full sm:w-auto px-5 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-all disabled:opacity-50 cursor-pointer flex items-center justify-center gap-2 shadow-sm"
                            >
                              <ShieldCheck className={`w-3.5 h-3.5 ${portalLoading ? 'animate-spin' : ''}`} />
                              <span>{portalLoading ? 'Verifying...' : 'Verify and Connect'}</span>
                            </button>
                            <button
                              type="button"
                              onClick={handleRequestPortalOTP}
                              disabled={portalLoading || otpCooldown > 0}
                              className="w-full sm:w-auto px-3.5 py-2.5 text-xs font-semibold text-primary hover:underline disabled:text-muted-foreground disabled:no-underline cursor-pointer"
                            >
                              {otpCooldown > 0 ? `Resend OTP in ${otpCooldown}s` : 'Resend OTP'}
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setPortalStep('idle');
                                setPortalError(null);
                                setPortalErrorCode(null);
                              }}
                              className="w-full sm:w-auto px-3 py-2 text-xs text-muted-foreground hover:text-foreground cursor-pointer"
                            >
                              Cancel
                            </button>
                          </div>
                        </div>
                      )}

                      {/* Connection Error Message for non-API-access-disabled errors */}
                      {portalError && portalErrorCode !== 'API_ACCESS_DISABLED' && portalErrorCode !== 'GSP_AUTH_MISSING' && portalErrorCode !== 'GSTIN_MISSING' && (
                        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-600 dark:text-rose-400 text-xs flex items-center gap-2.5 animate-in fade-in duration-150">
                          <AlertTriangle className="w-4 h-4 shrink-0" />
                          <span>{portalError}</span>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* TAB 7: TEAM & ROLES (RBAC) (COMPANY SETTINGS) */}
            {activeTab === 'team' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-border/40 gap-3">
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 rounded-xl bg-blue-500/10 text-blue-500">
                        <Users className="w-5 h-5" />
                      </div>
                      <div>
                        <h2 className="text-base font-bold text-foreground">Team & Permissions (RBAC)</h2>
                        <p className="text-xs text-muted-foreground">Manage user roles, CA accountants, and employee access controls for this company</p>
                      </div>
                    </div>

                    {!isReadOnly && (
                      <button
                        onClick={() => setIsInviteModalOpen(true)}
                        className="px-3.5 py-2 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold transition-all shadow-sm flex items-center gap-1.5 cursor-pointer"
                      >
                        <UserPlus className="w-3.5 h-3.5" />
                        <span>Invite Member</span>
                      </button>
                    )}
                  </div>

                  {/* Members Table */}
                  <div className="border border-border/60 rounded-xl overflow-hidden">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-muted/40 border-b border-border/40 text-muted-foreground">
                        <tr>
                          <th className="p-3">User / Email</th>
                          <th className="p-3">Role</th>
                          <th className="p-3">Joined Date</th>
                          <th className="p-3 text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/30">
                        {loadingMembers ? (
                          <tr><td colSpan={4} className="p-4 text-center text-muted-foreground">Loading members...</td></tr>
                        ) : members.length === 0 ? (
                          <tr><td colSpan={4} className="p-4 text-center text-muted-foreground">No members found.</td></tr>
                        ) : (
                          members.map((m: any) => (
                            <tr key={m.id} className="hover:bg-muted/20">
                              <td className="p-3 font-semibold text-foreground">
                                <div>{m.user?.email || m.email}</div>
                                {m.user?.first_name && <div className="text-[11px] text-muted-foreground font-normal">{m.user.first_name} {m.user.last_name}</div>}
                              </td>
                              <td className="p-3">
                                <span className={`px-2 py-0.5 rounded-md font-mono text-[10px] font-bold border ${
                                  m.role === 'OWNER' ? 'bg-amber-500/10 text-amber-500 border-amber-500/20' :
                                  m.role === 'ADMIN' ? 'bg-purple-500/10 text-purple-500 border-purple-500/20' :
                                  m.role === 'CA' ? 'bg-blue-500/10 text-blue-500 border-blue-500/20' :
                                  'bg-muted text-muted-foreground border-border/40'
                                }`}>
                                  {m.role}
                                </span>
                              </td>
                              <td className="p-3 text-muted-foreground font-mono">
                                {m.created_at ? new Date(m.created_at).toLocaleDateString() : 'N/A'}
                              </td>
                              <td className="p-3 text-right space-x-2">
                                {m.role !== 'OWNER' && !isReadOnly && (
                                  <>
                                    <select
                                      value={m.role}
                                      onChange={(e) => handleUpdateRole(m.id, e.target.value)}
                                      className="bg-muted/40 border border-border/60 text-foreground text-[11px] p-1 rounded-lg outline-none cursor-pointer"
                                    >
                                      <option value="ADMIN">ADMIN</option>
                                      <option value="CA">CA</option>
                                      <option value="EMPLOYEE">EMPLOYEE</option>
                                      <option value="VIEWER">VIEWER</option>
                                    </select>
                                    <button
                                      onClick={() => handleRemoveMember(m.id, m.user?.email || m.email)}
                                      className="p-1 text-rose-500 hover:bg-rose-500/10 rounded-lg cursor-pointer"
                                      title="Remove member"
                                    >
                                      <Trash2 className="w-3.5 h-3.5" />
                                    </button>
                                  </>
                                )}
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}

            {/* TAB 8: FINANCIAL YEARS & PERIOD LOCKS (COMPANY SETTINGS) */}
            {activeTab === 'financial-years' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-3 border-b border-border/40 gap-3">
                    <div className="flex items-center gap-3">
                      <div className="p-2.5 rounded-xl bg-amber-500/10 text-amber-500">
                        <Calendar className="w-5 h-5" />
                      </div>
                      <div>
                        <h2 className="text-base font-bold text-foreground">Financial Year & Period Closing</h2>
                        <p className="text-xs text-muted-foreground">Manage fiscal periods, lock historical transactions, and close books</p>
                      </div>
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        onClick={() => setIsSplitModalOpen(true)}
                        className="px-3 py-1.5 border border-border/60 rounded-xl text-xs font-semibold hover:bg-muted cursor-pointer"
                      >
                        Split Company
                      </button>
                      <button
                        onClick={() => setIsClosingModalOpen(true)}
                        className="px-3.5 py-1.5 bg-amber-600 hover:bg-amber-700 text-white rounded-xl text-xs font-bold cursor-pointer shadow-xs"
                      >
                        Close Financial Year
                      </button>
                    </div>
                  </div>

                  <div className="border border-border/60 rounded-xl overflow-hidden">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-muted/40 border-b border-border/40 text-muted-foreground">
                        <tr>
                          <th className="p-3">FY Code</th>
                          <th className="p-3">Fiscal Range</th>
                          <th className="p-3">Status</th>
                          <th className="p-3 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/30">
                        {availableFYs.map((fy) => (
                          <tr key={fy.id} className="hover:bg-muted/20">
                            <td className="p-3 font-mono font-bold text-foreground">
                              {fy.code || fy.name}
                            </td>
                            <td className="p-3 text-muted-foreground font-mono">
                              {fy.start_date} → {fy.end_date}
                            </td>
                            <td className="p-3">
                              <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                fy.is_closed ? 'bg-amber-500/15 text-amber-500' : 'bg-emerald-500/15 text-emerald-500'
                              }`}>
                                {fy.is_closed ? 'Closed' : 'Active Open'}
                              </span>
                            </td>
                            <td className="p-3 text-right">
                              {activeFY?.id === fy.id ? (
                                <span className="text-primary font-bold text-[11px]">Currently Active</span>
                              ) : (
                                <button
                                  onClick={() => {
                                    setActiveFY(fy);
                                    toast.success(`Active FY changed to ${fy.code || fy.name}`);
                                  }}
                                  className="text-xs text-primary hover:underline font-semibold cursor-pointer"
                                >
                                  Make Active
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}

            {/* TAB 9: SYSTEM MAINTENANCE & BALANCING (COMPANY SETTINGS) */}
            {activeTab === 'maintenance' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-card border border-border/50 rounded-2xl p-6 shadow-2xs space-y-5">
                  <div className="flex items-center gap-3 border-b border-border/40 pb-4">
                    <div className="p-2.5 rounded-xl bg-cyan-500/10 text-cyan-500">
                      <Wrench className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-foreground">Diagnostics & Balancing Maintenance</h2>
                      <p className="text-xs text-muted-foreground">Recompute double-entry ledger balances and align GST tax heads</p>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div className="p-4 rounded-xl border border-border/50 bg-muted/20 space-y-3">
                      <div className="font-bold text-xs text-foreground flex items-center gap-2">
                        <RefreshCw className="w-4 h-4 text-primary" />
                        <span>Recompute Ledger Balances</span>
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        Re-aggregates all historical debit and credit journal entries to ensure 100% mathematical precision with zero balance drift.
                      </p>
                      <button
                        onClick={handleRebuildBalances}
                        disabled={rebuildingBalances}
                        className="px-4 py-2 bg-primary/10 hover:bg-primary/20 text-primary border border-primary/20 rounded-xl text-xs font-semibold transition-all cursor-pointer disabled:opacity-50 flex items-center gap-2"
                      >
                        <Database className={`w-3.5 h-3.5 ${rebuildingBalances ? 'animate-spin' : ''}`} />
                        <span>{rebuildingBalances ? 'Rebuilding Balances...' : 'Rebuild Balances'}</span>
                      </button>
                    </div>

                    <div className="p-4 rounded-xl border border-border/50 bg-muted/20 space-y-3">
                      <div className="font-bold text-xs text-foreground flex items-center gap-2">
                        <ShieldCheck className="w-4 h-4 text-emerald-500" />
                        <span>Sync Tax Ledgers</span>
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        Verifies Output & Input CGST, SGST, IGST account heads and aligns chart of accounts for GST compliance.
                      </p>
                      <button
                        onClick={handleSyncTaxLedgers}
                        disabled={syncingTax}
                        className="px-4 py-2 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-600 border border-emerald-500/20 rounded-xl text-xs font-semibold transition-all cursor-pointer disabled:opacity-50 flex items-center gap-2"
                      >
                        <RefreshCw className={`w-3.5 h-3.5 ${syncingTax ? 'animate-spin' : ''}`} />
                        <span>{syncingTax ? 'Aligning...' : 'Align Tax Ledgers'}</span>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* TAB: BILLING & SUBSCRIPTIONS */}
            {activeTab === 'billing' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <BillingSettingsView />
              </div>
            )}

            {/* TAB 10: DANGER ZONE (COMPANY SETTINGS) */}
            {activeTab === 'danger-zone' && currentCompany && (
              <div className="space-y-6 animate-in fade-in duration-200">
                <div className="bg-rose-500/5 border border-rose-500/20 rounded-2xl p-6 shadow-2xs space-y-5">
                  <div className="flex items-center gap-3 border-b border-rose-500/20 pb-4">
                    <div className="p-2.5 rounded-xl bg-rose-500/10 text-rose-500">
                      <AlertTriangle className="w-5 h-5" />
                    </div>
                    <div>
                      <h2 className="text-base font-bold text-rose-500">Danger Zone: {currentCompany.name}</h2>
                      <p className="text-xs text-muted-foreground">Irreversible actions that affect company data and accounting books</p>
                    </div>
                  </div>

                  <div className="p-4 rounded-xl bg-card border border-rose-500/20 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                    <div>
                      <div className="font-bold text-xs text-foreground">Archive or Delete Company</div>
                      <p className="text-[11px] text-muted-foreground mt-0.5">
                        Permanently delete this business entity, all vouchers, ledgers, and inventory. This action cannot be undone.
                      </p>
                    </div>
                    <button
                      onClick={() => setIsDeleteModalOpen(true)}
                      className="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-bold transition-all shadow-xs shrink-0 cursor-pointer"
                    >
                      Delete Company
                    </button>
                  </div>
                </div>
              </div>
            )}

          </div>

        </div>

      </div>

      {/* MODAL: ADD NEW COMPANY */}
      {isAddCompanyModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="bg-card border border-border rounded-2xl shadow-2xl w-full max-w-lg overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="flex items-center justify-between p-5 border-b border-border">
              <div className="flex items-center gap-2.5">
                <div className="p-2 rounded-xl bg-primary/10 text-primary">
                  <Building className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-base font-bold text-foreground">Register New Company</h3>
                  <p className="text-xs text-muted-foreground">Add a new business entity to your multi-company workspace</p>
                </div>
              </div>
              <button
                onClick={() => setIsAddCompanyModalOpen(false)}
                className="text-muted-foreground hover:text-foreground p-1 rounded-lg cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleCreateCompany} noValidate className="p-5 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-foreground mb-1">
                  Company / Firm Name <span className="text-rose-500">*</span>
                </label>
                <input
                  type="text"
                  required
                  maxLength={FORM_MAX_LENGTHS.name}
                  placeholder="e.g. Annapurna Rubber Products"
                  value={newCompName}
                  onChange={(e) => {
                    setNewCompName(e.target.value);
                    if (newCompErrors.name) setNewCompErrors((p) => ({ ...p, name: validateTextField(e.target.value, "Company / Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
                  }}
                  onBlur={() => setNewCompErrors((p) => ({ ...p, name: validateTextField(newCompName, "Company / Firm Name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }))}
                  aria-invalid={Boolean(newCompErrors.name)}
                  className={`w-full bg-muted/30 border ${getFieldBorderClass(newCompErrors.name)} text-foreground text-sm p-2.5 rounded-xl outline-none focus:ring-1 focus:ring-primary`}
                />
                <FieldError message={newCompErrors.name} />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-muted-foreground mb-1">GSTIN (Optional)</label>
                  <input
                    type="text"
                    maxLength={FORM_MAX_LENGTHS.gstin}
                    placeholder="e.g. 09CIFPS1329P2ZL"
                    value={newCompGstin}
                    onChange={(e) => {
                      const val = sanitizeGstinInput(e.target.value);
                      setNewCompGstin(val);
                      if (val.length >= 2 && !newCompStateCode && getStateByCode(val.slice(0, 2))) {
                        setNewCompStateCode(val.slice(0, 2));
                      }
                      if (newCompErrors.gstin || val.length === 15 || val.length === 0) {
                        setNewCompErrors((p) => ({ ...p, gstin: validateGSTIN(val, { stateCode: newCompStateCode }) }));
                      }
                    }}
                    onBlur={() => setNewCompErrors((p) => ({ ...p, gstin: validateGSTIN(newCompGstin, { stateCode: newCompStateCode }) }))}
                    aria-invalid={Boolean(newCompErrors.gstin)}
                    className={`w-full bg-muted/30 border ${getFieldBorderClass(newCompErrors.gstin)} text-foreground text-xs p-2.5 rounded-xl font-mono uppercase`}
                  />
                  <FieldError message={newCompErrors.gstin} />
                </div>
                <div>
                  <StateSelect
                    value={newCompStateCode}
                    onChange={(code) => {
                      setNewCompStateCode(code);
                      setNewCompErrors((p) => ({ ...p, stateCode: validateStateCode(code), gstin: validateGSTIN(newCompGstin, { stateCode: code }) }));
                    }}
                    label="State / Union Territory"
                    placeholder="Select State"
                  />
                  <FieldError message={newCompErrors.stateCode} />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold text-muted-foreground mb-1">Phone Number</label>
                  <input
                    type="tel"
                    inputMode="tel"
                    maxLength={FORM_MAX_LENGTHS.phone}
                    placeholder="e.g. 9876543210"
                    value={newCompPhone}
                    onChange={(e) => {
                      const v = sanitizePhoneInput(e.target.value);
                      setNewCompPhone(v);
                      if (newCompErrors.phone) setNewCompErrors((p) => ({ ...p, phone: validatePhone(v) }));
                    }}
                    onBlur={() => setNewCompErrors((p) => ({ ...p, phone: validatePhone(newCompPhone) }))}
                    aria-invalid={Boolean(newCompErrors.phone)}
                    className={`w-full bg-muted/30 border ${getFieldBorderClass(newCompErrors.phone)} text-foreground text-xs p-2.5 rounded-xl outline-none font-mono`}
                  />
                  <FieldError message={newCompErrors.phone} />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-muted-foreground mb-1">Proprietor Name</label>
                  <input
                    type="text"
                    maxLength={FORM_MAX_LENGTHS.name}
                    placeholder="e.g. Ranjana Shukla"
                    value={newCompProprietor}
                    onChange={(e) => setNewCompProprietor(e.target.value)}
                    className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-muted-foreground mb-1">Billing Address</label>
                <textarea
                  rows={2}
                  placeholder="Address, Industrial Area, City, Pincode"
                  value={newCompAddress}
                  onChange={(e) => setNewCompAddress(e.target.value)}
                  className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-border/40">
                <button
                  type="button"
                  onClick={() => setIsAddCompanyModalOpen(false)}
                  className="px-4 py-2 border border-border/60 rounded-xl text-xs font-semibold text-muted-foreground hover:bg-muted cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={creatingCompany}
                  className="px-5 py-2 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold transition-all disabled:opacity-50 cursor-pointer flex items-center gap-1.5"
                >
                  <Plus className="w-3.5 h-3.5 stroke-[2.5]" />
                  <span>{creatingCompany ? 'Registering Company...' : 'Create Company Workspace'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: INVITE TEAM MEMBER */}
      {isInviteModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="bg-card border border-border rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="flex items-center justify-between p-5 border-b border-border">
              <div className="flex items-center gap-2">
                <UserPlus className="w-5 h-5 text-primary" />
                <h3 className="text-base font-bold text-foreground">Invite Team Member</h3>
              </div>
              <button onClick={() => setIsInviteModalOpen(false)} className="text-muted-foreground hover:text-foreground p-1 rounded-lg cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleInviteMember} noValidate className="p-5 space-y-4">
              <div>
                <label className="block text-xs font-semibold text-foreground mb-1">Email Address</label>
                <input
                  type="email"
                  required
                  maxLength={FORM_MAX_LENGTHS.email}
                  placeholder="colleague@yourcompany.com"
                  value={inviteEmail}
                  onChange={(e) => {
                    setInviteEmail(e.target.value);
                    if (inviteEmailError) setInviteEmailError(validateEmail(e.target.value, { required: true }));
                  }}
                  onBlur={() => setInviteEmailError(validateEmail(inviteEmail, { required: true }))}
                  aria-invalid={Boolean(inviteEmailError)}
                  className={`w-full bg-muted/30 border ${getFieldBorderClass(inviteEmailError)} text-foreground text-sm p-2.5 rounded-xl outline-none`}
                />
                <FieldError message={inviteEmailError} />
              </div>
              <div>
                <label className="block text-xs font-semibold text-foreground mb-1">Role & Access Level</label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value)}
                  className="w-full bg-muted/30 border border-input text-foreground text-xs p-2.5 rounded-xl outline-none cursor-pointer"
                >
                  <option value="ADMIN">ADMIN (Full administrative access & settings)</option>
                  <option value="CA">CA (Chartered Accountant: journal, contra, and tax audits)</option>
                  <option value="EMPLOYEE">EMPLOYEE (Sales, Purchases & Payments creation)</option>
                  <option value="VIEWER">VIEWER (Read-only reports access)</option>
                </select>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsInviteModalOpen(false)}
                  className="px-4 py-2 border border-border/60 rounded-xl text-xs font-semibold text-muted-foreground hover:bg-muted cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={inviting}
                  className="px-4 py-2 bg-primary text-primary-foreground hover:bg-primary/90 rounded-xl text-xs font-bold transition-all disabled:opacity-50 cursor-pointer flex items-center gap-1.5"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{inviting ? 'Inviting...' : 'Send Invitation'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL: DELETE COMPANY CONFIRMATION */}
      {isDeleteModalOpen && currentCompany && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-200">
          <div className="bg-card border border-rose-500/40 rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-in zoom-in-95 duration-200">
            <div className="flex items-center justify-between p-5 border-b border-border bg-rose-500/10">
              <div className="flex items-center gap-2 text-rose-500">
                <AlertTriangle className="w-5 h-5" />
                <h3 className="text-base font-bold">Delete {currentCompany.name}?</h3>
              </div>
              <button onClick={() => setIsDeleteModalOpen(false)} className="text-muted-foreground hover:text-foreground p-1 rounded-lg cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-5 space-y-4">
              <p className="text-xs text-foreground leading-relaxed">
                This will permanently delete <strong>{currentCompany.name}</strong>, all transactions, invoices, customer balances, and vouchers.
              </p>
              <div>
                <label className="block text-xs font-semibold text-muted-foreground mb-1">
                  Type <strong>{currentCompany.name}</strong> to confirm:
                </label>
                <input
                  type="text"
                  value={deleteConfirmName}
                  onChange={(e) => setDeleteConfirmName(e.target.value)}
                  placeholder={currentCompany.name}
                  className="w-full bg-muted/30 border border-input text-foreground text-sm p-2.5 rounded-xl outline-none"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setIsDeleteModalOpen(false)}
                  className="px-4 py-2 border border-border/60 rounded-xl text-xs font-semibold text-muted-foreground hover:bg-muted cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleDeleteCompany}
                  disabled={deletingCompany || deleteConfirmName.trim() !== currentCompany.name.trim()}
                  className="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-bold transition-all disabled:opacity-50 cursor-pointer"
                >
                  {deletingCompany ? 'Deleting Company...' : 'Permanently Delete'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

    </DashboardLayout>
  );
}
