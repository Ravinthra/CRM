import { useCallback, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  fetchNotificationsApi,
  markNotificationReadApi,
  type NotificationRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

interface NavItem {
  to: string;
  label: string;
  icon: string;
  permission?: string | string[];
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/app", label: "Workspace", icon: "bi-grid-1x2", end: true },
  {
    to: "/app/jobs",
    label: "Jobs",
    icon: "bi-briefcase",
    permission: "jobs.read",
  },
  {
    to: "/app/applications",
    label: "Applications",
    icon: "bi-file-earmark-person",
    permission: "candidates.read",
  },
  {
    to: "/app/candidates",
    label: "Candidates",
    icon: "bi-person-lines-fill",
    permission: "candidates.read",
  },
  {
    to: "/app/screening",
    label: "AI Screening",
    icon: "bi-cpu",
    permission: "screening.read",
  },
  {
    to: "/app/aptitude",
    label: "Aptitude & Bank",
    icon: "bi-ui-checks",
    permission: "aptitude.read",
  },
  {
    to: "/app/proctoring",
    label: "Proctoring Review",
    icon: "bi-camera-video",
    permission: "proctoring.read",
  },
  {
    to: "/app/interviews",
    label: "Interviews (Round 1)",
    icon: "bi-calendar2-check",
    permission: "interviews.read",
  },
  {
    to: "/app/round2",
    label: "Coding & Practical (R2)",
    icon: "bi-code-slash",
    permission: "interviews.read",
  },
  {
    to: "/app/hr-interviews",
    label: "HR & Client Decisions",
    icon: "bi-person-check",
    permission: "interviews.read",
  },
  {
    to: "/app/offers",
    label: "Offers",
    icon: "bi-file-earmark-check",
    permission: ["offers.read", "offers.create"],
  },
  {
    to: "/app/onboarding",
    label: "Onboarding",
    icon: "bi-clipboard2-check",
    permission: "onboarding.read",
  },
  {
    to: "/app/analytics",
    label: "Analytics & Reports",
    icon: "bi-bar-chart-line",
    permission: "dashboards.read",
  },
  {
    to: "/app/privacy",
    label: "Privacy & Retention",
    icon: "bi-shield-lock",
    permission: "users_roles_settings.read",
  },
  {
    to: "/app/release-readiness",
    label: "Release Readiness",
    icon: "bi-rocket-takeoff",
    permission: "users_roles_settings.read",
  },
  {
    to: "/app/chatbot",
    label: "Chatbot & Messaging",
    icon: "bi-chat-dots",
    permission: "candidates.read",
  },
  {
    to: "/app/users",
    label: "Users & Roles",
    icon: "bi-people",
    permission: "users_roles_settings.read",
  },
  {
    to: "/app/roles",
    label: "Permissions Matrix",
    icon: "bi-shield-check",
    permission: "users_roles_settings.read",
  },
  {
    to: "/app/settings",
    label: "Company Settings",
    icon: "bi-sliders",
    permission: "users_roles_settings.read",
  },
  {
    to: "/app/templates",
    label: "Message Templates",
    icon: "bi-chat-square-text",
    permission: "templates.read",
  },
  {
    to: "/app/audit-logs",
    label: "Audit Logs",
    icon: "bi-journal-text",
    permission: "audit_logs.read",
  },
];

export function StaffLayout() {
  const { user, logout, hasPermission } = useAuth();
  const navigate = useNavigate();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [bellOpen, setBellOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationRecord[]>([]);

  const loadNotifications = useCallback(async () => {
    try {
      const list = await fetchNotificationsApi();
      setNotifications(list);
    } catch {
      // Non-fatal in shell header
    }
  }, []);

  useEffect(() => {
    void loadNotifications();
  }, [loadNotifications]);

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const handleMarkRead = async (id: string) => {
    try {
      const updated = await markNotificationReadApi(id);
      setNotifications((prev) => prev.map((n) => (n.id === id ? updated : n)));
    } catch {
      // Ignore transient error
    }
  };

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const visibleNav = NAV_ITEMS.filter((item) => {
    if (!item.permission) return true;
    return Array.isArray(item.permission)
      ? item.permission.some((code) => hasPermission(code))
      : hasPermission(item.permission);
  });

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="sticky top-0 z-30 border-b border-border bg-surface">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-2 px-4 py-3 sm:gap-3 sm:px-6">
          <div className="flex min-w-0 flex-1 items-center gap-2 sm:gap-3">
            <button
              type="button"
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-border bg-surface text-ink-secondary hover:bg-primary-pale hover:text-primary lg:hidden"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label="Toggle navigation menu"
              aria-expanded={mobileMenuOpen}
            >
              <i className={`bi ${mobileMenuOpen ? "bi-x-lg" : "bi-list"} text-lg`} />
            </button>
            <Link to="/app" className="flex min-w-0 items-center gap-2.5">
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-primary text-white">
                <i className="bi bi-diagram-3-fill text-base" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-ink">
                  {user?.company?.name || "Recruitment CRM"}
                </p>
                <p className="truncate text-xs text-ink-muted">
                  Tenant: <code>{user?.company?.slug || "platform"}</code>
                </p>
              </div>
            </Link>
          </div>

          <div className="flex shrink-0 items-center gap-2 sm:gap-3">
            {user?.roles.map((r) => (
              <Badge key={r} variant="primary" className="hidden sm:inline-flex">
                {r}
              </Badge>
            ))}

            <div className="relative">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setBellOpen((o) => !o)}
                aria-label="Notifications"
                aria-expanded={bellOpen}
              >
                <i className="bi bi-bell" aria-hidden="true" />
                {unreadCount > 0 && (
                  <span className="inline-flex h-4 min-w-[16px] items-center justify-center rounded-full bg-primary px-1 text-[10px] font-bold text-white">
                    {unreadCount}
                  </span>
                )}
              </Button>

              {bellOpen && (
                <div
                  role="region"
                  aria-label="Notifications panel"
                  className="absolute right-0 mt-2 w-80 rounded-lg border border-border bg-surface p-3 shadow-lg"
                >
                  <div className="mb-2 flex items-center justify-between">
                    <span className="text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                      Notifications
                    </span>
                    <button
                      type="button"
                      className="text-xs text-primary hover:underline"
                      onClick={() => setBellOpen(false)}
                    >
                      Close
                    </button>
                  </div>
                  {notifications.length === 0 ? (
                    <p className="py-4 text-center text-xs text-ink-muted">
                      No notifications for your workspace.
                    </p>
                  ) : (
                    <ul className="max-h-64 space-y-2 overflow-y-auto">
                      {notifications.map((n) => (
                        <li
                          key={n.id}
                          className={cn(
                            "rounded-md border p-2.5 text-xs",
                            n.is_read
                              ? "border-border bg-surface"
                              : "border-primary-border bg-primary-pale/50"
                          )}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <p className="font-semibold text-ink">{n.title}</p>
                            {!n.is_read && (
                              <button
                                type="button"
                                className="shrink-0 text-[11px] font-medium text-primary hover:underline"
                                onClick={() => void handleMarkRead(n.id)}
                              >
                                Mark read
                              </button>
                            )}
                          </div>
                          <p className="mt-0.5 text-ink-secondary">{n.message}</p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            <Button
              variant="outline"
              size="sm"
              aria-label="Sign Out"
              onClick={() => void handleLogout()}
            >
              <i className="bi bi-box-arrow-right" aria-hidden="true" />
              <span className="hidden sm:inline">Sign Out</span>
            </Button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-7xl gap-6 px-4 py-6 sm:px-6">
        <aside
          className={cn(
            "w-60 shrink-0",
            mobileMenuOpen
              ? "fixed inset-y-16 left-4 z-40 rounded-xl border border-border bg-surface p-3 shadow-xl lg:static lg:block lg:border-0 lg:bg-transparent lg:p-0 lg:shadow-none"
              : "hidden lg:block"
          )}
        >
          <nav aria-label="Staff workspace navigation" className="space-y-1">
            {visibleNav.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileMenuOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "border border-primary-border bg-primary-pale text-primary-deep"
                      : "text-ink-secondary hover:bg-surface hover:text-ink"
                  )
                }
              >
                <i className={`bi ${item.icon}`} aria-hidden="true" />
                <span>{item.label}</span>
              </NavLink>
            ))}

            <div className="pt-4">
              <p className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wide text-ink-muted">
                Diagnostics
              </p>
              <Link
                to="/system-readiness"
                className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-ink-secondary hover:bg-surface hover:text-ink"
              >
                <i className="bi bi-activity" aria-hidden="true" />
                <span>System Readiness</span>
              </Link>
            </div>
          </nav>
        </aside>

        <main className="min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
