"use client";
import React, { useEffect, useState } from "react";
import Image from "next/image";
import { X } from "lucide-react";

export default function PWAInstallPrompt() {
  const [deferredPrompt, setDeferredPrompt] = useState<any>(null);
  const [isVisible, setIsVisible] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;

    const isAlreadyStandalone = () =>
      window.matchMedia?.("(display-mode: standalone)").matches ||
      (window.navigator as Navigator & { standalone?: boolean }).standalone === true;

    const isDismissed = () => {
      try {
        const dismissedUntil = localStorage.getItem("pwa_install_dismissed_until");
        return Boolean(dismissedUntil && Number(dismissedUntil) > Date.now());
      } catch {
        return false;
      }
    };

    if (isAlreadyStandalone() || isDismissed()) {
      return;
    }

    const handleBeforeInstallPrompt = (e: Event) => {
      // Do not intercept or suppress the browser prompt if already standalone or recently dismissed
      if (isAlreadyStandalone() || isDismissed()) {
        return;
      }
      e.preventDefault();
      setDeferredPrompt(e);
      setIsVisible(true);
    };

    const handleAppInstalled = () => {
      setIsVisible(false);
      setDeferredPrompt(null);
      try {
        localStorage.setItem(
          "pwa_install_dismissed_until",
          String(Date.now() + 30 * 24 * 60 * 60 * 1000)
        );
      } catch {}
    };

    window.addEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
    window.addEventListener("appinstalled", handleAppInstalled);

    return () => {
      window.removeEventListener("beforeinstallprompt", handleBeforeInstallPrompt);
      window.removeEventListener("appinstalled", handleAppInstalled);
    };
  }, []);

  const handleInstallClick = async () => {
    if (!deferredPrompt) return;
    try {
      await deferredPrompt.prompt();
      const { outcome } = await deferredPrompt.userChoice;
      const cooldownDays = outcome === "accepted" ? 30 : 7;
      try {
        localStorage.setItem(
          "pwa_install_dismissed_until",
          String(Date.now() + cooldownDays * 24 * 60 * 60 * 1000)
        );
      } catch {}
    } catch {
      // BeforeInstallPromptEvent can only be used once; reset cleanly if already consumed
    } finally {
      setIsVisible(false);
      setDeferredPrompt(null);
    }
  };

  const handleDismiss = () => {
    setIsVisible(false);
    // 7-day dismissal persistence in localStorage
    try {
      localStorage.setItem(
        "pwa_install_dismissed_until",
        String(Date.now() + 7 * 24 * 60 * 60 * 1000)
      );
    } catch {}
  };

  if (!isVisible) return null;

  return (
    <div className="fixed bottom-4 right-4 z-50 w-full max-w-sm animate-in fade-in slide-in-from-bottom-4 duration-300">
      <div className="bg-card/95 border border-border/80 backdrop-blur-md text-card-foreground p-3.5 rounded-xl shadow-xl flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 rounded-lg overflow-hidden shrink-0 border border-border/80 shadow-2xs">
            <Image
              src="/logo-mark.png"
              alt="SriLekh"
              width={32}
              height={32}
              className="w-full h-full object-contain"
            />
          </div>
          <div className="min-w-0">
            <div className="text-xs font-semibold text-foreground truncate">Install SriLekh App</div>
            <div className="text-[11px] text-muted-foreground truncate">
              Faster keyboard navigation & offline access
            </div>
          </div>
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          <button
            onClick={handleInstallClick}
            className="px-2.5 py-1 bg-primary text-primary-foreground hover:bg-primary/90 rounded-md text-xs font-semibold shadow-2xs transition-all cursor-pointer"
          >
            Install
          </button>
          <button
            onClick={handleDismiss}
            className="p-1 text-muted-foreground hover:text-foreground rounded-md hover:bg-muted/60 transition-colors cursor-pointer"
            aria-label="Dismiss for 7 days"
            title="Dismiss for 7 days"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
