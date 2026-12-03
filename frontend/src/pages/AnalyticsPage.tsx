import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { BlurFade } from "@/components/magicui/blur-fade";
import { NumberTicker } from "@/components/magicui/number-ticker";
import { SupersetEmbedCard } from "@/components/SupersetEmbedCard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  createRecruitmentCostApi,
  exportAnalyticsReportApi,
  fetchAnalyticsDashboardApi,
  fetchJobsApi,
  fetchJobSourcesApi,
  fetchRecruitmentCostsApi,
  fetchSupersetEmbedApi,
  fetchUsersApi,
  reconcileAnalyticsApi,
  triggerDailyManagementSummaryApi,
  type AnalyticsDashboardResponse,
  type AnalyticsFilterParams,
  type AnalyticsReconcileResponse,
  type CostCategory,
  type JobRecord,
  type JobSourceRecord,
  type RecruitmentCostRecord,
  type SupersetEmbedResponse,
  type TenantUserRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { triggerBlobDownload } from "@/lib/utils";

const COST_CATEGORY_OPTIONS: { value: CostCategory; label: string }[] = [
  { value: "job_board", label: "Job Portal / Ads Spend" },
  { value: "agency_fee", label: "Staffing / Agency Fee" },
  { value: "interviewer_cost", label: "Recruiter & Panel Effort" },
  { value: "assessment_infra", label: "Assessment & Proctoring Infra" },
  { value: "event", label: "Hiring Event / Campus Drive" },
  { value: "other", label: "Other Hiring Expense" },
];

function formatCurrencyInr(value: number | null | undefined): string {
  if (value === null || value === undefined) return "N/A";
  return `INR ${new Intl.NumberFormat("en-IN").format(Math.round(value))}`;
}

