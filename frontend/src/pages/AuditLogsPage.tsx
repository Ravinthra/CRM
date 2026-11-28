import { useCallback, useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  downloadAuditCsvApi,
  fetchAuditLogsApi,
  type AuditLogRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function AuditLogsPage() {
  const { hasPermission } = useAuth();
  const canExport = hasPermission("audit_logs.export");

  const [logs, setLogs] = useState<AuditLogRecord[]>([]);
  const [moduleFilter, setModuleFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchAuditLogsApi(
        moduleFilter.trim() ? { module: moduleFilter.trim() } : undefined
      );
      setLogs(data);
    } catch {
      setError("Unable to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [moduleFilter]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const handleCsvExport = async () => {
    try {
      const blob = await downloadAuditCsvApi();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "audit_logs.csv";
      link.click();
      URL.revokeObjectURL(url);
      void loadLogs();
    } catch {
      setError("Failed to export audit logs.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">Immutable Tenant Audit Logs</h1>
          <p className="text-sm text-ink-secondary">
            Every login, permission edit, setting change, and export is audited with actor &amp; IP.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          <Input
            aria-label="Filter audit logs by module"
            placeholder="Filter module (e.g. auth, rbac)"
            value={moduleFilter}
            onChange={(e) => setModuleFilter(e.target.value)}
            className="w-56"
          />
          {canExport && (
            <Button variant="outline" onClick={() => void handleCsvExport()}>
              <i className="bi bi-download" aria-hidden="true" />
              Export CSV
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Audit Events ({logs.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="py-6 text-center text-sm text-ink-muted">Loading audit logs...</p>
          ) : logs.length === 0 ? (
            <p className="py-6 text-center text-sm text-ink-muted">No matching audit entries.</p>
          ) : (
            <>
              <div className="space-y-2.5 sm:hidden">
                {logs.map((row) => (
                  <div key={row.id} className="rounded-lg border border-border bg-canvas/60 p-3">
                    <div className="flex items-center justify-between gap-2">
                      <Badge variant="primary">{row.module}</Badge>
                      <span className="text-[11px] text-ink-muted">
                        {new Date(row.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="mt-1 text-sm font-semibold text-ink">{row.action}</p>
                    <p className="text-xs text-ink-secondary">{row.actor_email || "System"}</p>
                    {row.reason && <p className="mt-1 text-xs text-ink-muted">{row.reason}</p>}
                  </div>
                ))}
              </div>

              <div className="hidden overflow-x-auto sm:block">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-border bg-surface-muted text-xs font-semibold uppercase tracking-wide text-ink-secondary">
                      <th className="px-3 py-2.5">Timestamp</th>
                      <th className="px-3 py-2.5">Module</th>
                      <th className="px-3 py-2.5">Action</th>
                      <th className="px-3 py-2.5">Actor</th>
                      <th className="px-3 py-2.5">Reason</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {logs.map((row) => (
                      <tr key={row.id} className="hover:bg-primary-pale/40">
                        <td className="px-3 py-2 text-xs text-ink-muted">
                          {new Date(row.created_at).toLocaleString()}
                        </td>
                        <td className="px-3 py-2">
                          <Badge variant="primary">{row.module}</Badge>
                        </td>
                        <td className="px-3 py-2 font-medium text-ink">{row.action}</td>
                        <td className="px-3 py-2 text-xs text-ink-secondary">
                          {row.actor_email || "System"}
                        </td>
                        <td className="px-3 py-2 text-xs text-ink-muted">{row.reason || "—"}</td>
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
