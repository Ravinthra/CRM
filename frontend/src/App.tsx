import { MotionConfig } from "motion/react";
import { BrowserRouter, Link, Route, Routes } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { SystemReadinessPage } from "@/pages/SystemReadinessPage";

function NotFoundPage() {
  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4">
      <div className="max-w-md rounded-xl border border-border bg-surface p-6 text-center shadow-card">
        <p className="text-xs font-semibold uppercase tracking-wide text-primary">404</p>
        <h1 className="mt-1 text-xl font-bold text-ink">Page not provisioned yet</h1>
        <p className="mt-2 text-sm text-ink-secondary">
          Only Phase 0 system readiness routes are active. Business portals begin in Phase 1.
        </p>
        <Button className="mt-4" asChild>
          <Link to="/">Back to System Readiness</Link>
        </Button>
      </div>
    </div>
  );
}

export function App() {
  return (
    <MotionConfig reducedMotion="user">
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<SystemReadinessPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </BrowserRouter>
    </MotionConfig>
  );
}

export default App;
