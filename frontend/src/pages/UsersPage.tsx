import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  createUserApi,
  deactivateUserApi,
  fetchRolesApi,
  fetchUsersApi,
  type RoleRecord,
  type TenantUserRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function UsersPage() {
  const { user: currentUser, hasPermission } = useAuth();
  const canCreate = hasPermission("users_roles_settings.create");
  const canDelete = hasPermission("users_roles_settings.delete");

  const [users, setUsers] = useState<TenantUserRecord[]>([]);
  const [roles, setRoles] = useState<RoleRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [portalType, setPortalType] = useState<"staff" | "client" | "candidate">("staff");
  const [password, setPassword] = useState("");
  const [phone, setPhone] = useState("");
  const [department, setDepartment] = useState("");
  const [selectedRoleId, setSelectedRoleId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [usersData, rolesData] = await Promise.all([fetchUsersApi(), fetchRolesApi()]);
      setUsers(usersData);
      setRoles(rolesData);
      if (rolesData.length > 0) {
        setSelectedRoleId((prev) => prev || rolesData[0].id);
      }
    } catch {
      setError("Unable to load company users.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const created = await createUserApi({
        email: email.trim(),
        full_name: fullName.trim(),
        portal_type: portalType,
        password: portalType === "staff" ? password : "",
        phone: phone.trim(),
        department: department.trim(),
        role_ids: selectedRoleId ? [selectedRoleId] : [],
      });
      setUsers((prev) => [created, ...prev]);
      setSuccessMsg(`Created ${created.full_name} (${created.portal_type}) cleanly.`);
      setEmail("");
      setFullName("");
      setPassword("");
      setPhone("");
      setDepartment("");
      setShowForm(false);
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: unknown } })?.response?.data || "Could not create user.";
      setError(typeof detail === "string" ? detail : JSON.stringify(detail));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeactivate = async (id: string) => {
    setError(null);
    setSuccessMsg(null);
    try {
      await deactivateUserApi(id);
      setUsers((prev) => prev.map((u) => (u.id === id ? { ...u, is_active: false } : u)));
      setSuccessMsg("User deactivated cleanly.");
    } catch {
      setError("Failed to deactivate user.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">Users &amp; Portal Accounts</h1>
          <p className="text-sm text-ink-secondary">
            Strictly scoped to your company workspace. Sensitive mobile numbers are masked.
          </p>
        </div>
        {canCreate && (
          <Button onClick={() => setShowForm((s) => !s)}>
            <i className={`bi ${showForm ? "bi-x-lg" : "bi-person-plus"}`} aria-hidden="true" />
            {showForm ? "Cancel" : "Add User"}
          </Button>
        )}
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}
      {successMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-700">
          {successMsg}
        </div>
      )}

      {showForm && canCreate && (
        <Card className="border-primary-border">
          <CardHeader>
            <CardTitle>Create Tenant User</CardTitle>
            <CardDescription>
              Indian mobile numbers normalize automatically to <code>+91</code> and encrypt at rest.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleCreate(e)} className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="user-name">Full Name</Label>
                <Input
                  id="user-name"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Riya Synth"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="user-email">Email</Label>
                <Input
                  id="user-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="riya@acme.example.test"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="user-portal">Portal Scope</Label>
                <select
                  id="user-portal"
                  value={portalType}
                  onChange={(e) =>
                    setPortalType(e.target.value as "staff" | "client" | "candidate")
                  }
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                >
                  <option value="staff">Staff CRM</option>
                  <option value="client">Client Portal (OTP)</option>
                  <option value="candidate">Candidate Portal (OTP)</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="user-role">Assigned Role</Label>
                <select
                  id="user-role"
                  value={selectedRoleId}
                  onChange={(e) => setSelectedRoleId(e.target.value)}
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                >
                  {roles.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="user-phone">Indian Mobile (+91)</Label>
                <Input
                  id="user-phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+919000011223"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="user-dept">Department / Team</Label>
                <Input
                  id="user-dept"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  placeholder="Engineering Hiring"
                />
              </div>
              {portalType === "staff" && (
                <div className="space-y-1 sm:col-span-2">
                  <Label htmlFor="user-password">Initial Staff Password (min 10 chars)</Label>
                  <Input
                    id="user-password"
                    type="password"
                    required
                    minLength={10}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
              )}
              <div className="sm:col-span-2">
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Creating..." : "Create User"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Company Directory ({users.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="py-6 text-center text-sm text-ink-muted">Loading users...</p>
          ) : users.length === 0 ? (
            <p className="py-6 text-center text-sm text-ink-muted">No users found.</p>
          ) : (
            <>
              <div className="space-y-3 sm:hidden">
                {users.map((u) => (
                  <div key={u.id} className="rounded-lg border border-border bg-canvas/60 p-3">
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-ink">{u.full_name}</p>
                        <p className="text-xs text-ink-secondary">{u.email}</p>
                      </div>
                      <Badge variant={u.is_active ? "success" : "danger"}>
                        {u.is_active ? "Active" : "Inactive"}
                      </Badge>
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      <Badge variant="primary">{u.portal_type}</Badge>
                      {u.roles.map((r) => (
                        <Badge key={r} variant="neutral">
                          {r}
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
              </div>

              <div className="hidden overflow-x-auto sm:block">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-border bg-surface-muted text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                      <th className="px-3 py-2.5">Name &amp; Email</th>
                      <th className="px-3 py-2.5">Portal</th>
                      <th className="px-3 py-2.5">Roles</th>
                      <th className="px-3 py-2.5">Phone</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {users.map((u) => (
                      <tr key={u.id} className="hover:bg-primary-pale/40">
                        <td className="px-3 py-2.5">
                          <p className="font-medium text-ink">{u.full_name}</p>
                          <p className="text-xs text-ink-muted">{u.email}</p>
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge variant="primary">{u.portal_type}</Badge>
                        </td>
                        <td className="px-3 py-2.5">
                          <div className="flex flex-wrap gap-1">
                            {u.roles.map((r) => (
                              <Badge key={r} variant="neutral">
                                {r}
                              </Badge>
                            ))}
                          </div>
                        </td>
                        <td className="px-3 py-2.5 text-xs text-ink-secondary">
                          {u.phone_masked || "—"}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge variant={u.is_active ? "success" : "danger"}>
                            {u.is_active ? "Active" : "Inactive"}
                          </Badge>
                        </td>
                        <td className="px-3 py-2.5 text-right">
                          {canDelete && u.is_active && u.id !== currentUser?.id && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => void handleDeactivate(u.id)}
                            >
                              Deactivate
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
