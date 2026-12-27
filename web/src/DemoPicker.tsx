import { useEffect, useState } from "react";

export function DemoPicker({ onOpenChat }: { onOpenChat: (token: string) => void }) {
  const [items, setItems] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [reasonFilter, setReasonFilter] = useState("");
  const [search, setSearch] = useState("");

  const load = () => {
    setLoading(true);
    fetch("/api/demo/ndrs")
      .then((r) => r.json())
      .then((d) => setItems(d.items || []))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    load();
  }, []);

  const startChat = async (ndrId: string) => {
    const r = await fetch(`/api/demo/start/${encodeURIComponent(ndrId)}`, { method: "POST" });
    if (r.ok) {
      const d = await r.json();
      onOpenChat(d.chat_token);
    }
  };

  const filtered = items.filter((n) => {
    if (reasonFilter && n.reason_code !== reasonFilter) return false;
    if (search && !String(n.awb).toLowerCase().includes(search.toLowerCase()) && !String(n.brand).toLowerCase().includes(search.toLowerCase())) {
      return false;
    }
    return true;
  });

  return (
    <div className="container">
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">Reviewer Demo — Sandbox NDRs</h2>
            <p className="card-subtitle">
              Launch any open NDR in a mobile-first WhatsApp-style customer chat using an unguessable token URL.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <span className="badge badge-HUMAN">{filtered.length} open NDRs</span>
            <button className="btn btn-secondary btn-sm" onClick={load}>Refresh</button>
          </div>
        </div>

        {loading ? (
          <div className="empty-state">
            <p style={{ margin: 0 }}>Loading sandbox NDRs...</p>
          </div>
        ) : items.length === 0 ? (
          <div className="empty-state">
            <div style={{ fontSize: 28 }}>📦</div>
            <h3>No open NDRs synced yet</h3>
            <p>
              Your database tables are ready, but no NDRs have been ingested from the TMS sandbox yet.
              Sign in to the <strong>Ops Console</strong> and click <strong>Sync TMS</strong> (or run <code>make sync</code> locally).
            </p>
            <button className="btn" onClick={() => { window.location.href = "/ops"; }}>
              Go to Ops Console
            </button>
          </div>
        ) : (
          <>
            <div className="filters">
              <input placeholder="Search AWB or brand..." value={search} onChange={(e) => setSearch(e.target.value)} />
              <select value={reasonFilter} onChange={(e) => setReasonFilter(e.target.value)}>
                <option value="">All Reasons</option>
                <option value="CUSTOMER_NOT_REACHABLE">CUSTOMER_NOT_REACHABLE</option>
                <option value="ADDRESS_ISSUE">ADDRESS_ISSUE</option>
                <option value="FUTURE_DELIVERY_REQUESTED">FUTURE_DELIVERY_REQUESTED</option>
                <option value="COD_NOT_READY">COD_NOT_READY</option>
                <option value="CUSTOMER_REFUSED">CUSTOMER_REFUSED</option>
              </select>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>AWB</th>
                    <th>Brand</th>
                    <th>Reason</th>
                    <th>Language</th>
                    <th>COD Amount</th>
                    <th style={{ textAlign: "right" }}>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((n) => (
                    <tr key={n.ndr_id} className="clickable">
                      <td className="mono" style={{ fontWeight: 600 }}>{n.awb}</td>
                      <td>{n.brand}</td>
                      <td><span className="badge">{n.reason_code}</span></td>
                      <td><span className="badge badge-lang">{n.preferred_language || "bilingual"}</span></td>
                      <td>{n.cod_amount ? `₹${n.cod_amount}` : "—"}</td>
                      <td style={{ textAlign: "right" }}>
                        <button
                          className={`btn btn-sm ${n.chat_token ? "btn-secondary" : ""}`}
                          onClick={() => (n.chat_token ? onOpenChat(n.chat_token) : startChat(n.ndr_id))}
                        >
                          {n.chat_token ? "Resume Chat" : "Start Chat"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
