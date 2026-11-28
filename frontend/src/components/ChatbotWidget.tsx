import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  sendPublicChatbotMessageApi,
  startPublicChatbotSessionApi,
  type ChatbotLanguageValue,
  type ChatbotSessionRecord,
  type ScreeningResultRecord,
} from "@/lib/api";
import { cn } from "@/lib/utils";

interface ChatbotWidgetProps {
  companySlug: string;
  jobSlug?: string;
  jobTitle?: string;
}

const LANGUAGE_OPTIONS: { code: ChatbotLanguageValue; label: string }[] = [
  { code: "en", label: "English" },
  { code: "ta", label: "தமிழ்" },
  { code: "hi", label: "हिन्दी" },
];

const QUICK_LABELS: Record<
  ChatbotLanguageValue,
  {
    headerTitle: string;
    launcherLabel: string;
    apply: string;
    status: string;
    slot: string;
    handoff: string;
    placeholder: string;
    send: string;
    skipCv: string;
    consentLabel: string;
  }
> = {
  en: {
    headerTitle: "Recruitment Assistant",
    launcherLabel: "Chat Assistant",
    apply: "Apply / Intake",
    status: "Check Status",
    slot: "Book Slot",
    handoff: "Talk to Recruiter",
    placeholder: "Type your answer or question...",
    send: "Send",
    skipCv: "Skip CV & Submit",
    consentLabel: "I consent under India DPDP Act 2023",
  },
  ta: {
    headerTitle: "வேலைவாய்ப்பு உதவியாளர்",
    launcherLabel: "உதவி உரையாடல்",
    apply: "விண்ணப்பிக்க",
    status: "விண்ணப்ப நிலை",
    slot: "நேரம் தேர்வு",
    handoff: "அதிகாரியுடன் பேச",
    placeholder: "உங்கள் பதிலை உள்ளிடவும்...",
    send: "அனுப்பு",
    skipCv: "CV இன்றி சமர்ப்பி",
    consentLabel: "DPDP Act 2023 சம்மதம் அளிக்கிறேன்",
  },
  hi: {
    headerTitle: "भर्ती सहायक",
    launcherLabel: "सहायता चैट",
    apply: "आवेदन करें",
    status: "स्टेटस देखें",
    slot: "स्लॉट चुनें",
    handoff: "रिक्रूटर से बात करें",
    placeholder: "अपना उत्तर या प्रश्न लिखें...",
    send: "भेजें",
    skipCv: "CV बिना सबमिट करें",
    consentLabel: "मैं DPDP Act 2023 डेटा सहमति देता हूँ",
  },
};

