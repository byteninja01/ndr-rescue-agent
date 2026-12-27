import { useEffect, useState } from "react";

export function DemoPicker({ onOpenChat }: { onOpenChat: (token: string) => void }) {
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    fetch("/api/demo/ndrs")
      .then((r) => r.json())
      .then((d) => setItems(d.items || []))
      .finally(() => setLoading(false));
  }, []);

  const startChat = async (ndrId: string) => {
    const r = await fetch(`/api/demo/start/${encodeURIComponent(ndrId)}`, { method: "POST" });
    if (r.ok) {
      const d = await r.json();
      onOpenChat(d.chat_token);
    }
  };

  return (
    <div className="container">
      <div className="card">
        <h2 style={{ margin: "0 0 6px" }}>Reviewer Demo: Pick a Sandbox NDR</h2>
        <p style={{ margin: "0 0 12px", color: "#5e6c84" }}>
          Select any ingested open NDR to launch its WhatsApp-style customer chat via an unguessable token URL.
        </p>
        {loading ? (
          <div>Loading NDRs...</div>
        ) : items.length === 0 ? (
          <div>No open NDRs ingested yet. Run Sync in the Ops Console or <code>make sync</code>.</div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table>
              <thead>
                <tr>
                  <th>AWB</th>
                  <th>Brand</th>
                  <th>Reason</th>
                  <th>Pref Lang</th>
                  <th>COD</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {items.map((n) => (
                  <tr key={n.ndr_id}>
                    <td className="mono">{n.awb}</td>
                    <td>{n.brand}</td>
                    <td><span className="badge">{n.reason_code}</span></td>
                    <td>{n.preferred_language || "null (bilingual)"}</td>
                    <td>{n.cod_amount ? `₹${n.cod_amount}` : "-"}</td>
                    <td>
                      <button className="btn" onClick={() => (n.chat_token ? onOpenChat(n.chat_token) : startChat(n.ndr_id))}>
                        {n.chat_token ? "Resume Chat" : "Start Chat"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
