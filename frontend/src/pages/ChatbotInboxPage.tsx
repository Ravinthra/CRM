import { useCallback, useEffect, useState, type FormEvent } from "react";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  dispatchWhatsAppMessageApi,
  fetchDispatchLogsApi,
  fetchStaffChatbotSessionsApi,
  replyStaffChatbotSessionApi,
  type ChatbotLanguageValue,
  type ChatbotSessionRecord,
  type MessageDispatchLogRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

export function ChatbotInboxPage() {
  const { hasPermission } = useAuth();
  const canUpdate = hasPermission("candidates.update");

  const [sessions, setSessions] = useState<ChatbotSessionRecord[]>([]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [dispatchLogs, setDispatchLogs] = useState<MessageDispatchLogRecord[]>([]);
  const [handoffOnly, setHandoffOnly] = useState(false);
  const [channelFilter, setChannelFilter] = useState<string>("");
  const [languageFilter, setLanguageFilter] = useState<string>("");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [replyText, setReplyText] = useState("");
  const [resolveHandoff, setResolveHandoff] = useState(true);
  const [sendingReply, setSendingReply] = useState(false);

  // WhatsApp outbound messaging state
  const [waPhone, setWaPhone] = useState("");
  const [waLanguage, setWaLanguage] = useState<ChatbotLanguageValue>("en");
  const [waTemplate, setWaTemplate] = useState("greeting");
  const [waBody, setWaBody] = useState("");
  const [sendingWa, setSendingWa] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sessList, logs] = await Promise.all([
        fetchStaffChatbotSessionsApi({
          handoff_only: handoffOnly || undefined,
          channel: channelFilter || undefined,
          language: languageFilter || undefined,
        }),
        fetchDispatchLogsApi(),
      ]);
      setSessions(sessList);
      setDispatchLogs(logs);
      setSelectedId((prev) =>
        prev && sessList.some((s) => s.id === prev) ? prev : sessList[0]?.id || ""
      );
    } catch {
      setError("Failed to load chatbot sessions and messaging logs.");
    } finally {
      setLoading(false);
    }
  }, [channelFilter, handoffOnly, languageFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const selectedSession = sessions.find((s) => s.id === selectedId) || null;

  const handleReplySubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedSession || !replyText.trim()) return;
    setSendingReply(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await replyStaffChatbotSessionApi(selectedSession.id, {
        text: replyText.trim(),
        resolve_handoff: resolveHandoff,
      });
      setSessions((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      setReplyText("");
      setSuccessMsg("Recruiter response posted and logged to audit trail.");
      const logs = await fetchDispatchLogsApi();
      setDispatchLogs(logs);
    } catch {
      setError("Unable to send recruiter reply.");
    } finally {
      setSendingReply(false);
    }
  };

  const handleWhatsAppSend = async (e: FormEvent) => {
    e.preventDefault();
    setSendingWa(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const log = await dispatchWhatsAppMessageApi({
        recipient_phone: waPhone.trim(),
        language: waLanguage,
        template_code: waTemplate,
        body: waBody.trim(),
      });
      setDispatchLogs((prev) => [log, ...prev]);
      setWaBody("");
      setSuccessMsg(
        `WhatsApp dispatched to ${log.recipient_masked} (${waLanguage.toUpperCase()} · ${log.mode}).`
      );
    } catch (err: unknown) {
      const detail = (err as { response?: { data?: { detail?: string | string[] } } })?.response
        ?.data?.detail;
      setError(
        Array.isArray(detail)
          ? detail.join(" ")
          : detail || "Failed to send WhatsApp message (check +91 10-digit mobile number)."
      );
    } finally {
      setSendingWa(false);
    }
  };

  return (
    <div className="min-w-0 space-y-6">
      <BlurFade delay={0.02}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold text-ink">Chatbot &amp; WhatsApp Messaging</h1>
            <p className="text-sm text-ink-secondary">
              Review candidate Web/WhatsApp bot transcripts, resolve recruiter handoffs, and dispatch
              localized English/Tamil/Hindi WhatsApp updates.
            </p>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadData()}>
            <i className="bi bi-arrow-clockwise mr-1.5" aria-hidden="true" />
            Refresh Queue
          </Button>
        </div>
      </BlurFade>

      {error && (
        <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
          {error}
        </div>
      )}
      {successMsg && (
        <div className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep">
          {successMsg}
        </div>
      )}

      {/* Session Queue + Transcript Split */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <Card className="min-w-0 lg:col-span-5">
          <CardHeader>
            <CardTitle>Chatbot Sessions</CardTitle>
            <CardDescription>Filter by handoff status, channel, or language.</CardDescription>
            <div className="flex flex-wrap gap-2 pt-2">
              <Button
                type="button"
                size="sm"
                variant={handoffOnly ? "default" : "outline"}
                onClick={() => setHandoffOnly((v) => !v)}
              >
                Handoffs Only
              </Button>
              <select
                aria-label="Filter channel"
                value={channelFilter}
                onChange={(e) => setChannelFilter(e.target.value)}
                className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-ink"
              >
                <option value="">All Channels</option>
                <option value="web">Web</option>
                <option value="whatsapp">WhatsApp</option>
              </select>
              <select
                aria-label="Filter language"
                value={languageFilter}
                onChange={(e) => setLanguageFilter(e.target.value)}
                className="h-8 rounded-md border border-border bg-surface px-2 text-xs text-ink"
              >
                <option value="">All Languages</option>
                <option value="en">English (en)</option>
                <option value="ta">Tamil (ta)</option>
                <option value="hi">Hindi (hi)</option>
              </select>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            {loading ? (
              <p className="text-xs text-ink-muted">Loading sessions...</p>
            ) : sessions.length === 0 ? (
              <p className="text-xs text-ink-muted">No matching chatbot sessions yet.</p>
            ) : (
              sessions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  onClick={() => setSelectedId(s.id)}
                  className={cn(
                    "w-full rounded-lg border p-3 text-left transition-colors",
                    s.id === selectedId
                      ? "border-primary bg-primary-pale/70"
                      : "border-border bg-canvas hover:border-primary-border"
                  )}
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="text-xs font-semibold text-ink">
                      {String(s.collected_data_json?.full_name || "Guest Candidate")}
                    </span>
                    <div className="flex items-center gap-1">
                      <Badge variant="neutral">{s.channel.toUpperCase()}</Badge>
                      <Badge variant="primary">{s.language.toUpperCase()}</Badge>
                    </div>
                  </div>
                  <p className="mt-1 truncate text-[11px] text-ink-secondary">
                    {s.job_title || "General Career Chat"} · State: <code>{s.state}</code>
                  </p>
                  {s.handoff_requested && (
                    <p className="mt-1 text-[11px] font-medium text-primary-deep">
                      {s.handoff_resolved ? "Handoff Resolved" : "Pending Recruiter Handoff"}
                    </p>
                  )}
                </button>
              ))
            )}
          </CardContent>
        </Card>

        <Card className="min-w-0 lg:col-span-7">
          <CardHeader>
            <CardTitle>Session Transcript &amp; Intake Details</CardTitle>
            <CardDescription>
              {selectedSession
                ? `Session ${selectedSession.id.slice(0, 8)} · ${selectedSession.channel.toUpperCase()} (${selectedSession.language.toUpperCase()})`
                : "Select a chatbot session to inspect conversation and collected fields."}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {selectedSession ? (
              <>
                <div className="grid gap-2 rounded-lg border border-border bg-canvas p-3 text-xs sm:grid-cols-2">
                  <div>
                    <span className="text-ink-muted">Role:</span>{" "}
                    <strong>{String(selectedSession.collected_data_json?.role || "—")}</strong>
                  </div>
                  <div>
                    <span className="text-ink-muted">Education:</span>{" "}
                    <strong>{String(selectedSession.collected_data_json?.education || "—")}</strong>
                  </div>
                  <div>
                    <span className="text-ink-muted">Expected CTC (INR):</span>{" "}
                    <strong>
                      {String(selectedSession.collected_data_json?.expected_salary_inr || "—")}
                    </strong>
                  </div>
                  <div>
                    <span className="text-ink-muted">Notice / Availability:</span>{" "}
                    <strong>
                      {String(selectedSession.collected_data_json?.notice_period_days ?? "—")}d ·{" "}
                      {String(selectedSession.collected_data_json?.availability || "—")}
                    </strong>
                  </div>
                  {selectedSession.preferred_slot_note && (
                    <div className="sm:col-span-2">
                      <span className="text-ink-muted">Preferred Slot:</span>{" "}
                      <strong>{selectedSession.preferred_slot_note}</strong>
                    </div>
                  )}
                </div>

                <div className="max-h-72 space-y-2 overflow-y-auto rounded-lg border border-border bg-canvas/50 p-3">
                  {selectedSession.messages.map((m) => (
                    <div key={m.id} className="rounded-md border border-border bg-surface p-2 text-xs">
                      <div className="flex items-center justify-between text-[11px] text-ink-muted">
                        <span className="font-semibold uppercase text-primary-deep">
                          {m.sender}
                        </span>
                        <span>{m.intent || m.language}</span>
                      </div>
                      <p className="mt-1 text-ink">{m.text}</p>
                    </div>
                  ))}
                </div>

                {canUpdate && (
                  <form onSubmit={(e) => void handleReplySubmit(e)} className="space-y-2.5">
                    <Label htmlFor="recruiter-handoff-reply">Recruiter Reply</Label>
                    <Textarea
                      id="recruiter-handoff-reply"
                      rows={2}
                      value={replyText}
                      onChange={(e) => setReplyText(e.target.value)}
                      placeholder="Reply to candidate (dispatched via session channel & recorded)..."
                      required
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <label className="flex items-center gap-2 text-xs text-ink">
                        <input
                          type="checkbox"
                          checked={resolveHandoff}
                          onChange={(e) => setResolveHandoff(e.target.checked)}
                          className="h-4 w-4 accent-primary"
                        />
                        <span>Mark recruiter handoff resolved</span>
                      </label>
                      <Button type="submit" size="sm" disabled={sendingReply}>
                        {sendingReply ? "Sending..." : "Send Reply"}
                      </Button>
                    </div>
                  </form>
                )}
              </>
            ) : (
              <p className="text-xs text-ink-muted">No session selected.</p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* WhatsApp Dispatch + Redacted Logs */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {canUpdate && (
          <Card className="min-w-0 lg:col-span-5">
            <CardHeader>
              <CardTitle>Dispatch Localized WhatsApp</CardTitle>
              <CardDescription>
                Send an EN/TA/HI WhatsApp update through WhatsAppCloudAdapter.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <form onSubmit={(e) => void handleWhatsAppSend(e)} className="space-y-3 text-xs">
                <div className="space-y-1">
                  <Label htmlFor="wa-phone">Recipient Indian Mobile (+91)</Label>
                  <Input
                    id="wa-phone"
                    required
                    value={waPhone}
                    onChange={(e) => setWaPhone(e.target.value)}
                    placeholder="9000012345"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="space-y-1">
                    <Label htmlFor="wa-lang">Language</Label>
                    <select
                      id="wa-lang"
                      value={waLanguage}
                      onChange={(e) => setWaLanguage(e.target.value as ChatbotLanguageValue)}
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                    >
                      <option value="en">English (en)</option>
                      <option value="ta">Tamil (ta)</option>
                      <option value="hi">Hindi (hi)</option>
                    </select>
                  </div>
                  <div className="space-y-1">
                    <Label htmlFor="wa-tpl">Localized Template</Label>
                    <select
                      id="wa-tpl"
                      value={waTemplate}
                      onChange={(e) => setWaTemplate(e.target.value)}
                      className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-xs text-ink"
                    >
                      <option value="greeting">Welcome Greeting</option>
                      <option value="handoff_done">Recruiter Follow-up</option>
                      <option value="status_need_verify">Verify Identity Prompt</option>
                    </select>
                  </div>
                </div>
                <div className="space-y-1">
                  <Label htmlFor="wa-body">Custom Body (Optional override)</Label>
                  <Textarea
                    id="wa-body"
                    rows={2}
                    value={waBody}
                    onChange={(e) => setWaBody(e.target.value)}
                    placeholder="Leave blank to use localized template body..."
                  />
                </div>
                <Button type="submit" size="sm" disabled={sendingWa} className="w-full">
                  {sendingWa ? "Dispatching..." : "Send WhatsApp Message"}
                </Button>
              </form>
            </CardContent>
          </Card>
        )}

        <Card className={cn("min-w-0", canUpdate ? "lg:col-span-7" : "lg:col-span-12")}>
          <CardHeader>
            <CardTitle>Redacted Messaging Dispatch Log</CardTitle>
            <CardDescription>
              Honest adapter execution ledger (recipients masked; OTPs never stored).
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border text-ink-muted">
                    <th className="py-2 pr-3">Channel</th>
                    <th className="py-2 pr-3">Recipient</th>
                    <th className="py-2 pr-3">Template</th>
                    <th className="py-2 pr-3">Mode</th>
                    <th className="py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {dispatchLogs.slice(0, 15).map((log) => (
                    <tr key={log.id} className="border-b border-border/60">
                      <td className="py-2 pr-3 font-medium">{log.channel}</td>
                      <td className="py-2 pr-3 font-mono">{log.recipient_masked}</td>
                      <td className="py-2 pr-3">{log.template_code || "—"}</td>
                      <td className="py-2 pr-3">
                        <Badge variant="neutral">{log.mode}</Badge>
                      </td>
                      <td className="py-2">
                        <Badge variant={log.status === "sent" ? "success" : "primary"}>
                          {log.status}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                  {dispatchLogs.length === 0 && (
                    <tr>
                      <td colSpan={5} className="py-4 text-center text-ink-muted">
                        No dispatch records yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
