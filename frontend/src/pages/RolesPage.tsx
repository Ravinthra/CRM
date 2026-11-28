import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  fetchPermissionCatalogApi,
  fetchRolesApi,
  updateRolePermissionsApi,
  type PermissionCatalogItem,
  type RoleRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

type ScopeOption = "all" | "team" | "own" | "assigned";

export function RolesPage() {
  const { hasPermission, refreshUser } = useAuth();
  const canUpdate = hasPermission("users_roles_settings.update");

  const [roles, setRoles] = useState<RoleRecord[]>([]);
  const [catalog, setCatalog] = useState<PermissionCatalogItem[]>([]);
  const [selectedRoleId, setSelectedRoleId] = useState<string>("");
  const [draftMap, setDraftMap] = useState<Record<string, ScopeOption>>({});
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const syncDraftFromRole = useCallback((role: RoleRecord | undefined) => {
    if (!role) return;
    const next: Record<string, ScopeOption> = {};
    for (const p of role.permissions) {
      next[p.permission_code] = p.scope;
    }
    setDraftMap(next);
  }, []);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rolesRes, catalogRes] = await Promise.all([
        fetchRolesApi(),
        fetchPermissionCatalogApi(),
      ]);
      setRoles(rolesRes);
      setCatalog(catalogRes);
      const initial = rolesRes[0];
      if (initial) {
        setSelectedRoleId((prev) => {
          if (prev) return prev;
          syncDraftFromRole(initial);
          return initial.id;
        });
      }
    } catch {
      setError("Failed to load roles and permissions.");
    } finally {
      setLoading(false);
    }
  }, [syncDraftFromRole]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const activeRole = roles.find((r) => r.id === selectedRoleId);

  const handleRoleChange = (roleId: string) => {
    setSelectedRoleId(roleId);
    setSavedMsg(null);
    syncDraftFromRole(roles.find((r) => r.id === roleId));
  };

  const togglePermission = (code: string) => {
    if (!canUpdate) return;
    setDraftMap((prev) => {
      const next = { ...prev };
      if (next[code]) {
        delete next[code];
      } else {
        next[code] = "own";
      }
      return next;
    });
  };

  const changeScope = (code: string, scope: ScopeOption) => {
    if (!canUpdate) return;
    setDraftMap((prev) => ({ ...prev, [code]: scope }));
  };

  const handleSave = async () => {
    if (!activeRole || !canUpdate) return;
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const assignments = Object.entries(draftMap).map(([permission_code, scope]) => ({
        permission_code,
        scope,
      }));
      const updated = await updateRolePermissionsApi(activeRole.id, {
        reason: reason.trim() || "Role matrix update",
        assignments,
      });
      setRoles((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      await refreshUser();
      setSavedMsg(`Updated permissions for ${updated.name} and logged audit trail.`);
      setReason("");
    } catch {
      setError("Unable to update role permissions.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-ink">Dynamic Roles &amp; Permissions Matrix</h1>
        <p className="text-sm text-ink-secondary">
          Permissions are stored in <code>role_permissions</code> and evaluated dynamically on every
          API call.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
          {savedMsg}
        </div>
      )}

      {loading ? (
        <Card>
          <CardContent className="p-6 text-sm text-ink-muted">Loading RBAC matrix...</CardContent>
        </Card>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>Select Role to Inspect or Edit</CardTitle>
              <CardDescription>{activeRole?.description}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap gap-2">
                {roles.map((r) => (
                  <Button
                    key={r.id}
                    variant={r.id === selectedRoleId ? "default" : "outline"}
                    size="sm"
                    onClick={() => handleRoleChange(r.id)}
                  >
                    {r.name}
                    <Badge variant="neutral" className="ml-1 bg-white/80">
                      {r.permissions.length}
                    </Badge>
                  </Button>
                ))}
              </div>

              {canUpdate && (
                <div className="flex flex-col gap-3 rounded-lg border border-border bg-canvas p-3 sm:flex-row sm:items-end">
                  <div className="flex-1 space-y-1">
                    <Label htmlFor="rbac-reason">Audit Reason for Change</Label>
                    <Input
                      id="rbac-reason"
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="Grant template drafting to Recruiter"
                    />
                  </div>
                  <Button onClick={() => void handleSave()} disabled={saving}>
                    {saving ? "Saving..." : "Save Role Matrix"}
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Module Permissions ({Object.keys(draftMap).length} granted)</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {catalog.map((item) => {
                  const grantedScope = draftMap[item.code];
                  const isEnabled = Boolean(grantedScope);
                  return (
                    <div
                      key={item.code}
                      className={`rounded-lg border p-3 transition-colors ${
                        isEnabled
                          ? "border-primary-border bg-primary-pale/40"
                          : "border-border bg-surface"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <label className="flex cursor-pointer items-start gap-2">
                          <input
                            type="checkbox"
                            checked={isEnabled}
                            disabled={!canUpdate}
                            onChange={() => togglePermission(item.code)}
                            className="mt-0.5 h-4 w-4 accent-primary"
                          />
                          <div>
                            <p className="text-xs font-semibold text-ink">{item.code}</p>
                            <p className="text-[11px] text-ink-muted">{item.description}</p>
                          </div>
                        </label>
                      </div>

                      {isEnabled && (
                        <div className="mt-2 flex items-center justify-between gap-2 border-t border-primary-border/60 pt-2">
                          <span className="text-[11px] font-medium text-ink-secondary">Scope</span>
                          <select
                            aria-label={`Scope for ${item.code}`}
                            disabled={!canUpdate}
                            value={grantedScope}
                            onChange={(e) =>
                              changeScope(item.code, e.target.value as ScopeOption)
                            }
                            className="h-7 rounded border border-primary-border bg-surface px-2 text-xs text-ink"
                          >
                            <option value="all">all</option>
                            <option value="team">team</option>
                            <option value="own">own</option>
                            <option value="assigned">assigned</option>
                          </select>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
