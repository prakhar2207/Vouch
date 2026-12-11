"use client";

import { useState, useEffect, useRef } from "react";
import { Bell, CheckCircle2, AlertCircle } from "lucide-react";
import api from "@/utils/api";
import { isAuthenticated } from "@/utils/auth";
import { useToast } from "@/context/ToastContext";
import { useCompany } from "@/context/CompanyContext";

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
  const { companyId, availableCompanies, setActiveCompany } = useCompany();
  const [notifications, setNotifications] = useState<any[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [isOpen, setIsOpen] = useState(false);
  const [pushEnabled, setPushEnabled] = useState(false);
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">("default");
  const [pushPromptDismissed, setPushPromptDismissed] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(false);
  const initialLoad = useRef(true);
  const seenIds = useRef<Set<number>>(new Set());
  const ref = useRef<HTMLDivElement>(null);
  const requestScope = useRef(0);

  const VAPID_PUBLIC_KEY = process.env.NEXT_PUBLIC_VAPID_PUBLIC_KEY || "";

  useEffect(() => {
    const scope = ++requestScope.current;
    setNotifications([]);
    setUnreadCount(0);
    setPage(1);
    setHasMore(false);
    initialLoad.current = true;
    seenIds.current.clear();
    fetchNotifications(1, false, companyId, scope);
    checkPushSubscription(scope);
    
    // Refresh notifications every minute
    const interval = setInterval(() => fetchNotifications(1, false, companyId, scope), 60000);
    return () => { requestScope.current++; clearInterval(interval); };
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

  const fetchNotifications = async (requestedPage = 1, append = false, scopeCompanyId = companyId, scope = requestScope.current) => {
    try {
      if (!isAuthenticated()) return;
      const res = await api.get(`/api/v1/notifications/?page=${requestedPage}&page_size=30`, { headers: { "X-Company-ID": scopeCompanyId || "" } });
      if (scope !== requestScope.current || scopeCompanyId !== companyId) return;
      const received = Array.isArray(res.data) ? res.data : Array.isArray(res.data?.results) ? res.data.results : [];
      if (!initialLoad.current && !append) {
        received.filter((n: any) => !seenIds.current.has(n.id) && !n.is_read).forEach((n: any) => {
          toast.info(n.title || "New notification", n.message || "Open the notification centre to review it.");
        });
      }
      received.forEach((n: any) => seenIds.current.add(n.id));
      initialLoad.current = false;
      setNotifications((previous) => append
        ? [...previous, ...received.filter((n: any) => !previous.some((existing: any) => existing.id === n.id))]
        : received);
      setPage(requestedPage);
      setHasMore(requestedPage * (res.data?.page_size || 30) < (res.data?.count || received.length));
      setUnreadCount(Number.isFinite(res.data?.unread_count) ? res.data.unread_count : received.filter((n: any) => !n.is_read).length);
    } catch (e) {
      console.error(e);
    }
  };

  const markAllRead = async () => {
    try {
      if (!isAuthenticated()) return;
      const scope = requestScope.current, scopeCompanyId = companyId;
      await api.post(`/api/v1/notifications/mark-read/`, {}, { headers: { "X-Company-ID": scopeCompanyId || "" } });
      if (scope === requestScope.current) fetchNotifications(1, false, scopeCompanyId, scope);
    } catch (e) {
      console.error(e);
    }
  };

  const markRead = async (id: number) => {
    try {
      if (!isAuthenticated()) return;
      const scope = requestScope.current, scopeCompanyId = companyId;
      await api.post(`/api/v1/notifications/${id}/mark-read/`, {}, { headers: { "X-Company-ID": scopeCompanyId || "" } });
      if (scope === requestScope.current) fetchNotifications(1, false, scopeCompanyId, scope);
    } catch (e) {
      console.error(e);
    }
  };

  const checkPushSubscription = async (scope = requestScope.current) => {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      setPermission("unsupported");
      return;
    }
    setPermission(Notification.permission);
    try {
      const registration = await navigator.serviceWorker.ready;
      const subscription = await registration.pushManager.getSubscription();
      if (scope === requestScope.current && subscription && Notification.permission === "granted") setPushEnabled(true);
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
    } catch (e) {
      console.error("Failed to subscribe:", e);
      toast.error("Failed to enable notifications. Please check browser permissions.");
    }
  };

  const showPushPrompt = !pushPromptDismissed && !pushEnabled && permission !== "unsupported";

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-haspopup="dialog"
        aria-label={`Notifications${unreadCount > 0 ? ` (${unreadCount} unread)` : ''}`}
        className="relative p-2 text-muted-foreground hover:text-foreground rounded-xl hover:bg-muted/60 transition-colors cursor-pointer min-h-[44px] min-w-[44px] items-center justify-center flex"
        title="Notifications"
      >
        <Bell className="w-4 h-4" />
        {unreadCount > 0 && (
          <span className="absolute -top-0.5 -right-0.5 min-w-4 h-4 px-1 bg-red-500 text-white rounded-full ring-2 ring-background text-[9px] leading-4 text-center font-bold">
            {unreadCount > 99 ? "99+" : unreadCount}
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
            {unreadCount > 0 && (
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
            {notifications.length === 0 ? (
              <div className="p-8 text-center text-muted-foreground text-xs">
                No notifications yet.
              </div>
            ) : (
              <div className="divide-y divide-border/60">
        {notifications.map((n) => (
                  <div
                    key={n.id}
                    onClick={() => {
                      if (!n.is_read) markRead(n.id);
                      if (n.link) {
                        const destinationCompany = availableCompanies.find((c) => String(c.id) === String(n.company_id));
                        if (destinationCompany && destinationCompany.id !== companyId) setActiveCompany(destinationCompany);
                        const target = new URL(n.link, window.location.origin);
                        if (destinationCompany) target.searchParams.set("company_id", destinationCompany.id);
                        window.location.href = target.toString();
                      }
                    }}
                    className={`p-4 hover:bg-muted/40 transition-colors cursor-pointer ${
                      !n.is_read ? "bg-muted/10 border-l-2 border-l-blue-500" : ""
                    }`}
                  >
                    <div className="flex justify-between items-start mb-1">
                      <div className="min-w-0">
                        <span className={`mr-1.5 inline-flex rounded px-1 py-0.5 text-[9px] uppercase ${n.severity === "critical" ? "bg-rose-500/15 text-rose-500" : n.severity === "warning" ? "bg-amber-500/15 text-amber-500" : "bg-muted text-muted-foreground"}`}>
                          {n.severity || "info"}
                        </span>
                        <h4 className={`inline text-xs ${!n.is_read ? "font-bold text-foreground" : "font-medium text-foreground/80"}`}>
                          {n.title}
                        </h4>
                      </div>
                      <span className="text-[10px] text-muted-foreground whitespace-nowrap ml-2">
                        {new Date(n.created_at).toLocaleDateString()}
                      </span>
                    </div>
                    <p className={`text-xs ${!n.is_read ? "text-foreground/90" : "text-muted-foreground"}`}>
                      {n.message}
                    </p>
                    <div className="mt-1 flex gap-2 text-[10px] text-muted-foreground">
                      <span>{n.category || "general"}</span>
                      {n.resolved_at && <span>Resolved</span>}
                      {n.push_status === "failed" && <span>Push unavailable</span>}
                    </div>
                  </div>
                ))}
              </div>
            )}
            {hasMore && (
              <button onClick={() => fetchNotifications(page + 1, true)} className="w-full py-3 text-xs text-primary hover:bg-muted/40">
                Load older notifications
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
