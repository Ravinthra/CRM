import React from "react";
import { Link, Navigate } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/lib/auth";

interface PortalGuardProps {
  allowedPortals: Array<"staff" | "client" | "candidate" | "super_admin">;
  loginPath: string;
  requiredPermission?: string | string[];
  children: React.ReactNode;
}

export function ProtectedPortalRoute({
  allowedPortals,
  loginPath,
  requiredPermission,
  children,
}: PortalGuardProps) {
  const { user, loading, hasPermission, logout } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <div className="flex items-center gap-2 rounded-lg border border-border bg-surface px-4 py-3 text-sm text-ink-secondary shadow-card">
          <i className="bi bi-hourglass-split text-primary" aria-hidden="true" />
          Verifying portal session...
        </div>
      </div>
    );
  }

  if (!user) {
    return <Navigate to={loginPath} replace />;
  }

  if (!allowedPortals.includes(user.portal_type)) {
    const homeForPortal =
      user.portal_type === "client"
        ? "/client"
        : user.portal_type === "candidate"
          ? "/candidate"
          : "/app";
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
        <Card className="max-w-md border-red-200" role="alert">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-danger">
              <i className="bi bi-shield-exclamation" aria-hidden="true" />
              Portal Access Restricted
            </CardTitle>
            <CardDescription>
              Your active session belongs to the <strong>{user.portal_type}</strong> portal and
              cannot access this route.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild size="sm">
              <Link to={homeForPortal}>Return to My Portal</Link>
            </Button>
            <Button variant="outline" size="sm" onClick={() => void logout()}>
              Sign Out
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const permissionGranted = !requiredPermission
    ? true
    : Array.isArray(requiredPermission)
      ? requiredPermission.some((code) => hasPermission(code))
      : hasPermission(requiredPermission);

  if (!permissionGranted && requiredPermission) {
    const label = Array.isArray(requiredPermission)
      ? requiredPermission.join(" or ")
      : requiredPermission;
    return (
      <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-6" role="alert">
        <div className="flex items-start gap-3">
          <i className="bi bi-lock-fill text-lg text-warning" aria-hidden="true" />
          <div>
            <h2 className="text-base font-semibold text-ink">Permission Denied</h2>
            <p className="mt-1 text-sm text-ink-secondary">
              Your current role lacks <code>{label}</code>. Contact your company Admin if access is
              required.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
