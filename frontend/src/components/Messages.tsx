import { useEffect, useState } from "react";
import type { Credentials } from "../applications";
import { channelSummary, loadMessages, type Message } from "../messages";

/** Everything the board has sent this candidate. */
export function Messages({ who }: { who: Credentials }) {
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const check = () => loadMessages(who).then((m) => { setMessages(m); setFailed(false); }).catch(() => setFailed(true));
    check();
    const timer = setInterval(check, 5000);
    return () => clearInterval(timer);
  }, [who]);

  return (
    <>
      <h2>Messages{messages?.length ? ` (${messages.length})` : ""}</h2>
      {failed && <p className="muted">Messages could not be loaded just now. It will be tried again.</p>}
      {messages?.length === 0 && <p className="muted">No messages yet.</p>}
      {messages?.map((m) => (
        <section className="message" key={`${m.kind}-${m.at}-${m.text}`}>
          <p><strong>{m.subject}</strong>{m.at && <span className="muted"> · {new Date(m.at).toLocaleString("en-IN")}</span>}</p>
          <p>{m.text}</p>
          <p className="muted">{channelSummary(m.channels)}</p>
        </section>
      ))}
    </>
  );
}
