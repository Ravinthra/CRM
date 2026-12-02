import { MotionConfig } from "motion/react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { ProtectedPortalRoute } from "@/components/PortalGuards";
import { Button } from "@/components/ui/button";
import { StaffLayout } from "@/layouts/StaffLayout";
import { AuthProvider } from "@/lib/auth";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { ApplicationsPage } from "@/pages/ApplicationsPage";
import { AptitudeBuilderPage } from "@/pages/AptitudeBuilderPage";
import { AuditLogsPage } from "@/pages/AuditLogsPage";
import { CandidateAptitudePage } from "@/pages/CandidateAptitudePage";
import { CandidateLoginPage } from "@/pages/CandidateLoginPage";
import { CandidatePortalPage } from "@/pages/CandidatePortalPage";
import { CandidateProfilePage } from "@/pages/CandidateProfilePage";
import { CandidatesPage } from "@/pages/CandidatesPage";
import { CareerJobDetailPage } from "@/pages/CareerJobDetailPage";
import { CareerJobsPage } from "@/pages/CareerJobsPage";
import { ChatbotInboxPage } from "@/pages/ChatbotInboxPage";
import { ClientLoginPage } from "@/pages/ClientLoginPage";
import { ClientPortalPage } from "@/pages/ClientPortalPage";
import { CandidateAssessmentPage } from "@/pages/CandidateAssessmentPage";
import { CandidateInterviewPage } from "@/pages/CandidateInterviewPage";
import { HireConfidenceDecisionPage } from "@/pages/HireConfidenceDecisionPage";
import { HrInterviewsPage } from "@/pages/HrInterviewsPage";
import { InterviewDetailPage } from "@/pages/InterviewDetailPage";
import { InterviewsPage } from "@/pages/InterviewsPage";
import { CandidateOfferPage } from "@/pages/CandidateOfferPage";
import { OffersPage } from "@/pages/OffersPage";
import { OnboardingPage } from "@/pages/OnboardingPage";
import { Round2LibraryPage } from "@/pages/Round2LibraryPage";
import { Round2ReportPage } from "@/pages/Round2ReportPage";
import { JobDetailPage } from "@/pages/JobDetailPage";
import { JobsPage } from "@/pages/JobsPage";
import { PortalHubPage } from "@/pages/PortalHubPage";
import { PrivacyGovernancePage } from "@/pages/PrivacyGovernancePage";
import { ProctoringReviewPage } from "@/pages/ProctoringReviewPage";
import { ReleaseReadinessPage } from "@/pages/ReleaseReadinessPage";
import { RolesPage } from "@/pages/RolesPage";
import { ScreeningBoardPage } from "@/pages/ScreeningBoardPage";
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

            {/* Public Career Pages (Tenant Slug Scoped) */}
            <Route path="/careers/:companySlug" element={<CareerJobsPage />} />
            <Route path="/careers/:companySlug/jobs/:jobSlug" element={<CareerJobDetailPage />} />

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
                path="jobs"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="jobs.read"
                  >
                    <JobsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="jobs/:jobId"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="jobs.read"
                  >
                    <JobDetailPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="jobs/:jobId/screening"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="screening.read"
                  >
                    <ScreeningBoardPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="screening"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="screening.read"
                  >
                    <ScreeningBoardPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="applications"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="candidates.read"
                  >
                    <ApplicationsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="candidates"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="candidates.read"
                  >
                    <CandidatesPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="candidates/:candidateId"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="candidates.read"
                  >
                    <CandidateProfilePage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="chatbot"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="candidates.read"
                  >
                    <ChatbotInboxPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="aptitude"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="aptitude.read"
                  >
                    <AptitudeBuilderPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="proctoring"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="proctoring.read"
                  >
                    <ProctoringReviewPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="interviews"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <InterviewsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="interviews/:interviewId"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <InterviewDetailPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="round2"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <Round2LibraryPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="round2/:attemptId"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <Round2ReportPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="hr-interviews"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <HrInterviewsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="hr-interviews/:applicationId"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="interviews.read"
                  >
                    <HireConfidenceDecisionPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="offers"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission={["offers.read", "offers.create"]}
                  >
                    <OffersPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="onboarding"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="onboarding.read"
                  >
                    <OnboardingPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="analytics"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="dashboards.read"
                  >
                    <AnalyticsPage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="privacy"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="users_roles_settings.read"
                  >
                    <PrivacyGovernancePage />
                  </ProtectedPortalRoute>
                }
              />
              <Route
                path="release-readiness"
                element={
                  <ProtectedPortalRoute
                    allowedPortals={["staff"]}
                    loginPath="/login"
                    requiredPermission="users_roles_settings.read"
                  >
                    <ReleaseReadinessPage />
                  </ProtectedPortalRoute>
                }
              />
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
            <Route
              path="/candidate/aptitude/:attemptId"
              element={
                <ProtectedPortalRoute allowedPortals={["candidate"]} loginPath="/candidate/login">
                  <CandidateAptitudePage />
                </ProtectedPortalRoute>
              }
            />
            <Route
              path="/candidate/interviews/:interviewId"
              element={
                <ProtectedPortalRoute allowedPortals={["candidate"]} loginPath="/candidate/login">
                  <CandidateInterviewPage />
                </ProtectedPortalRoute>
              }
            />
            <Route
              path="/candidate/assessments/:attemptId"
              element={
                <ProtectedPortalRoute allowedPortals={["candidate"]} loginPath="/candidate/login">
                  <CandidateAssessmentPage />
                </ProtectedPortalRoute>
              }
            />
            <Route
              path="/candidate/offers"
              element={
                <ProtectedPortalRoute allowedPortals={["candidate"]} loginPath="/candidate/login">
                  <CandidateOfferPage />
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