export function AnalyticsPage() {
  const { hasPermission } = useAuth();
  const canExport = hasPermission("dashboards.export");
  const canCreateCost =
    hasPermission("users_roles_settings.update") || hasPermission("offers.create");
  const canTriggerDigest =
    hasPermission("users_roles_settings.update") || hasPermission("offers.approve");
  const canReadUsers = hasPermission("users_roles_settings.read");

  const [dashboard, setDashboard] = useState<AnalyticsDashboardResponse | null>(null);
  const [supersetEmbed, setSupersetEmbed] = useState<SupersetEmbedResponse | null>(null);
  const [costs, setCosts] = useState<RecruitmentCostRecord[]>([]);
  const [reconciliation, setReconciliation] = useState<AnalyticsReconcileResponse | null>(null);
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [sources, setSources] = useState<JobSourceRecord[]>([]);
  const [recruiters, setRecruiters] = useState<TenantUserRecord[]>([]);

  // Filter form state
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [jobId, setJobId] = useState("");
  const [recruiterId, setRecruiterId] = useState("");
  const [clientId, setClientId] = useState("");
  const [sourceCode, setSourceCode] = useState("");

  // Cost entry form state
  const [costJobId, setCostJobId] = useState("");
  const [costSourceCode, setCostSourceCode] = useState("");
  const [costCategory, setCostCategory] = useState<CostCategory>("job_board");
  const [costDescription, setCostDescription] = useState("");
  const [costAmountInr, setCostAmountInr] = useState("");
  const [costIncurredOn, setCostIncurredOn] = useState("");

  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const activeFilters = useMemo<AnalyticsFilterParams>(() => {
    const params: AnalyticsFilterParams = {};
    if (dateFrom) params.date_from = dateFrom;
    if (dateTo) params.date_to = dateTo;
    if (jobId) params.job_id = jobId;
    if (recruiterId) params.recruiter_id = recruiterId;
    if (clientId) params.client_id = clientId;
    if (sourceCode) params.source_code = sourceCode;
    return params;
  }, [dateFrom, dateTo, jobId, recruiterId, clientId, sourceCode]);

  const loadAnalytics = useCallback(async (filters: AnalyticsFilterParams) => {
    setLoading(true);
    setError(null);
    try {
      const [dashData, costData] = await Promise.all([
        fetchAnalyticsDashboardApi(filters),
        fetchRecruitmentCostsApi().catch(() => [] as RecruitmentCostRecord[]),
      ]);
      setDashboard(dashData);
      setCosts(costData);
    } catch {
      setError("Failed to load live analytics dashboard.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAnalytics({});
    void fetchSupersetEmbedApi()
      .then((embedData) => setSupersetEmbed(embedData))
      .catch(() => setSupersetEmbed(null));
    void Promise.all([
      fetchJobsApi().catch(() => [] as JobRecord[]),
      fetchJobSourcesApi().catch(() => [] as JobSourceRecord[]),
      canReadUsers
        ? fetchUsersApi().catch(() => [] as TenantUserRecord[])
        : Promise.resolve([] as TenantUserRecord[]),
    ]).then(([jobRows, sourceRows, userRows]) => {
      setJobs(jobRows);
      setSources(sourceRows);
      setRecruiters(userRows.filter((u) => u.portal_type === "staff"));
    });
  }, [canReadUsers, loadAnalytics]);

  // Brief Sec 7.2: automatic 5-minute (300s) live refresh cadence.
  useEffect(() => {
    const intervalMs = Math.max(60, supersetEmbed?.refresh_interval_seconds || 300) * 1000;
    const timer = window.setInterval(() => {
      void loadAnalytics(activeFilters);
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [activeFilters, loadAnalytics, supersetEmbed?.refresh_interval_seconds]);

  const handleApplyFilters = (e: FormEvent) => {
    e.preventDefault();
    void loadAnalytics(activeFilters);
  };

  const handleClearFilters = () => {
    setDateFrom("");
    setDateTo("");
    setJobId("");
    setRecruiterId("");
    setClientId("");
    setSourceCode("");
    void loadAnalytics({});
  };

  const handleReconcile = async () => {
    setBusyAction("reconcile");
    setError(null);
    setNotice(null);
    try {
      const res = await reconcileAnalyticsApi(activeFilters);
      setReconciliation(res);
      setNotice(
        res.is_reconciled
          ? "SQL reconciliation passed: every KPI matches source database queries."
          : "Reconciliation completed with discrepancies flagged below."
      );
    } catch {
      setError("Unable to run SQL reconciliation check.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleExport = async (exportFormat: "xlsx" | "pdf") => {
    setBusyAction(`export-${exportFormat}`);
    setError(null);
    try {
      const blob = await exportAnalyticsReportApi(exportFormat, activeFilters);
      triggerBlobDownload(blob, `hiring-analytics.${exportFormat}`);
      setNotice(`Downloaded analytics report as ${exportFormat.toUpperCase()}.`);
    } catch {
      setError(`Failed to export ${exportFormat.toUpperCase()} analytics report.`);
    } finally {
      setBusyAction(null);
    }
  };

  const handleTriggerDigest = async () => {
    setBusyAction("digest");
    setError(null);
    setNotice(null);
    try {
      const res = await triggerDailyManagementSummaryApi();
      setNotice(
        `Daily Management KPI digest queued/dispatched to ${res.sent_count} recipient(s) for ${res.date}.`
      );
    } catch {
      setError("Failed to trigger Daily Management summary.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleAddCost = async (e: FormEvent) => {
    e.preventDefault();
    const parsedAmount = Number.parseInt(costAmountInr, 10);
    if (!costDescription.trim() || !Number.isFinite(parsedAmount) || parsedAmount <= 0) {
      setError("Provide a clear expense description and a positive INR amount.");
      return;
    }
    setBusyAction("cost");
    setError(null);
    setNotice(null);
    try {
      await createRecruitmentCostApi({
        job_id: costJobId || null,
        source_code: costSourceCode || "",
        category: costCategory,
        description: costDescription.trim(),
        amount_inr: parsedAmount,
        incurred_on: costIncurredOn || undefined,
      });
      setCostDescription("");
      setCostAmountInr("");
      setCostIncurredOn("");
      setNotice("Recorded recruitment expense and updated Cost-per-Hire.");
      await loadAnalytics(activeFilters);
    } catch {
      setError("Failed to record recruitment expense.");
    } finally {
      setBusyAction(null);
    }
  };

  const roundScoreData = useMemo(() => {
    if (!dashboard) return [];
    const avg = dashboard.avg_scores_per_round;
    return [
      { round: "Screening", score: avg.screening_avg ?? 0 },
      { round: "Aptitude", score: avg.aptitude_avg ?? 0 },
      { round: "Round 1 AI", score: avg.round1_avg ?? 0 },
      { round: "Round 2", score: avg.round2_avg ?? 0 },
      { round: "Hire Conf.", score: avg.hire_confidence_avg ?? 0 },
    ];
  }, [dashboard]);

  const jobOptions = useMemo(() => {
    if (dashboard?.filter_options?.jobs && dashboard.filter_options.jobs.length > 0) {
      return dashboard.filter_options.jobs;
    }
    return jobs.map((j) => ({ id: j.id, title: j.title }));
  }, [dashboard, jobs]);

  const recruiterOptions = useMemo(() => {
    if (dashboard?.filter_options?.recruiters && dashboard.filter_options.recruiters.length > 0) {
      return dashboard.filter_options.recruiters.map((r) => ({ id: r.id, label: r.name }));
    }
    if (recruiters.length > 0) {
      return recruiters.map((u) => ({ id: u.id, label: u.full_name }));
    }
    return (dashboard?.recruiter_performance || [])
      .filter((r) => Boolean(r.recruiter_id))
      .map((r) => ({ id: r.recruiter_id as string, label: r.recruiter_name }));
  }, [dashboard, recruiters]);

  const clientOptions = useMemo(() => {
    return dashboard?.filter_options?.clients || [];
  }, [dashboard]);

  const sourceOptions = useMemo(() => {
    if (dashboard?.filter_options?.sources && dashboard.filter_options.sources.length > 0) {
      return dashboard.filter_options.sources;
    }
    return sources.map((s) => ({ code: s.code, name: s.name }));
  }, [dashboard, sources]);

  return (
    <div className="space-y-6">
      <section className="flex flex-col justify-between gap-4 rounded-xl border border-primary-border bg-surface p-5 shadow-card sm:flex-row sm:items-center">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-bold text-ink">Analytics, KPIs &amp; Cost Reports</h1>
            {dashboard && (
              <Badge variant="primary">Scope: {dashboard.scope}</Badge>
            )}
          </div>
          <p className="mt-1 text-xs text-ink-secondary">
            Live stage-wise funnel, round scores, Time-to-Hire forecast, Cost-per-Hire ledger &amp;
            SQL reconciliation for {dashboard?.company_name || "your workspace"}.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={busyAction !== null}
            onClick={() => void handleReconcile()}
          >
            {busyAction === "reconcile" ? "Reconciling..." : "Run SQL Reconciliation"}
          </Button>
          {canExport && (
            <>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busyAction !== null}
                onClick={() => void handleExport("xlsx")}
              >
                {busyAction === "export-xlsx" ? "Exporting..." : "Export Excel (.xlsx)"}
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busyAction !== null}
                onClick={() => void handleExport("pdf")}
              >
                {busyAction === "export-pdf" ? "Exporting..." : "Export PDF (.pdf)"}
              </Button>
            </>
          )}
          {canTriggerDigest && (
            <Button
              type="button"
              size="sm"
              disabled={busyAction !== null}
              onClick={() => void handleTriggerDigest()}
            >
              {busyAction === "digest" ? "Sending..." : "Send Daily Management Summary"}
            </Button>
          )}
        </div>
      </section>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-danger"
        >
          {error}
        </div>
      )}
      {notice && (
        <div
          role="status"
          className="rounded-lg border border-primary-border bg-primary-pale p-3 text-xs text-primary-deep"
        >
          {notice}
        </div>
      )}

      {/* Filter Bar */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-base">Report Filters</CardTitle>
          <CardDescription>
            Filter KPIs, charts, exports, and SQL reconciliation by date window, job, recruiter,
            client, or application source.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form
            onSubmit={handleApplyFilters}
            className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4"
          >
            <div className="space-y-1">
              <Label htmlFor="filter-date-from">Date From</Label>
              <Input
                id="filter-date-from"
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="filter-date-to">Date To</Label>
              <Input
                id="filter-date-to"
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="filter-job">Job Requisition</Label>
              <select
                id="filter-job"
                value={jobId}
                onChange={(e) => setJobId(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
              >
                <option value="">All Jobs</option>
                {jobOptions.map((job) => (
                  <option key={job.id} value={job.id}>
                    {job.title}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="filter-recruiter">Recruiter</Label>
              <select
                id="filter-recruiter"
                value={recruiterId}
                onChange={(e) => setRecruiterId(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
              >
                <option value="">All Recruiters</option>
                {recruiterOptions.map((rec) => (
                  <option key={rec.id} value={rec.id}>
                    {rec.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="filter-client">Agency Client</Label>
              <select
                id="filter-client"
                value={clientId}
                onChange={(e) => setClientId(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
              >
                <option value="">All Clients</option>
                {clientOptions.map((cli) => (
                  <option key={cli.id} value={cli.id}>
                    {cli.name}
                  </option>
                ))}
              </select>
            </div>
            <div className="space-y-1">
              <Label htmlFor="filter-source">Source Channel</Label>
              <select
                id="filter-source"
                value={sourceCode}
                onChange={(e) => setSourceCode(e.target.value)}
                className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
              >
                <option value="">All Sources</option>
                {sourceOptions.map((src) => (
                  <option key={src.code} value={src.code}>
                    {src.name} ({src.code})
                  </option>
                ))}
              </select>
            </div>
            <div className="flex items-end gap-2 sm:col-span-2">
              <Button type="submit" size="sm" className="flex-1">
                Apply Filters
              </Button>
              <Button type="button" variant="outline" size="sm" onClick={handleClearFilters}>
                Clear
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {loading && !dashboard ? (
        <Card>
          <CardContent className="p-6 text-sm text-ink-muted">
            Computing live KPIs from PostgreSQL...
          </CardContent>
        </Card>
      ) : (
        dashboard && (
          <>
            <SupersetEmbedCard
              embed={supersetEmbed}
              refreshing={loading}
              onRefresh={() => void loadAnalytics(activeFilters)}
            />
            {/* KPI Summary Cards */}
            <BlurFade delay={0.03}>
              <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Open Jobs</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker value={dashboard.kpis.open_jobs} />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Applications Today: <strong>{dashboard.kpis.applications_today}</strong> · This
                    Week: <strong>{dashboard.kpis.applications_this_week}</strong>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Shortlist Rate</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker
                        value={dashboard.kpis.shortlist_rate_pct}
                        decimals={1}
                        suffix="%"
                      />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    <strong>{dashboard.kpis.shortlisted_count}</strong> shortlisted across{" "}
                    <strong>{dashboard.kpis.total_applications}</strong> applications
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Aptitude Pass Rate</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker
                        value={dashboard.kpis.aptitude_pass_rate_pct}
                        decimals={1}
                        suffix="%"
                      />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Completed attempts: <strong>{dashboard.kpis.aptitude_completed_count}</strong>{" "}
                    · Integrity review pending:{" "}
                    <strong>{dashboard.kpis.integrity_flags_pending_review}</strong>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Interviews Today</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker value={dashboard.kpis.interviews_today} />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Drop-off risk candidates:{" "}
                    <strong>{dashboard.time_to_hire.dropoff_risk_count}</strong>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Offers Sent / Accepted</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker value={dashboard.offers.sent_total} /> /{" "}
                      <NumberTicker value={dashboard.offers.accepted} />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Declined: <strong>{dashboard.offers.declined}</strong> · Expired:{" "}
                    <strong>{dashboard.offers.expired}</strong> · Pending approval:{" "}
                    <strong>{dashboard.offers.pending_approval}</strong>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Joined vs Not Joined</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      <NumberTicker value={dashboard.joinings.joined} /> /{" "}
                      <NumberTicker value={dashboard.joinings.not_joined} />
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Pending joinings: <strong>{dashboard.joinings.pending}</strong>
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Avg Time-to-Hire</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {dashboard.time_to_hire.avg_days !== null ? (
                        <NumberTicker
                          value={dashboard.time_to_hire.avg_days}
                          decimals={1}
                          suffix=" d"
                        />
                      ) : (
                        "N/A"
                      )}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Forecast:{" "}
                    <strong>
                      {dashboard.time_to_hire.forecast_days !== null
                        ? `${dashboard.time_to_hire.forecast_days}d`
                        : "N/A"}
                    </strong>{" "}
                    · Range: {dashboard.time_to_hire.min_days ?? "-"} to{" "}
                    {dashboard.time_to_hire.max_days ?? "-"}d
                  </CardContent>
                </Card>

                <Card>
                  <CardHeader className="pb-2">
                    <CardDescription>Cost-per-Hire (INR)</CardDescription>
                    <CardTitle className="text-2xl text-primary">
                      {dashboard.cost_per_hire.cost_per_hire_inr !== null ? (
                        <NumberTicker
                          value={dashboard.cost_per_hire.cost_per_hire_inr}
                          prefix="INR "
                        />
                      ) : (
                        "N/A"
                      )}
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="text-xs text-ink-secondary">
                    Combined:{" "}
                    <strong>{formatCurrencyInr(dashboard.cost_per_hire.combined_cost_inr)}</strong>{" "}
                    / {dashboard.cost_per_hire.joined_count} joined
                  </CardContent>
                </Card>
              </section>
            </BlurFade>

            {/* Charts */}
            <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Card className="min-w-0">
                <CardHeader>
                  <CardTitle className="text-base">Live Stage-Wise Hiring Funnel</CardTitle>
                  <CardDescription>
                    Cumulative pipeline progression from Applied through Joined.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="h-64 w-full min-w-0">
                    <ResponsiveContainer width="100%" height={256}>
                      <BarChart
                        data={dashboard.funnel}
                        margin={{ top: 8, right: 12, left: -12, bottom: 32 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis
                          dataKey="label"
                          tick={{ fontSize: 10, fill: "#475569" }}
                          interval={0}
                          angle={-25}
                          textAnchor="end"
                          height={64}
                        />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#475569" }} />
                        <Tooltip />
                        <Bar dataKey="count" name="Candidates" fill="#2563EB" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                    {dashboard.side_statuses.map((side) => (
                      <Badge key={side.stage} variant="neutral">
                        {side.label}: {side.count}
                      </Badge>
                    ))}
                  </div>
                </CardContent>
              </Card>

              <Card className="min-w-0">
                <CardHeader>
                  <CardTitle className="text-base">Average Score per Round (%)</CardTitle>
                  <CardDescription>
                    Mean candidate assessment and Hire Confidence scores across stages.
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="h-64 w-full min-w-0">
                    <ResponsiveContainer width="100%" height={256}>
                      <BarChart
                        data={roundScoreData}
                        margin={{ top: 8, right: 12, left: -12, bottom: 12 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                        <XAxis dataKey="round" tick={{ fontSize: 11, fill: "#475569" }} />
                        <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#475569" }} />
                        <Tooltip />
                        <Bar dataKey="score" name="Average %" fill="#1D4ED8" radius={[4, 4, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <div className="grid grid-cols-2 gap-2 border-t border-border pt-3 text-xs sm:grid-cols-3">
                    <span>
                      Screening:{" "}
                      <strong>{dashboard.avg_scores_per_round.screening_avg ?? "N/A"}%</strong>
                    </span>
                    <span>
                      Aptitude:{" "}
                      <strong>{dashboard.avg_scores_per_round.aptitude_avg ?? "N/A"}%</strong>
                    </span>
                    <span>
                      Round 1:{" "}
                      <strong>{dashboard.avg_scores_per_round.round1_avg ?? "N/A"}%</strong>
                    </span>
                    <span>
                      Round 2:{" "}
                      <strong>{dashboard.avg_scores_per_round.round2_avg ?? "N/A"}%</strong>
                    </span>
                    <span>
                      Hire Confidence:{" "}
                      <strong>
                        {dashboard.avg_scores_per_round.hire_confidence_avg ?? "N/A"}%
                      </strong>
                    </span>
                  </div>
                </CardContent>
              </Card>
            </section>

            {/* SQL Reconciliation Result Panel */}
            {reconciliation && (
              <Card className="border-primary-border">
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <CardTitle className="text-base">
                        Independent SQL Reconciliation Verification
                      </CardTitle>
                      <CardDescription>
                        Vendor: <code>{reconciliation.database_vendor}</code> · Checked at{" "}
                        {new Date(reconciliation.checked_at).toLocaleString()}
                      </CardDescription>
                    </div>
                    <Badge variant={reconciliation.is_reconciled ? "success" : "danger"}>
                      {reconciliation.is_reconciled ? "Reconciled (100% Match)" : "Mismatch Detected"}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-ink-secondary">
                        <th className="py-2 pr-3 font-semibold">Metric</th>
                        <th className="py-2 pr-3 font-semibold">Dashboard Value</th>
                        <th className="py-2 pr-3 font-semibold">Direct SQL Value</th>
                        <th className="py-2 font-semibold">Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {reconciliation.checks.map((chk) => (
                        <tr key={chk.metric} className="border-b border-border last:border-0">
                          <td className="py-2 pr-3 font-medium text-ink">{chk.metric}</td>
                          <td className="py-2 pr-3">{chk.dashboard_value}</td>
                          <td className="py-2 pr-3">{chk.source_value}</td>
                          <td className="py-2">
                            <Badge variant={chk.matched ? "success" : "danger"}>
                              {chk.matched ? "Matched" : "Mismatch"}
                            </Badge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </CardContent>
              </Card>
            )}

            {/* Top Sources & Recruiter Performance */}
            <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
              <Card className="min-w-0">
                <CardHeader>
                  <CardTitle className="text-base">Top Candidate Sources</CardTitle>
                  <CardDescription>
                    Volume, shortlist yield, joinings, and conversion percentage by source channel.
                  </CardDescription>
                </CardHeader>
                <CardContent className="overflow-x-auto">
                  {dashboard.top_sources.length === 0 ? (
                    <p className="text-xs text-ink-muted">No source metrics match current filters.</p>
                  ) : (
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border text-ink-secondary">
                          <th className="py-2 pr-3 font-semibold">Source</th>
                          <th className="py-2 pr-3 font-semibold">Applications</th>
                          <th className="py-2 pr-3 font-semibold">Shortlisted</th>
                          <th className="py-2 pr-3 font-semibold">Joined</th>
                          <th className="py-2 font-semibold">Conv %</th>
                        </tr>
                      </thead>
                      <tbody>
                        {dashboard.top_sources.map((src) => (
                          <tr
                            key={src.source_code}
                            className="border-b border-border last:border-0"
                          >
                            <td className="py-2 pr-3 font-medium text-ink">
                              {src.source_name}{" "}
                              <span className="text-ink-muted">({src.source_code})</span>
                            </td>
                            <td className="py-2 pr-3">{src.applications}</td>
                            <td className="py-2 pr-3">{src.shortlisted}</td>
                            <td className="py-2 pr-3">{src.joined}</td>
                            <td className="py-2 font-medium text-primary">
                              {src.conversion_rate_pct}%
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </CardContent>
              </Card>

              <Card className="min-w-0">
                <CardHeader>
                  <CardTitle className="text-base">Recruiter Performance</CardTitle>
                  <CardDescription>
                    Owned open jobs, applications handled, shortlists, offers sent, and joinings.
                  </CardDescription>
                </CardHeader>
                <CardContent className="overflow-x-auto">
                  {dashboard.recruiter_performance.length === 0 ? (
                    <p className="text-xs text-ink-muted">No recruiter metrics in current scope.</p>
                  ) : (
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border text-ink-secondary">
                          <th className="py-2 pr-3 font-semibold">Recruiter</th>
                          <th className="py-2 pr-3 font-semibold">Open Jobs</th>
                          <th className="py-2 pr-3 font-semibold">Apps</th>
                          <th className="py-2 pr-3 font-semibold">Shortlisted</th>
                          <th className="py-2 pr-3 font-semibold">Offers</th>
                          <th className="py-2 font-semibold">Joined</th>
                        </tr>
                      </thead>
                      <tbody>
                        {dashboard.recruiter_performance.map((row) => (
                          <tr
                            key={row.recruiter_id || row.recruiter_name}
                            className="border-b border-border last:border-0"
                          >
                            <td className="py-2 pr-3 font-medium text-ink">{row.recruiter_name}</td>
                            <td className="py-2 pr-3">{row.open_jobs}</td>
                            <td className="py-2 pr-3">{row.applications_handled}</td>
                            <td className="py-2 pr-3">{row.shortlisted}</td>
                            <td className="py-2 pr-3">{row.offers_sent}</td>
                            <td className="py-2 font-semibold text-primary">{row.joined}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </CardContent>
              </Card>
            </section>

            {/* Recruitment Cost Ledger & Expense Form */}
            <Card>
              <CardHeader>
                <CardTitle className="text-base">
                  Cost-per-Hire Breakdown &amp; Recruitment Expense Ledger
                </CardTitle>
                <CardDescription>
                  Formula: {dashboard.cost_per_hire.formula} · Direct Ledger:{" "}
                  {formatCurrencyInr(dashboard.cost_per_hire.ledger_cost_inr)} + Source Spend:{" "}
                  {formatCurrencyInr(dashboard.cost_per_hire.source_cost_inr)} + AI Usage:{" "}
                  {formatCurrencyInr(dashboard.cost_per_hire.total_ai_cost_inr)}
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                {canCreateCost && (
                  <form
                    onSubmit={(e) => void handleAddCost(e)}
                    className="grid grid-cols-1 gap-3 rounded-lg border border-primary-border bg-primary-pale/40 p-4 sm:grid-cols-2 lg:grid-cols-6"
                  >
                    <div className="space-y-1">
                      <Label htmlFor="cost-category">Category</Label>
                      <select
                        id="cost-category"
                        value={costCategory}
                        onChange={(e) => setCostCategory(e.target.value as CostCategory)}
                        className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
                      >
                        {COST_CATEGORY_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="space-y-1 sm:col-span-2">
                      <Label htmlFor="cost-description">Expense Description</Label>
                      <Input
                        id="cost-description"
                        placeholder="e.g. LinkedIn Sponsored Job Slot"
                        value={costDescription}
                        onChange={(e) => setCostDescription(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="cost-amount">Amount (INR)</Label>
                      <Input
                        id="cost-amount"
                        type="number"
                        min={1}
                        placeholder="12000"
                        value={costAmountInr}
                        onChange={(e) => setCostAmountInr(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="cost-job">Job (Optional)</Label>
                      <select
                        id="cost-job"
                        value={costJobId}
                        onChange={(e) => setCostJobId(e.target.value)}
                        className="h-9 w-full rounded-md border border-border bg-surface px-2.5 text-sm text-ink focus:border-primary focus:outline-none focus:ring-2 focus:ring-primary-border"
                      >
                        <option value="">Company-Wide</option>
                        {jobs.map((job) => (
                          <option key={job.id} value={job.id}>
                            {job.title}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="flex items-end">
                      <Button
                        type="submit"
                        size="sm"
                        className="w-full"
                        disabled={busyAction !== null}
                      >
                        {busyAction === "cost" ? "Saving..." : "Add Expense"}
                      </Button>
                    </div>
                    <div className="space-y-1 sm:col-span-2">
                      <Label htmlFor="cost-source">Source Code (Optional)</Label>
                      <Input
                        id="cost-source"
                        placeholder="e.g. linkedin / naukri"
                        value={costSourceCode}
                        onChange={(e) => setCostSourceCode(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1 sm:col-span-2">
                      <Label htmlFor="cost-date">Incurred On (Optional)</Label>
                      <Input
                        id="cost-date"
                        type="date"
                        value={costIncurredOn}
                        onChange={(e) => setCostIncurredOn(e.target.value)}
                      />
                    </div>
                  </form>
                )}

                <div className="overflow-x-auto">
                  {costs.length === 0 ? (
                    <p className="text-xs text-ink-muted">No recruitment expenses recorded yet.</p>
                  ) : (
                    <table className="w-full text-left text-xs">
                      <thead>
                        <tr className="border-b border-border text-ink-secondary">
                          <th className="py-2 pr-3 font-semibold">Date</th>
                          <th className="py-2 pr-3 font-semibold">Category</th>
                          <th className="py-2 pr-3 font-semibold">Description</th>
                          <th className="py-2 pr-3 font-semibold">Job / Source</th>
                          <th className="py-2 pr-3 font-semibold">Amount (INR)</th>
                          <th className="py-2 font-semibold">Recorded By</th>
                        </tr>
                      </thead>
                      <tbody>
                        {costs.map((entry) => (
                          <tr key={entry.id} className="border-b border-border last:border-0">
                            <td className="py-2 pr-3 whitespace-nowrap">{entry.incurred_on}</td>
                            <td className="py-2 pr-3">
                              <Badge variant="neutral">{entry.category}</Badge>
                            </td>
                            <td className="py-2 pr-3 font-medium text-ink">{entry.description}</td>
                            <td className="py-2 pr-3 text-ink-secondary">
                              {entry.job_title || entry.source_code || "Company-wide"}
                            </td>
                            <td className="py-2 pr-3 font-semibold text-primary">
                              {formatCurrencyInr(entry.amount_inr)}
                            </td>
                            <td className="py-2 text-ink-secondary">
                              {entry.recorded_by_name || "System"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </div>
              </CardContent>
            </Card>
          </>
        )
      )}
    </div>
  );
}
