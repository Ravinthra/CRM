import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { BlurFade } from "@/components/magicui/blur-fade";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  createInterviewerAvailabilityApi,
  fetchCompanyApplicationsApi,
  fetchInterviewerAvailabilityApi,
  fetchInterviewsApi,
  fetchJobsApi,
  fetchUsersApi,
  markInterviewNoShowApi,
  scheduleInterviewApi,
  type ApplicationRecord,
  type CalendarProviderValue,
  type InterviewerAvailabilityRecord,
  type InterviewStaffRecord,
  type InterviewStatusValue,
  type JobRecord,
  type TenantUserRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

const STATUS_BADGE: Record<
  InterviewStatusValue,
  "neutral" | "primary" | "warning" | "success" | "danger"
> = {
  pending_slot: "warning",
  scheduled: "primary",
  rescheduled: "primary",
  in_progress: "warning",
  completed: "success",
  no_show_retry: "warning",
  no_show: "danger",
  cancelled: "neutral",
};

export function InterviewsPage() {
  const { hasPermission } = useAuth();
  const canSchedule = hasPermission("interviews.create");
  const canUpdate = hasPermission("interviews.update");
  const canReadUsers = hasPermission("users_roles_settings.read");

  const [activeTab, setActiveTab] = useState<"schedule" | "availability">("schedule");
  const [statusFilter, setStatusFilter] = useState<string>("all");

  const [interviews, setInterviews] = useState<InterviewStaffRecord[]>([]);
  const [slots, setSlots] = useState<InterviewerAvailabilityRecord[]>([]);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [staffUsers, setStaffUsers] = useState<TenantUserRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Schedule Round 1 form
  const [selectedAppId, setSelectedAppId] = useState("");
  const [interviewTitle, setInterviewTitle] = useState("");
  const [questionCount, setQuestionCount] = useState("8");
  const [durationMinutes, setDurationMinutes] = useState("25");
  const [calendarProvider, setCalendarProvider] =
    useState<CalendarProviderValue>("microsoft_outlook");
  const [selectedSlotId, setSelectedSlotId] = useState("");
  const [selectedInterviewerId, setSelectedInterviewerId] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Publish Availability Slot form
  const defaultStart = new Date(Date.now() + 86400000);
  defaultStart.setMinutes(0, 0, 0);
  const [slotStartLocal, setSlotStartLocal] = useState(
    new Date(defaultStart.getTime() - defaultStart.getTimezoneOffset() * 60000)
      .toISOString()
      .slice(0, 16)
  );
  const [slotDurationMins, setSlotDurationMins] = useState("30");
  const [slotProvider, setSlotProvider] = useState<CalendarProviderValue>("microsoft_outlook");
  const [slotJobId, setSlotJobId] = useState("");
  const [savingSlot, setSavingSlot] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ivList, slotList, appList, jobList] = await Promise.all([
        fetchInterviewsApi(statusFilter !== "all" ? { status: statusFilter } : undefined),
        fetchInterviewerAvailabilityApi(),
        canSchedule ? fetchCompanyApplicationsApi().catch(() => []) : Promise.resolve([]),
        fetchJobsApi().catch(() => []),
      ]);
      const eligibleApps = appList.filter(
        (a) => !["not_qualified", "rejected", "withdrawn", "no_show"].includes(a.status)
      );
      setInterviews(ivList);
      setSlots(slotList);
      setApplications(eligibleApps);
      setJobs(jobList);
      if (canReadUsers) {
        try {
          const users = await fetchUsersApi();
          setStaffUsers(users);
        } catch {
          setStaffUsers([]);
        }
      }
      if (eligibleApps.length > 0) {
        const preferred =
          eligibleApps.find((a) => a.status === "aptitude_passed" || a.status === "shortlisted") ||
          eligibleApps[0];
        setSelectedAppId((prev) => prev || preferred.id);
      }
    } catch {
      setError("Unable to load interviews and interviewer availability.");
    } finally {
      setLoading(false);
    }
  }, [canSchedule, canReadUsers, statusFilter]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const interviewerOptions = (() => {
    const map = new Map<string, string>();
    for (const u of staffUsers) {
      map.set(u.id, u.full_name);
    }
    for (const s of slots) {
      if (!map.has(s.interviewer_id)) {
        map.set(s.interviewer_id, s.interviewer_name);
      }
    }
    return Array.from(map.entries()).map(([id, name]) => ({ id, name }));
  })();

  const handleSchedule = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedAppId) {
      setError("Select an application before scheduling Round 1.");
      return;
    }
    setSubmitting(true);
    setError(null);
    setNotice(null);
    try {
      const created = await scheduleInterviewApi({
        application_id: selectedAppId,
        title: interviewTitle.trim() || undefined,
        mode: "ai_voice_video",
        question_count: Number(questionCount),
        duration_minutes: Number(durationMinutes),
        calendar_provider: calendarProvider,
        interviewer_id: selectedInterviewerId || null,
        slot_id: selectedSlotId || null,
      });
      setNotice(
        created.status === "scheduled"
          ? `Round 1 scheduled & synced to ${created.calendar_provider} (${created.external_calendar_event_id}).`
          : `Round 1 slot-picker invite sent to ${created.candidate_name}.`
      );
      setInterviewTitle("");
      setSelectedSlotId("");
      await loadData();
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        "Failed to schedule Round 1 interview.";
      setError(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleMarkNoShow = async (interviewId: string) => {
    setError(null);
    setNotice(null);
    try {
      const updated = await markInterviewNoShowApi(
        interviewId,
        "Candidate did not join scheduled Round 1 session."
      );
      setNotice(
        updated.status === "no_show_retry"
          ? `Reminder dispatched + 1 retry slot enabled for ${updated.candidate_name}.`
          : `Interview marked terminal No-show for ${updated.candidate_name}.`
      );
      await loadData();
    } catch {
      setError("Unable to apply No-show rule for this interview.");
    }
  };

  const handleCreateSlot = async (e: FormEvent) => {
    e.preventDefault();
    setSavingSlot(true);
    setError(null);
    setNotice(null);
    try {
      const startDate = new Date(slotStartLocal);
      const mins = Math.max(15, Number(slotDurationMins) || 30);
      const endDate = new Date(startDate.getTime() + mins * 60000);
      await createInterviewerAvailabilityApi({
        start_at: startDate.toISOString(),
        end_at: endDate.toISOString(),
        calendar_provider: slotProvider,
        job_id: slotJobId || null,
      });
      setNotice("Interviewer availability slot published.");
      await loadData();
    } catch {
      setError("Failed to create interviewer availability slot.");
    } finally {
      setSavingSlot(false);
    }
  };

  const openSlots = slots.filter((s) => !s.is_booked);

  return (
    <BlurFade>
      <div className="space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-ink">Scheduling &amp; AI Interviews (Round 1)</h1>
            <p className="text-sm text-ink-secondary">
              Calendar sync (Outlook/Google), 8–12 tailored CV/job questions, explicit recording
              consent, 35/25/20/10/10 scorecards, reschedule-once &amp; no-show workflow.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant={activeTab === "schedule" ? "default" : "outline"}
              size="sm"
              onClick={() => setActiveTab("schedule")}
            >
              <i className="bi bi-calendar2-check" aria-hidden="true" /> Round 1 Queue (
              {interviews.length})
            </Button>
            <Button
              variant={activeTab === "availability" ? "default" : "outline"}
              size="sm"
              onClick={() => setActiveTab("availability")}
            >
              <i className="bi bi-clock" aria-hidden="true" /> Availability Slots ({slots.length})
            </Button>
          </div>
        </div>

        {error && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger">
            {error}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-blue-200 bg-primary-pale p-3 text-xs text-primary">
            {notice}
          </div>
        )}

        {activeTab === "schedule" && (
          <div className="grid gap-6 lg:grid-cols-3">
            {canSchedule && (
              <Card className="lg:col-span-1">
                <CardHeader>
                  <CardTitle className="text-base">Schedule / Invite Round 1</CardTitle>
                  <CardDescription>
                    Book an available calendar slot directly or send a candidate slot-picker invite
                    (20–30 min · 8–12 Qs).
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form className="space-y-3" onSubmit={(e) => void handleSchedule(e)}>
                    <div className="space-y-1">
                      <Label htmlFor="iv-app-select">Candidate Application</Label>
                      <select
                        id="iv-app-select"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={selectedAppId}
                        onChange={(e) => setSelectedAppId(e.target.value)}
                      >
                        <option value="">Select candidate application...</option>
                        {applications.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.candidate_name} ({a.candidate_email}) · {a.job_title} ({a.status})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor="iv-title">Interview Title (Optional)</Label>
                      <Input
                        id="iv-title"
                        value={interviewTitle}
                        onChange={(e) => setInterviewTitle(e.target.value)}
                        placeholder="Round 1 AI Technical Screening"
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-2">
                      <div className="space-y-1">
                        <Label htmlFor="iv-qcount">Questions (8–12)</Label>
                        <Input
                          id="iv-qcount"
                          type="number"
                          min={8}
                          max={12}
                          value={questionCount}
                          onChange={(e) => setQuestionCount(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="iv-dur">Minutes (20–30)</Label>
                        <Input
                          id="iv-dur"
                          type="number"
                          min={20}
                          max={30}
                          value={durationMinutes}
                          onChange={(e) => setDurationMinutes(e.target.value)}
                        />
                      </div>
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor="iv-cal">Calendar &amp; Meeting Adapter</Label>
                      <select
                        id="iv-cal"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={calendarProvider}
                        onChange={(e) =>
                          setCalendarProvider(e.target.value as CalendarProviderValue)
                        }
                      >
                        <option value="microsoft_outlook">Microsoft Outlook (Teams Sync)</option>
                        <option value="google_calendar">Google Calendar (Meet Sync)</option>
                        <option value="internal">Internal CRM Room</option>
                      </select>
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor="iv-slot">Auto-book Slot (Optional)</Label>
                      <select
                        id="iv-slot"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={selectedSlotId}
                        onChange={(e) => setSelectedSlotId(e.target.value)}
                      >
                        <option value="">Let Candidate Choose Slot in Portal</option>
                        {openSlots.map((s) => (
                          <option key={s.id} value={s.id}>
                            {new Date(s.start_at).toLocaleString()} · {s.interviewer_name} (
                            {s.calendar_provider})
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <Label htmlFor="iv-assigned">Assign Interviewer Reviewer (Optional)</Label>
                      <select
                        id="iv-assigned"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={selectedInterviewerId}
                        onChange={(e) => setSelectedInterviewerId(e.target.value)}
                      >
                        <option value="">Default from slot / AI panel</option>
                        {interviewerOptions.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <Button className="w-full" type="submit" disabled={submitting}>
                      {submitting ? "Scheduling..." : "Create Round 1 Invite"}
                    </Button>
                  </form>
                </CardContent>
              </Card>
            )}

            <div className={cn("space-y-4", canSchedule ? "lg:col-span-2" : "lg:col-span-3")}>
              <div className="flex flex-wrap gap-2">
                {[
                  "all",
                  "pending_slot",
                  "scheduled",
                  "rescheduled",
                  "in_progress",
                  "completed",
                  "no_show_retry",
                  "no_show",
                ].map((st) => (
                  <Button
                    key={st}
                    variant={statusFilter === st ? "default" : "outline"}
                    size="sm"
                    onClick={() => setStatusFilter(st)}
                  >
                    {st}
                  </Button>
                ))}
              </div>

              {loading ? (
                <Card>
                  <CardContent className="p-6 text-sm text-ink-secondary">
                    Loading scheduled interviews...
                  </CardContent>
                </Card>
              ) : interviews.length === 0 ? (
                <Card>
                  <CardContent className="p-6 text-sm text-ink-secondary">
                    No Round 1 interviews found in your current scope/filter.
                  </CardContent>
                </Card>
              ) : (
                interviews.map((iv) => (
                  <Card key={iv.id}>
                    <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4">
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-bold text-ink">{iv.candidate_name}</span>
                          <Badge variant={STATUS_BADGE[iv.status]}>{iv.status}</Badge>
                          {iv.scorecard && (
                            <Badge variant={iv.scorecard.passed ? "success" : "danger"}>
                              Score: {iv.scorecard.weighted_total_score}% (
                              {iv.scorecard.passed ? "Pass" : "Fail"})
                            </Badge>
                          )}
                        </div>
                        <p className="text-xs font-medium text-ink-secondary">
                          {iv.title} · {iv.job_title}
                        </p>
                        <p className="text-xs text-ink-muted">
                          Reviewer: {iv.interviewer_name} · {iv.question_count} Qs ·{" "}
                          {iv.duration_minutes}m · Calendar: {iv.calendar_provider} (
                          {iv.calendar_sync_mode})
                        </p>
                        <p className="text-xs text-ink-muted">
                          Slot:{" "}
                          {iv.scheduled_start_at
                            ? new Date(iv.scheduled_start_at).toLocaleString()
                            : "Awaiting candidate selection"}{" "}
                          · Reschedules: {iv.reschedule_count}/1 · No-shows: {iv.no_show_count}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        {canUpdate &&
                          (iv.status === "scheduled" || iv.status === "rescheduled") && (
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => void handleMarkNoShow(iv.id)}
                            >
                              Mark No-show
                            </Button>
                          )}
                        <Button size="sm" asChild>
                          <Link to={`/app/interviews/${iv.id}`}>Scorecard &amp; Transcript</Link>
                        </Button>
                      </div>
                    </CardContent>
                  </Card>
                ))
              )}
            </div>
          </div>
        )}

        {activeTab === "availability" && (
          <div className="grid gap-6 lg:grid-cols-3">
            {canUpdate && (
              <Card className="lg:col-span-1">
                <CardHeader>
                  <CardTitle className="text-base">Publish Availability Slot</CardTitle>
                  <CardDescription>
                    Add open interview windows for candidate self-booking and Outlook/Google sync.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form className="space-y-3" onSubmit={(e) => void handleCreateSlot(e)}>
                    <div className="space-y-1">
                      <Label htmlFor="slot-start">Start Date &amp; Time</Label>
                      <Input
                        id="slot-start"
                        type="datetime-local"
                        value={slotStartLocal}
                        onChange={(e) => setSlotStartLocal(e.target.value)}
                        required
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="slot-dur">Duration (Minutes)</Label>
                      <Input
                        id="slot-dur"
                        type="number"
                        min={15}
                        max={90}
                        value={slotDurationMins}
                        onChange={(e) => setSlotDurationMins(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="slot-cal">Calendar Provider</Label>
                      <select
                        id="slot-cal"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={slotProvider}
                        onChange={(e) => setSlotProvider(e.target.value as CalendarProviderValue)}
                      >
                        <option value="microsoft_outlook">Microsoft Outlook (Graph API)</option>
                        <option value="google_calendar">Google Calendar</option>
                        <option value="internal">Internal CRM Calendar</option>
                      </select>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="slot-job">Restrict to Job (Optional)</Label>
                      <select
                        id="slot-job"
                        className="w-full rounded-md border border-border bg-surface px-3 py-2 text-xs text-ink"
                        value={slotJobId}
                        onChange={(e) => setSlotJobId(e.target.value)}
                      >
                        <option value="">All Company Roles</option>
                        {jobs.map((j) => (
                          <option key={j.id} value={j.id}>
                            {j.title}
                          </option>
                        ))}
                      </select>
                    </div>
                    <Button className="w-full" type="submit" disabled={savingSlot}>
                      {savingSlot ? "Saving Slot..." : "Publish Slot"}
                    </Button>
                  </form>
                </CardContent>
              </Card>
            )}

            <Card className={canUpdate ? "lg:col-span-2" : "lg:col-span-3"}>
              <CardHeader>
                <CardTitle className="text-base">Configured Interview Slots</CardTitle>
                <CardDescription>
                  Open slots can be auto-booked or claimed once by candidates via the Candidate
                  Portal.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                {slots.length === 0 ? (
                  <p className="text-sm text-ink-secondary">No availability slots configured.</p>
                ) : (
                  slots.map((s) => (
                    <div
                      key={s.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-canvas p-3 text-xs"
                    >
                      <div>
                        <p className="font-semibold text-ink">
                          {new Date(s.start_at).toLocaleString()} &ndash;{" "}
                          {new Date(s.end_at).toLocaleTimeString()}
                        </p>
                        <p className="text-ink-secondary">
                          {s.interviewer_name} · {s.job_title} · {s.calendar_provider}
                        </p>
                      </div>
                      <Badge variant={s.is_booked ? "warning" : "success"}>
                        {s.is_booked ? "Booked" : "Available"}
                      </Badge>
                    </div>
                  ))
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </BlurFade>
  );
}
