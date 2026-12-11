"use client";

import { useState, useEffect, useCallback } from "react";
import api from "@/utils/api";
import { useOptionalCompany } from "@/context/CompanyContext";
import {
  getAccessToken,
  isAuthenticated,
  getUser,
  setUser,
  AuthUser,
} from "@/utils/auth";

export interface RolePermissions {
  user: AuthUser | null;
  role: string;
  loading: boolean;
  isAdmin: boolean;
  isOwner: boolean;
  isCA: boolean;
  isEmployee: boolean;
  isViewer: boolean;
  canManageSettings: boolean;
  canManageUsers: boolean;
  canManageAccounting: boolean;
  canCreateTransactions: boolean;
  isReadOnly: boolean;
  hasRole: (allowedRoles: string[]) => boolean;
  refreshUser: () => Promise<AuthUser | null>;
}

export function useRole(): RolePermissions {
  const companyCtx = useOptionalCompany();
  const [user, setUserState] = useState<AuthUser | null>(() => getUser());
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async (): Promise<AuthUser | null> => {
    if (!isAuthenticated()) {
      setUserState(null);
      setLoading(false);
      return null;
    }

    try {
      const res = await api.get(`/api/v1/auth/me/`, { timeout: 6000 });
      const userData = res.data?.data;
      if (userData) {
        setUser(userData);
        setUserState(userData);
        setLoading(false);
        return userData;
      }
    } catch {
      // Fallback to local storage or JWT decoded data
      const localUser = getUser();
      setUserState(localUser);
    } finally {
      setLoading(false);
    }
    return null;
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const companyRole = companyCtx?.activeCompany?.role;
  const rawRole = (
    (typeof companyRole === "string" && companyRole.trim()) ||
    user?.role ||
    "VIEWER"
  ).toUpperCase();

  const isOwner = rawRole === "OWNER";
  const isAdmin = rawRole === "ADMIN";
  const isCA = rawRole === "CA";
  const isEmployee = rawRole === "EMPLOYEE";
  const isViewer = rawRole === "VIEWER";

  const canManageSettings = isOwner || isAdmin;
  const canManageUsers = isOwner || isAdmin;
  const canManageAccounting = isOwner || isAdmin || isCA;
  const canCreateTransactions = isOwner || isAdmin || isCA || isEmployee;
  const isReadOnly = isViewer;

  const hasRole = (allowedRoles: string[]): boolean => {
    if (isOwner) return true;
    const normalized = allowedRoles.map((r) => r.toUpperCase());
    if (isAdmin && (normalized.includes("ADMIN") || normalized.includes("OWNER"))) return true;
    return normalized.includes(rawRole);
  };

  return {
    user,
    role: rawRole,
    loading,
    isAdmin,
    isOwner,
    isCA,
    isEmployee,
    isViewer,
    canManageSettings,
    canManageUsers,
    canManageAccounting,
    canCreateTransactions,
    isReadOnly,
    hasRole,
    refreshUser,
  };
}
