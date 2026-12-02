import { useCallback, useEffect, useState, type FormEvent } from "react";

import { SetupHandoffCard } from "@/components/SetupHandoffCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  createUserApi,
  deactivateUserApi,
  fetchHiringClientsApi,
  fetchRolesApi,
  fetchUsersApi,
  issueUserSetupCodeApi,
  provisionClientUserApi,
  type ClientOrganizationRecord,
  type RoleRecord,
  type SetupHandoffRecord,
  type TenantUserRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function UsersPage() {
  const { user: currentUser, hasPermission } = useAuth();
  const canCreate = hasPermission("users_roles_settings.create");
  const canUpdate = hasPermission("users_roles_settings.update");
  const canDelete = hasPermission("users_roles_settings.delete");

  const [users, setUsers] = useState<TenantUserRecord[]>([]);
  const [roles, setRoles] = useState<RoleRecord[]>([]);
  const [clientOrgs, setClientOrgs] = useState<ClientOrganizationRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [activeHandoff, setActiveHandoff] = useState<{
    email: string;
    handoff: SetupHandoffRecord;
  } | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [portalType, setPortalType] = useState<"staff" | "client" | "candidate">("staff");
  const [password, setPassword] = useState("");
  const [issueSetupCode, setIssueSetupCode] = useState(true);
  const [phone, setPhone] = useState("");
  const [department, setDepartment] = useState("");
  const [selectedRoleId, setSelectedRoleId] = useState("");
  const [selectedClientOrgId, setSelectedClientOrgId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [usersData, rolesData, clientsData] = await Promise.all([
        fetchUsersApi(),
        fetchRolesApi(),
        fetchHiringClientsApi().catch(() => [] as ClientOrganizationRecord[]),
      ]);
      setUsers(usersData);
      setRoles(rolesData);
      setClientOrgs(clientsData);
      if (rolesData.length > 0) {
        setSelectedRoleId((prev) => prev || rolesData[0].id);
      }
      if (clientsData.length > 0) {
        setSelectedClientOrgId((prev) => prev || clientsData[0].id);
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
      if (portalType === "client" && selectedClientOrgId && !password.trim()) {
        const res = await provisionClientUserApi(selectedClientOrgId, {
          email: email.trim(),
          full_name: fullName.trim(),
          title: department.trim(),
        });
        setActiveHandoff({ email: res.email, handoff: res.setup_handoff });
        setSuccessMsg(
          `Provisioned Client Portal login for ${res.full_name} with a 24h direct setup code.`
        );
        await loadAll();
      } else {
        const created = await createUserApi({
          email: email.trim(),
          full_name: fullName.trim(),
          portal_type: portalType,
          password: password.trim() || undefined,
          issue_setup_code: portalType !== "candidate" && (issueSetupCode || !password.trim()),
          phone: phone.trim(),
          department: department.trim(),
          role_ids: selectedRoleId ? [selectedRoleId] : [],
        });
        setUsers((prev) => [created, ...prev]);
        if (created.setup_handoff) {
          setActiveHandoff({ email: created.email, handoff: created.setup_handoff });
        }
        setSuccessMsg(`Created ${created.full_name} (${created.portal_type}) cleanly.`);
      }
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

  const handleIssueSetupCode = async (userRecord: TenantUserRecord) => {
    setError(null);
    setSuccessMsg(null);
    try {
      const res = await issueUserSetupCodeApi(userRecord.id);
      setActiveHandoff({ email: res.email, handoff: res.setup_handoff });
      setSuccessMsg(`Issued fresh 24h setup code for ${userRecord.full_name}. Hand over directly.`);
    } catch {
      setError("Could not issue a 24-hour setup code for this account.");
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

      {activeHandoff && (
        <SetupHandoffCard
          handoff={activeHandoff.handoff}
          recipientEmail={activeHandoff.email}
          onClose={() => setActiveHandoff(null)}
        />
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
                  <option value="client">Client Portal (Setup Code &amp; Passkey)</option>
                  <option value="candidate">Candidate Portal (Password &amp; Passkey)</option>
                </select>
              </div>
              {portalType === "client" && clientOrgs.length > 0 && (
                <div className="space-y-1">
                  <Label htmlFor="user-client-org">Agency Client Organization</Label>
                  <select
                    id="user-client-org"
                    value={selectedClientOrgId}
                    onChange={(e) => setSelectedClientOrgId(e.target.value)}
                    className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                  >
                    <option value="">Tenant Client Only</option>
                    {clientOrgs.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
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
              {portalType !== "candidate" && (
                <>
                  <div className="space-y-1">
                    <Label htmlFor="user-password">
                      Initial Password (Optional if issuing 24h Setup Code, min 10 chars)
                    </Label>
                    <Input
                      id="user-password"
                      type="password"
                      minLength={10}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="Leave blank to issue 24h setup code & QR"
                    />
                  </div>
                  <label className="flex items-center gap-2 pt-6 text-xs text-ink-secondary">
                    <input
                      type="checkbox"
                      checked={issueSetupCode || !password.trim()}
                      onChange={(e) => setIssueSetupCode(e.target.checked)}
                      className="h-4 w-4 accent-primary"
                    />
                    <span>Generate direct 24-hour Setup Code &amp; QR (never emailed)</span>
                  </label>
                </>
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
                          <div className="inline-flex flex-wrap justify-end gap-1.5">
                            {(canCreate || canUpdate) &&
                              u.is_active &&
                              u.portal_type !== "candidate" && (
                                <Button
                                  variant="outline"
                                  size="sm"
                                  onClick={() => void handleIssueSetupCode(u)}
                                >
                                  Issue 24h Setup Code
                                </Button>
                              )}
                            {canDelete && u.is_active && u.id !== currentUser?.id && (
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => void handleDeactivate(u.id)}
                              >
                                Deactivate
                              </Button>
                            )}
                          </div>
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
