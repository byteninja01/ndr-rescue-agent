import { useEffect, useRef, useState } from "react";

interface ChatMsg {
  id?: number;
  direction: string;
  sender: string;
  text: string;
  created_at?: string;
}

export function CustomerChat({ token }: { token: string }) {
  const [meta, setMeta] = useState<any>(null);
  const [messages, setMessages] = useState<ChatMsg[]>([]);
  const [input, setInput] = useState("");
  const [typing, setTyping] = useState(false);
  const [err, setErr] = useState("");
  const endRef = useRef<HTMLDivElement>(null);

  const load = async () => {
    const r = await fetch(`/api/chat/${encodeURIComponent(token)}`);
    if (!r.ok) {
      setErr("Chat session not found.");
      return;
    }
    const d = await r.json();
    setMeta(d);
    setMessages(d.messages || []);
  };

  useEffect(() => {
    load();
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [token]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, typing]);

  const send = async (e: React.FormEvent) => {
    e.preventDefault();
    const txt = input.trim();
    if (!txt || typing) return;
    setInput("");
    setMessages((prev) => [...prev, { direction: "inbound", sender: "customer", text: txt }]);
    setTyping(true);
    try {
      const r = await fetch(`/api/chat/${encodeURIComponent(token)}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: txt, client_msg_id: `${Date.now()}` }),
      });
      if (r.ok) {
        const d = await r.json();
        const reps = (d.replies || []).map((x: any) => ({
          direction: "outbound",
          sender: "agent",
          text: x.text,
        }));
        setMessages((prev) => [...prev, ...reps]);
        setMeta((m: any) => (m ? { ...m, state: d.state } : m));
      }
    } finally {
      setTyping(false);
    }
  };

  if (err) {
    return (
      <div className="chat-shell" style={{ justifyContent: "center", alignItems: "center", padding: 20 }}>
        <div className="card">{err}</div>
      </div>
    );
  }

  return (
    <div className="chat-shell">
      <div className="chat-header">
        <div>
          <div style={{ fontWeight: 700, fontSize: 15 }}>
            {meta ? `${meta.brand} via Dellivery` : "Dellivery Support"}
          </div>
          <div style={{ fontSize: 11, opacity: 0.85 }}>
            {meta ? `${meta.item_name} • AWB *${meta.awb_last4} • ${meta.state}` : "Loading..."}
          </div>
        </div>
        <span className="badge" style={{ background: "#128c7e", color: "#fff" }}>
          {meta?.language || "en"}
        </span>
      </div>

      <div className="chat-body">
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.direction === "inbound" ? "bubble-in" : "bubble-out"}`}>
            <div>{m.text}</div>
            <div className="bubble-meta">{m.sender}</div>
          </div>
        ))}
        {typing && (
          <div className="bubble bubble-out" style={{ fontStyle: "italic", color: "#5e6c84" }}>
            Typing...
          </div>
        )}
        <div ref={endRef} />
      </div>

      <form className="chat-input-bar" onSubmit={send}>
        <input
          aria-label="Message"
          placeholder="Type a message..."
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={meta?.state === "OPTED_OUT"}
        />
        <button className="btn" type="submit" disabled={!input.trim() || typing || meta?.state === "OPTED_OUT"}>
          Send
        </button>
      </form>
    </div>
  );
}
