import { useCallback, useEffect, useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import {
  createTemplateApi,
  deleteTemplateApi,
  fetchTemplatesApi,
  type MessageTemplateRecord,
} from "@/lib/api";
import { useAuth } from "@/lib/auth";

export function TemplatesPage() {
  const { hasPermission } = useAuth();
  const canCreate = hasPermission("templates.create");
  const canDelete = hasPermission("templates.delete");

  const [templates, setTemplates] = useState<MessageTemplateRecord[]>([]);
  const [channelFilter, setChannelFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [channel, setChannel] = useState<"email" | "sms" | "whatsapp">("email");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [language, setLanguage] = useState<"en" | "ta" | "hi">("en");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadTemplates = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchTemplatesApi(channelFilter ? { channel: channelFilter } : undefined);
      setTemplates(data);
    } catch {
      setError("Failed to fetch message templates.");
    } finally {
      setLoading(false);
    }
  }, [channelFilter]);

  useEffect(() => {
    void loadTemplates();
  }, [loadTemplates]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const created = await createTemplateApi({
        channel,
        code: code.trim(),
        name: name.trim(),
        language,
        subject: subject.trim(),
        body: body.trim(),
      });
      setTemplates((prev) => [created, ...prev.filter((t) => t.id !== created.id)]);
      setCode("");
      setName("");
      setSubject("");
      setBody("");
      setSuccessMsg(`Template "${created.name}" created.`);
    } catch {
      setError("Could not create template (check duplicate code/channel/language).");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (id: string) => {
    setError(null);
    try {
      await deleteTemplateApi(id);
      setTemplates((prev) => prev.filter((t) => t.id !== id));
    } catch {
      setError("Unable to delete template.");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">Email, SMS &amp; WhatsApp Templates</h1>
          <p className="text-sm text-ink-secondary">
            Supports English (en), Tamil (ta), and Hindi (hi) per company tenant.
          </p>
        </div>

        <select
          aria-label="Filter templates by channel"
          value={channelFilter}
          onChange={(e) => setChannelFilter(e.target.value)}
          className="h-9 rounded-md border border-border bg-surface px-3 text-sm text-ink"
        >
          <option value="">All Channels</option>
          <option value="email">Email</option>
          <option value="sms">SMS (MSG91)</option>
          <option value="whatsapp">WhatsApp</option>
        </select>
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

      {canCreate && (
        <Card>
          <CardHeader>
            <CardTitle>New Message Template</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleCreate(e)} className="grid gap-3.5 sm:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor="tpl-channel">Channel</Label>
                <select
                  id="tpl-channel"
                  value={channel}
                  onChange={(e) => setChannel(e.target.value as "email" | "sms" | "whatsapp")}
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                >
                  <option value="email">Email</option>
                  <option value="sms">SMS</option>
                  <option value="whatsapp">WhatsApp</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="tpl-lang">Language</Label>
                <select
                  id="tpl-lang"
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as "en" | "ta" | "hi")}
                  className="h-9 w-full rounded-md border border-border bg-surface px-3 text-sm text-ink"
                >
                  <option value="en">English</option>
                  <option value="ta">Tamil</option>
                  <option value="hi">Hindi</option>
                </select>
              </div>
              <div className="space-y-1">
                <Label htmlFor="tpl-code">Template Code</Label>
                <Input
                  id="tpl-code"
                  required
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="shortlist_notice"
                />
              </div>
              <div className="space-y-1 sm:col-span-2">
                <Label htmlFor="tpl-name">Display Name</Label>
                <Input
                  id="tpl-name"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Candidate Shortlist Email"
                />
              </div>
              <div className="space-y-1">
                <Label htmlFor="tpl-subject">Subject (Email)</Label>
                <Input
                  id="tpl-subject"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  placeholder="Next steps for your application"
                />
              </div>
              <div className="space-y-1 sm:col-span-3">
                <Label htmlFor="tpl-body">Body</Label>
                <Textarea
                  id="tpl-body"
                  required
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  placeholder="Hello {{candidate_name}}, you are invited to the next round."
                />
              </div>
              <div className="sm:col-span-3">
                <Button type="submit" disabled={submitting}>
                  {submitting ? "Saving..." : "Create Template"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {loading ? (
          <Card>
            <CardContent className="p-6 text-sm text-ink-muted">Loading templates...</CardContent>
          </Card>
        ) : templates.length === 0 ? (
          <Card>
            <CardContent className="p-6 text-sm text-ink-muted">No templates found.</CardContent>
          </Card>
        ) : (
          templates.map((t) => (
            <Card key={t.id}>
              <CardHeader className="pb-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <CardTitle>{t.name}</CardTitle>
                    <p className="text-xs text-ink-muted">
                      <code>{t.code}</code>
                    </p>
                  </div>
                  <div className="flex gap-1.5">
                    <Badge variant="primary">{t.channel.toUpperCase()}</Badge>
                    <Badge variant="neutral">{t.language.toUpperCase()}</Badge>
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-2 text-xs text-ink-secondary">
                {t.subject && <p className="font-medium text-ink">Subject: {t.subject}</p>}
                <p className="rounded bg-canvas p-2.5">{t.body}</p>
                {canDelete && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void handleDelete(t.id)}
                  >
                    Delete
                  </Button>
                )}
              </CardContent>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}
