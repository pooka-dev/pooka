import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { MessageSquare } from "lucide-react";

import { getLocale } from "next-intl/server";
import { workspaceText } from "@/lib/workspace-text";
import { defaultLocale, isLocale } from "@/lib/workspace-locale";

interface SharedConversationPageProps {
  params: Promise<{ token: string; locale: string }>;
}

async function fetchSharedConversation(token: string) {
  // Validate token contains only safe characters (base64url)
  if (!/^[A-Za-z0-9_-]+$/.test(token)) return null;
  const baseUrl = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const res = await desktopBackendFetch(`${baseUrl}/api/v1/conversations/shared/${encodeURIComponent(token)}`, {
    cache: "no-store",
  });
  if (!res.ok) return null;
  return res.json();
}

export default async function SharedConversationPage({ params }: SharedConversationPageProps) {
  const { token } = await params;
  const detected = await getLocale();
  const locale = isLocale(detected) ? detected : defaultLocale;
  const ui = (key: string) => workspaceText(locale, key);
  const data = await fetchSharedConversation(token);

  if (!data || !data.conversation) {
    return (
      <div className="text-body flex min-h-screen items-center justify-center">
        <div className="text-center">
          <MessageSquare className="text-muted-foreground mx-auto h-12 w-12" />
          <h1 className="mt-4 text-title">{ui("Share link not found")}</h1>
          <p className="text-muted-foreground mt-2 text-body">
            {ui("This share link may have expired or been revoked.")}
          </p>
        </div>
      </div>
    );
  }

  const { conversation, share } = data;
  const messages = conversation.messages || [];

  return (
    <div className="text-body mx-auto max-w-3xl px-4 py-8">
      <div className="mb-6 border-b pb-4">
        <h1 className="text-title">{conversation.title || ui("Shared conversation")}</h1>
        <p className="text-muted-foreground text-body">
          {ui(share.permission === "view" ? "Shared conversation · Read only" : "Shared conversation · View and edit")}
        </p>
      </div>

      <div className="space-y-4">
        {messages.map((msg: { id: string; role: string; content: string; created_at: string }) => (
          <div
            key={msg.id}
            className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[80%] rounded-lg px-4 py-3 ${
                msg.role === "user" ? "bg-primary text-primary-foreground" : "bg-muted"
              }`}
            >
              <p className="text-body whitespace-pre-wrap">{msg.content}</p>
              <p className="mt-1 text-meta opacity-60">{new Date(msg.created_at).toLocaleString(locale)}</p>
            </div>
          </div>
        ))}

        {messages.length === 0 && (
          <p className="text-muted-foreground py-12 text-center text-body">
            {ui("This conversation has no messages yet.")}
          </p>
        )}
      </div>
    </div>
  );
}