export function ChatbotWidget({ companySlug, jobSlug, jobTitle }: ChatbotWidgetProps) {
  const [open, setOpen] = useState(false);
  const [language, setLanguage] = useState<ChatbotLanguageValue>("en");
  const [session, setSession] = useState<ChatbotSessionRecord | null>(null);
  const [screening, setScreening] = useState<ScreeningResultRecord | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inputText, setInputText] = useState("");

  // Structured identity + DPDP consent form state during collect_identity
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [consentAccepted, setConsentAccepted] = useState(false);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const sessionRef = useRef<ChatbotSessionRecord | null>(null);
  const sessionPromiseRef = useRef<Promise<ChatbotSessionRecord | null> | null>(null);

  const ensureSession = useCallback(
    async (preferredLang?: ChatbotLanguageValue): Promise<ChatbotSessionRecord | null> => {
      if (!companySlug) return null;
      if (sessionRef.current) return sessionRef.current;
      if (sessionPromiseRef.current) return sessionPromiseRef.current;
      setLoading(true);
      setError(null);
      const pending = startPublicChatbotSessionApi(companySlug, {
        job_slug: jobSlug || "",
        language: preferredLang || language,
      })
        .then((created) => {
          sessionRef.current = created;
          setSession(created);
          return created;
        })
        .catch(() => {
          setError("Unable to start assistant session.");
          return null;
        })
        .finally(() => {
          sessionPromiseRef.current = null;
          setLoading(false);
        });
      sessionPromiseRef.current = pending;
      return pending;
    },
    [companySlug, jobSlug, language]
  );

  const handleOpenToggle = () => {
    const next = !open;
    setOpen(next);
    if (next && !sessionRef.current) {
      void ensureSession();
    }
  };

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [session?.messages?.length, open]);

  const handleLanguageChange = async (nextLang: ChatbotLanguageValue) => {
    setLanguage(nextLang);
    const active = await ensureSession(nextLang);
    if (!active) return;
    setLoading(true);
    setError(null);
    try {
      const res = await sendPublicChatbotMessageApi(companySlug, active.id, {
        language: nextLang,
      });
      sessionRef.current = res.session;
      setSession(res.session);
    } catch {
      setError("Failed to switch assistant language.");
    } finally {
      setLoading(false);
    }
  };

  const handleQuickIntent = async (intent: string, labelText: string) => {
    const active = await ensureSession();
    if (!active) return;
    setLoading(true);
    setError(null);
    try {
      const res = await sendPublicChatbotMessageApi(companySlug, active.id, {
        intent,
        text: labelText,
        language,
      });
      sessionRef.current = res.session;
      setSession(res.session);
      if (res.screening) setScreening(res.screening);
    } catch {
      setError("Unable to process quick action.");
    } finally {
      setLoading(false);
    }
  };

  const handleSendText = async (e: FormEvent) => {
    e.preventDefault();
    const trimmed = inputText.trim();
    if (!trimmed) return;
    const active = await ensureSession();
    if (!active) return;
    setLoading(true);
    setError(null);
    setInputText("");
    try {
      const res = await sendPublicChatbotMessageApi(companySlug, active.id, {
        text: trimmed,
        language,
      });
      sessionRef.current = res.session;
      setSession(res.session);
      if (res.screening) setScreening(res.screening);
    } catch {
      setError("Unable to send message.");
    } finally {
      setLoading(false);
    }
  };

  const handleIdentitySubmit = async (e: FormEvent) => {
    e.preventDefault();
    const active = await ensureSession();
    if (!active) return;
    setLoading(true);
    setError(null);
    try {
      const res = await sendPublicChatbotMessageApi(companySlug, active.id, {
        language,
        identity_payload: {
          full_name: fullName.trim(),
          email: email.trim(),
          phone: phone.trim(),
          consent_accepted: consentAccepted,
        },
      });
      sessionRef.current = res.session;
      setSession(res.session);
    } catch {
      setError("Verify full name, valid email, 10-digit +91 mobile, and DPDP consent.");
    } finally {
      setLoading(false);
    }
  };

  const handleCvUpload = async (file: File) => {
    const active = await ensureSession();
    if (!active) return;
    setLoading(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("cv_file", file);
      fd.append("language", language);
      fd.append("text", `Uploaded CV: ${file.name}`);
      const res = await sendPublicChatbotMessageApi(companySlug, active.id, fd);
      sessionRef.current = res.session;
      setSession(res.session);
      if (res.screening) setScreening(res.screening);
    } catch {
      setError("Could not process CV file (supported: .pdf, .docx, .doc).");
    } finally {
      setLoading(false);
    }
  };

  const ui = QUICK_LABELS[language];

  return (
    <div className="fixed bottom-4 right-4 z-40 flex flex-col items-end">
      {open && (
        <section
          aria-label="Recruitment Chatbot"
          className="mb-3 flex max-h-[min(82vh,620px)] w-[min(calc(100vw-1.5rem),25rem)] flex-col overflow-hidden rounded-xl border border-primary-border bg-surface shadow-lg"
        >
          {/* Blue & White Header */}
          <div className="bg-primary px-4 py-3 text-white">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold">{ui.headerTitle}</p>
                <p className="truncate text-[11px] text-blue-100">
                  {jobTitle ? `Role: ${jobTitle}` : session?.company_name || companySlug}
                </p>
              </div>
              <button
                type="button"
                onClick={() => setOpen(false)}
                aria-label="Close chatbot"
                className="rounded p-1 text-blue-100 hover:bg-primary-hover hover:text-white"
              >
                <i className="bi bi-x-lg text-sm" aria-hidden="true" />
              </button>
            </div>

            {/* EN / தமிழ் / हिन्दी Language Switcher */}
            <div className="mt-2.5 flex flex-wrap gap-1.5" role="group" aria-label="Language">
              {LANGUAGE_OPTIONS.map((opt) => (
                <button
                  key={opt.code}
                  type="button"
                  onClick={() => void handleLanguageChange(opt.code)}
                  className={cn(
                    "rounded px-2 py-0.5 text-[11px] font-medium transition-colors",
                    language === opt.code
                      ? "bg-white text-primary"
                      : "bg-primary-deep/60 text-blue-100 hover:bg-primary-deep"
                  )}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          {/* Quick Actions Bar */}
          <div className="flex flex-wrap gap-1.5 border-b border-border bg-canvas px-3 py-2">
            <button
              type="button"
              disabled={loading}
              onClick={() => void handleQuickIntent("start_intake", ui.apply)}
              className="rounded-md border border-primary-border bg-primary-pale px-2 py-1 text-[11px] font-medium text-primary-deep hover:bg-blue-100"
            >
              {ui.apply}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => void handleQuickIntent("status_check", ui.status)}
              className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary hover:border-primary-border hover:text-primary"
            >
              {ui.status}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => void handleQuickIntent("slot_booking", "Weekdays 11 AM IST")}
              className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary hover:border-primary-border hover:text-primary"
            >
              {ui.slot}
            </button>
            <button
              type="button"
              disabled={loading}
              onClick={() => void handleQuickIntent("handoff", ui.handoff)}
              className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary hover:border-primary-border hover:text-primary"
            >
              {ui.handoff}
            </button>
          </div>

          {/* Conversation Body */}
          <div className="flex-1 space-y-2.5 overflow-y-auto bg-canvas/60 px-3 py-3">
            {session?.messages.map((msg) => {
              const isCand = msg.sender === "candidate";
              return (
                <div
                  key={msg.id}
                  className={cn(
                    "flex flex-col gap-0.5",
                    isCand ? "items-end" : "items-start"
                  )}
                >
                  <span className="text-[10px] font-medium uppercase tracking-wide text-ink-muted">
                    {msg.sender === "bot"
                      ? "Assistant"
                      : msg.sender === "recruiter"
                        ? "Recruiter"
                        : "You"}
                  </span>
                  <div
                    className={cn(
                      "max-w-[85%] rounded-lg px-3 py-2 text-xs leading-relaxed shadow-sm",
                      isCand
                        ? "bg-primary text-white"
                        : msg.sender === "recruiter"
                          ? "border border-primary-border bg-primary-pale text-ink"
                          : "border border-border bg-surface text-ink"
                    )}
                  >
                    {msg.text}
                  </div>
                </div>
              );
            })}

            {screening && (
              <div className="rounded-lg border border-primary-border bg-primary-pale p-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-primary-deep">AI Resume Match</span>
                  <Badge variant="primary">{screening.match_score}%</Badge>
                </div>
                <p className="mt-1 text-[11px] text-ink-secondary">
                  Outcome: <strong>{screening.final_outcome}</strong> · {screening.reason_summary}
                </p>
              </div>
            )}

            {/* Inline Identity + DPDP Consent Step */}
            {session?.state === "collect_identity" && (
              <form
                onSubmit={(e) => void handleIdentitySubmit(e)}
                className="space-y-2 rounded-lg border border-primary-border bg-surface p-3 text-xs"
              >
                <div>
                  <Label htmlFor="chat-id-name" className="text-[11px]">
                    Full Name
                  </Label>
                  <Input
                    id="chat-id-name"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Ananya Synth"
                    className="h-8 text-xs"
                  />
                </div>
                <div>
                  <Label htmlFor="chat-id-email" className="text-[11px]">
                    Email
                  </Label>
                  <Input
                    id="chat-id-email"
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="ananya@example.test"
                    className="h-8 text-xs"
                  />
                </div>
                <div>
                  <Label htmlFor="chat-id-phone" className="text-[11px]">
                    Mobile (+91)
                  </Label>
                  <Input
                    id="chat-id-phone"
                    required
                    value={phone}
                    onChange={(e) => setPhone(e.target.value)}
                    placeholder="9000011223"
                    className="h-8 text-xs"
                  />
                </div>
                <label className="flex items-start gap-2 text-[11px] text-ink">
                  <input
                    type="checkbox"
                    checked={consentAccepted}
                    onChange={(e) => setConsentAccepted(e.target.checked)}
                    className="mt-0.5 h-3.5 w-3.5 accent-primary"
                  />
                  <span>{ui.consentLabel}</span>
                </label>
                <Button type="submit" size="sm" className="w-full" disabled={loading}>
                  Save Identity &amp; Continue
                </Button>
              </form>
            )}

            {/* Inline CV Upload Actions */}
            {session?.state === "collect_cv" && (
              <div className="flex flex-wrap items-center gap-2 rounded-lg border border-primary-border bg-surface p-2.5 text-xs">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".pdf,.doc,.docx"
                  aria-label="Upload CV to chatbot"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) void handleCvUpload(file);
                  }}
                />
                <Button
                  type="button"
                  size="sm"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={loading}
                >
                  <i className="bi bi-paperclip mr-1" aria-hidden="true" />
                  Upload CV
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={loading}
                  onClick={() => {
                    if (!session) return;
                    setLoading(true);
                    void sendPublicChatbotMessageApi(companySlug, session.id, {
                      text: "skip",
                      language,
                    })
                      .then((res) => {
                        setSession(res.session);
                        if (res.screening) setScreening(res.screening);
                      })
                      .finally(() => setLoading(false));
                  }}
                >
                  {ui.skipCv}
                </Button>
              </div>
            )}

            {error && (
              <div
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 p-2 text-[11px] text-danger"
              >
                {error}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {/* Input Footer */}
          <form
            onSubmit={(e) => void handleSendText(e)}
            className="flex items-center gap-1.5 border-t border-border bg-surface px-3 py-2.5"
          >
            <Input
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder={ui.placeholder}
              aria-label="Chatbot message input"
              className="h-9 flex-1 text-xs"
            />
            <Button type="submit" size="sm" disabled={loading || !inputText.trim()}>
              {ui.send}
            </Button>
          </form>
        </section>
      )}

      <Button
        type="button"
        onClick={handleOpenToggle}
        className="gap-2 rounded-full px-4 py-2.5 shadow-lg"
        aria-expanded={open}
      >
        <i className={`bi ${open ? "bi-chat-dots-fill" : "bi-chat-dots"}`} aria-hidden="true" />
        <span>{ui.launcherLabel}</span>
      </Button>
    </div>
  );
}
