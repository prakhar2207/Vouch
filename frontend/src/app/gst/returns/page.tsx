"use client";

import React, { useEffect } from "react";
import { useRouter } from "next/navigation";
import DashboardLayout from "@/components/DashboardLayout";

/**
 * Compatibility redirect for /gst/returns -> /gst?tab=returns.
 * Preserves existing bookmarks, deep links, and query parameters.
 */
export default function LegacyGSTReturnsRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    const sp = typeof window !== "undefined" ? new URLSearchParams(window.location.search) : new URLSearchParams();
    const target = new URLSearchParams();
    target.set("tab", "returns");
    const ret = sp.get("return");
    const period = sp.get("period");
    if (ret) target.set("return", ret);
    if (period) target.set("period", period);
    router.replace(`/gst?${target.toString()}`);
  }, [router]);

  return (
    <DashboardLayout>
      <div className="max-w-3xl mx-auto p-12 text-center text-xs text-muted-foreground">
        Redirecting to unified GST Workspace...
      </div>
    </DashboardLayout>
  );
}
