import { MotionConfig } from "motion/react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { ProtectedPortalRoute } from "@/components/PortalGuards";
import { Button } from "@/components/ui/button";
import { StaffLayout } from "@/layouts/StaffLayout";
import { AuthProvider } from "@/lib/auth";
import { AuditLogsPage } from "@/pages/AuditLogsPage";
import { CandidateLoginPage } from "@/pages/CandidateLoginPage";
import { CandidatePortalPage } from "@/pages/CandidatePortalPage";
import { ClientLoginPage } from "@/pages/ClientLoginPage";
import { ClientPortalPage } from "@/pages/ClientPortalPage";
import { PortalHubPage } from "@/pages/PortalHubPage";
import { RolesPage } from "@/pages/RolesPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { StaffLoginPage } from "@/pages/StaffLoginPage";
import { StaffOverviewPage } from "@/pages/StaffOverviewPage";
import { SystemReadinessPage } from "@/pages/SystemReadinessPage";
import { TemplatesPage } from "@/pages/TemplatesPage";
import { UsersPage } from "@/pages/UsersPage";

function NotFoundPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="max-w-md rounded-xl border border-border bg-surface p-6 text-center shadow-card">
        <p className="text-xs font-semibold uppercase tracking-wide text-primary">404</p>
        <h1 className="mt-1 text-xl font-bold text-ink">Page not found</h1>
        <p className="mt-2 text-sm text-ink-secondary">
          The requested page does not exist or belongs to a later phase.
        </p>
        <Button className="mt-4" asChild>
          <Link to="/">Back to Portal Hub</Link>
        </Button>
      </div>
    </div>
  );
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<PortalHubPage />} />
            <Route path="/system-readiness" element={<SystemReadinessPage />} />

            {/* Separate Authentication Entry Points */}
            <Route path="/login" element={<StaffLoginPage />} />
            <Route path="/client/login" element={<ClientLoginPage />} />
            <Route path="/candidate/login" element={<CandidateLoginPage />} />

            {/* Isolated Staff CRM Workspace */}
            <Route
              path="/app"
              element={
                <ProtectedPortalRoute allowedPortals={["staff", "super_admin"]} loginPath="/login">
                  <StaffLayout />
                </ProtectedPortalRoute>
              }
            >
              <Route index element={<StaffOverviewPage />} />
              <Route
                path="users"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="users_roles_settings.read"
                  >
                    <UsersPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="roles"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="users_roles_settings.read"
                  >
                    <RolesPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="settings"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="users_roles_settings.read"
                  >
                    <SettingsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="templates"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="templates.read"
                  >
                    <TemplatesPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="audit-logs"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="audit_logs.read"
                  >
                    <AuditLogsPage />
                  </ProtectedPortalRoute>
                }
              />
            </Route>

            {/* Isolated Client Portal */}
            <Route
              path="/client"
              element={
                <ProtectedPortalRoute allowedPortals={["client"]} loginPath="/client/login">
                  <ClientPortalPage />
                </ProtectedPortalRoute>
              }
            />

            {/* Isolated Candidate Portal */}
            <Route
              path="/candidate"
              element={
                <ProtectedPortalRoute allowedPortals={["candidate"]} loginPath="/candidate/login">
                  <CandidatePortalPage />
                </ProtectedPortalRoute>
              }
            />

            <Route path="*" element={<NotFoundPage />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </MotionConfig>
  );
}

export default App;
