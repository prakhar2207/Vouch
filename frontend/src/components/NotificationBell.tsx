"use client";

import { useState, useEffect, useRef } from "react";
import { Bell, CheckCircle2, AlertCircle } from "lucide-react";
import api from "@/utils/api";
import { isAuthenticated } from "@/utils/auth";
import { useToast } from "@/context/ToastContext";
import { useCompany } from "@/context/CompanyContext";
import { RequestGeneration } from "@/lib/async/request-generation";
import { trackNotificationBatch } from "@/lib/async/notification-batch";

const urlBase64ToUint8Array = (base64String: string) => {
  const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/\-/g, "+").replace(/_/g, "/");
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
};

export function NotificationBell() {
  const { toast } = useToast();
  const { companyId } = useCompany();
  const [notifications, setNotifications] = useState<any[]>([]);
  const [notificationsCompanyId, setNotificationsCompanyId] = useState<string | null>(null);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [pushEnabled, setPushEnabled] = useState(false);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">("default");
  const [pushPromptDismissed, setPushPromptDismissed] = useState(false);
  const initialLoad = useRef(true);
  const seenIds = useRef<Set<number>>(new Set());
  const requestGeneration = useRef(new RequestGeneration());
  const requestAbort = useRef<AbortController | null>(null);
  const companyIdRef = useRef(companyId);
  companyIdRef.current = companyId;
  const ref = useRef<HTMLDivElement>(null);

  const VAPID_PUBLIC_KEY = process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY || "";

  useEffect(() => {
    if (!companyId) {
      requestGeneration.current.invalidate();
      requestAbort.current?.abort();
      seenIds.current.clear();
      initialLoad.current = true;
      setNotifications([]);
      setNotificationsCompanyId(null);
      setUnreadCount(0);
      return;
    }
    seenIds.current.clear();
    initialLoad.current = true;
    setNotifications([]);
    setNotificationsCompanyId(null);
    setUnreadCount(0);
    void fetchNotifications(companyId);
    checkPushSubscription();
    const interval = setInterval(() => void fetchNotifications(companyId), 60000);
    const clearSession = () => {
      requestGeneration.current.invalidate();
      requestAbort.current?.abort();
      seenIds.current.clear();
      initialLoad.current = true;
      setNotifications([]);
      setNotificationsCompanyId(null);
      setUnreadCount(0);
    };
    const refreshSession = () => void fetchNotifications(companyId);
    window.addEventListener("vouch:auth-session-cleared", clearSession);
    window.addEventListener("vouch:auth-session-updated", refreshSession);
    return () => {
      clearInterval(interval);
      window.removeEventListener("vouch:auth-session-cleared", clearSession);
      window.removeEventListener("vouch:auth-session-updated", refreshSession);
      requestGeneration.current.invalidate();
      requestAbort.current?.abort();
    };
  }, [companyId]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const fetchNotifications = async (targetCompanyId = companyIdRef.current) => {
    if (!targetCompanyId || !isAuthenticated()) return;
    const token = requestGeneration.current.begin();
    requestAbort.current?.abort();
    const controller = new AbortController();
    requestAbort.current = controller;
    try {
      const res = await api.get(`/api/v1/notifications/`, {
        headers: { "X-Company-ID": targetCompanyId },
        signal: controller.signal,
      });
      if (!requestGeneration.current.isCurrent(token) || companyIdRef.current !== targetCompanyId || !isAuthenticated()) return;
      const received = Array.isArray(res.data) ? res.data : [];
      trackNotificationBatch(received, seenIds.current, initialLoad.current).forEach((n: any) => {
        toast.info(n.title || "New notification", n.message || "Open the notification centre to review it.");
      });
      initialLoad.current = false;
      setNotifications(received);
      setNotificationsCompanyId(targetCompanyId);
      setUnreadCount(received.filter((n: any) => !n.is_read).length);
    } catch (e) {
      if (requestGeneration.current.isCurrent(token) && companyIdRef.current === targetCompanyId) console.error(e);
    }
  };

  const markAllRead = async () => {
    const targetCompanyId = companyIdRef.current;
    try {
      if (!targetCompanyId || !isAuthenticated()) return;
      await api.post(`/api/v1/notifications/mark-read/`, {}, { headers: { "X-Company-ID": targetCompanyId } });
      if (companyIdRef.current === targetCompanyId && isAuthenticated()) void fetchNotifications(targetCompanyId);
    } catch (e) {
      console.error(e);
    }
  };

  const markRead = async (id: number) => {
    const targetCompanyId = companyIdRef.current;
    try {
      if (!targetCompanyId || !isAuthenticated()) return;
      await api.post(`/api/v1/notifications/${id}/mark-read/`, {}, { headers: { "X-Company-ID": targetCompanyId } });
      if (companyIdRef.current === targetCompanyId && isAuthenticated()) void fetchNotifications(targetCompanyId);
    } catch (e) {
      console.error(e);
    }
  };

  const checkPushSubscription = async () => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      setPermission("unsupported");
      return;
    }
    setPermission(Notification.permission);
    try {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (subscription && Notification.permission === "granted") setPushEnabled(true);
    } catch (e) {
      console.error("Unable to inspect push subscription:", e);
    }
  };

  const subscribeToPush = async () => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      toast.error("Notifications unavailable", "This browser does not support push notifications. In-app alerts remain available.");
      return;
    }
    if (!VAPID_PUBLIC_KEY || VAPID_PUBLIC_KEY.length < 40) {
      toast.error("Notifications unavailable", "Push notifications are not configured for this site. In-app alerts remain available.");
      return;
    }
    try {
      const granted = await Notification.requestPermission();
      setPermission(granted);
      if (granted !== "granted") {
        if (granted === "denied") toast.error("Permission blocked", "Allow notifications for this site in your browser’s site settings, then try again.");
        return;
      }
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(VAPID_PUBLIC_KEY),
      });

      await api.post(`/api/v1/notifications/subscribe/`, subscription.toJSON());
      setPushEnabled(true);
      toast.success("Push notifications enabled!");
    } catch (e: any) {
      if (e?.name === "AbortError") {
        console.warn("Push subscription aborted by browser push service:", e?.message || e);
        toast.error(
          "Push service unavailable",
          "Your browser's push service rejected registration (common in private windows or restricted networks). In-app alerts remain active."
        );
      } else {
        console.error("Failed to subscribe:", e);
        toast.error("Failed to enable notifications. Please check browser permissions.");
      }
    }
  };

  const visibleNotifications = notificationsCompanyId === companyId ? notifications : [];
  const visibleUnreadCount = notificationsCompanyId === companyId ? unreadCount : 0;
  const showPushPrompt = !pushPromptDismissed && !pushEnabled && permission !== "unsupported";

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-haspopup="dialog"
        aria-label={`Notifications${visibleUnreadCount > 0 ? ` (${visibleUnreadCount} unread)` : ''}`}
        className="relative p-2 text-muted-foreground hover:text-foreground rounded-xl hover:bg-muted/60 transition-colors cursor-pointer min-h-[44px] min-w-[44px] items-center justify-center flex"
        title="Notifications"
      >
        <Bell className="w-4 h-4" />
        {visibleUnreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-4 h-4 px-1 bg-red-500 text-white rounded-full ring-2 ring-background text-[9px] leading-4 text-center font-bold">
            {visibleUnreadCount > 99 ? "99+" : visibleUnreadCount}
          </span>
        )}
      </button>

      {showPushPrompt && (
        <div className="absolute right-0 top-full mt-2 w-72 rounded-xl border border-blue-500/25 bg-card p-3 shadow-xl z-50 text-xs">
          {permission === "denied" ? (
            <p className="text-muted-foreground">Browser notifications are blocked. Enable them in this site’s browser settings; in-app alerts remain available.</p>
          ) : (
            <div className="flex items-center justify-between gap-3">
              <span className="text-muted-foreground">Get important updates when SriLekh is in the background.</span>
              <button onClick={subscribeToPush} className="shrink-0 rounded-lg bg-primary px-2.5 py-1.5 font-semibold text-primary-foreground">Enable</button>
            </div>
          )}
          <button onClick={() => setPushPromptDismissed(true)} className="mt-2 text-[10px] text-muted-foreground underline">Not now</button>
        </div>
      )}

      {isOpen && (
        <div
          role="region"
          aria-label="Notifications"
          className="absolute right-0 mt-2 w-80 sm:w-96 bg-card border border-border shadow-2xl rounded-2xl z-50 overflow-hidden"
        >
          <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between">
            <h3 className="font-bold text-sm text-foreground">Notifications</h3>
            {visibleUnreadCount > 0 && (
              <button
                onClick={markAllRead}
                className="text-xs text-blue-400 hover:text-blue-300 transition-colors flex items-center gap-1"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                Mark all read
              </button>
            )}
          </div>
          
          {!pushEnabled && permission !== "denied" && permission !== "unsupported" && (
            <div className="p-3 bg-blue-500/10 border-b border-blue-500/20 text-xs text-blue-400 flex flex-col gap-2">
              <div className="flex items-start gap-2">
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>Enable push notifications to receive real-time updates when the app is closed.</span>
              </div>
              <button 
                onClick={subscribeToPush}
                className="self-end px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded shadow-sm font-semibold transition-colors cursor-pointer"
              >
                Enable Notifications
              </button>
            </div>
          )}

          <div className="max-h-96 overflow-y-auto">
            {visibleNotifications.length === 0 ? (
              <div className="p-8 text-center text-muted-foreground text-xs">
                No notifications yet.
              </div>
            ) : (
              <div className="divide-y divide-border/60">
                {visibleNotifications.map((n) => (
                  <div
                    key={n.id}
                    onClick={() => {
                      if (!n.is_read) markRead(n.id);
                      if (n.link) window.location.href = n.link;
                    }}
                    className={`p-4 hover:bg-muted/40 transition-colors cursor-pointer ${
                      !n.is_read ? "bg-muted/10 border-l-2 border-l-blue-500" : ""
                    }`}
                  >
                    <div className="flex justify-between items-start mb-1">
                      <h4 className={`text-xs ${!n.is_read ? "font-bold text-foreground" : "font-medium text-foreground/80"}`}>
                        {n.title}
                      </h4>
                      <span className="text-[10px] text-muted-foreground whitespace-nowrap ml-2">
                        {new Date(n.created_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p className={`text-xs ${!n.is_read ? "text-foreground/90" : "text-muted-foreground"}`}>
                      {n.message}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
