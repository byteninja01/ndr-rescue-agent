import { useEffect, useState } from "react";

export function OpsConsole({ onGoDemo }: { onGoDemo: () => void }) {
  const [user, setUser] = useState<string | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [loginUser, setLoginUser] = useState("");
  const [loginPass, setLoginPass] = useState("");
  const [loginErr, setLoginErr] = useState("");

  const [tab, setTab] = useState<"live" | "attention" | "metrics">("live");
  const [convs, setConvs] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [revealedPii, setRevealedPii] = useState<any>(null);
  const [metrics, setMetrics] = useState<any>(null);
  const [opsMsg, setOpsMsg] = useState("");
  const [manualActionType, setManualActionType] = useState("reattempt");
  const [manualDate, setManualDate] = useState("");
  const [manualSlot, setManualSlot] = useState("morning");
  const [syncStatus, setSyncStatus] = useState("");

  // Filters
  const [fState, setFState] = useState("");
  const [fReason, setFReason] = useState("");
  const [fLang, setFLang] = useState("");
  const [fQuery, setFQuery] = useState("");
  const [mBrand, setMBrand] = useState("");

  useEffect(() => {
    fetch("/api/ops/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => setUser(d ? d.user : null))
      .finally(() => setCheckingAuth(false));
  }, []);

  const fetchList = async () => {
    if (!user) return;
    const params = new URLSearchParams();
    if (tab === "attention") params.set("attention", "true");
    if (fState) params.set("status", fState);
    if (fReason) params.set("reason", fReason);
    if (fLang) params.set("language", fLang);
    if (fQuery) params.set("q", fQuery);
    const r = await fetch(`/api/ops/conversations?${params.toString()}`);
    if (r.ok) {
      const d = await r.json();
      setConvs(d.items || []);
    }
  };

  const fetchDetail = async (id: string) => {
    const r = await fetch(`/api/ops/conversations/${encodeURIComponent(id)}`);
    if (r.ok) {
      setDetail(await r.json());
    }
  };

  const fetchMetrics = async () => {
    const params = new URLSearchParams();
    if (mBrand) params.set("brand", mBrand);
    const r = await fetch(`/api/ops/metrics?${params.toString()}`);
    if (r.ok) setMetrics(await r.json());
  };

  useEffect(() => {
    if (!user) return;
    if (tab === "metrics") {
      fetchMetrics();
    } else {
      fetchList();
    }
    const t = setInterval(() => {
      if (tab === "metrics") fetchMetrics();
      else fetchList();
      if (selectedId) fetchDetail(selectedId);
    }, 4000);
    return () => clearInterval(t);
  }, [user, tab, fState, fReason, fLang, fQuery, mBrand, selectedId]);

  const doLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginErr("");
    const r = await fetch("/api/ops/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username: loginUser, password: loginPass }),
    });
    if (!r.ok) {
      setLoginErr("Invalid username or password");
      return;
    }
    const d = await r.json();
    setUser(d.user);
  };

  const doLogout = async () => {
    await fetch("/api/ops/logout", { method: "POST" });
    setUser(null);
    setDetail(null);
    setSelectedId(null);
  };

  const doSync = async () => {
    setSyncStatus("Syncing...");
    const r = await fetch("/api/ops/sync", { method: "POST" });
    if (r.ok) {
      const d = await r.json();
      setSyncStatus(`Synced ${d.ndrs_upserted} NDRs (${d.pages_fetched} pages)`);
      fetchList();
    } else {
      setSyncStatus("Sync failed");
    }
  };

  const doReveal = async () => {
    if (!selectedId) return;
    const r = await fetch(`/api/ops/conversations/${selectedId}/reveal`, { method: "POST" });
    if (r.ok) setRevealedPii(await r.json());
  };

  const doTakeover = async () => {
    if (!selectedId) return;
    await fetch(`/api/ops/conversations/${selectedId}/takeover`, { method: "POST" });
    fetchDetail(selectedId);
  };

  const doRelease = async () => {
    if (!selectedId) return;
    await fetch(`/api/ops/conversations/${selectedId}/release`, { method: "POST" });
    fetchDetail(selectedId);
  };

  const doClose = async () => {
    if (!selectedId) return;
    await fetch(`/api/ops/conversations/${selectedId}/close`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ outcome: "closed_by_ops" }),
    });
    fetchDetail(selectedId);
  };

  const sendOpsReply = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !opsMsg.trim()) return;
    const r = await fetch(`/api/ops/conversations/${selectedId}/messages`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: opsMsg }),
    });
    if (r.ok) {
      setOpsMsg("");
      fetchDetail(selectedId);
    } else {
      const err = await r.json();
      alert(err.detail || "Failed to send");
    }
  };

  const runManualAction = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    let payload: any = {};
    if (manualActionType === "reattempt") {
      payload = { date: manualDate, slot: manualSlot, note: "Manual ops action" };
    } else if (manualActionType === "payment_mode") {
      payload = { mode: "prepaid" };
    } else if (manualActionType === "rto") {
      payload = { reason: "refused" };
    }
    const r = await fetch(`/api/ops/conversations/${selectedId}/actions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action_type: manualActionType, payload }),
    });
    const d = await r.json();
    if (!r.ok) alert(d.detail || "Manual action failed");
    fetchDetail(selectedId);
  };

  if (checkingAuth) return <div className="container">Loading...</div>;

  if (!user) {
    return (
      <div className="container" style={{ maxWidth: 360, marginTop: 60 }}>
        <div className="card">
          <h2 style={{ margin: "0 0 10px" }}>Dellivery Ops Console</h2>
          <form onSubmit={doLogin} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <input placeholder="Username" value={loginUser} onChange={(e) => setLoginUser(e.target.value)} required />
            <input type="password" placeholder="Password" value={loginPass} onChange={(e) => setLoginPass(e.target.value)} required />
            {loginErr && <div style={{ color: "#de350b" }}>{loginErr}</div>}
            <button className="btn" type="submit">Sign In</button>
          </form>
          <div style={{ marginTop: 10 }}>
            <button className="btn btn-secondary" onClick={onGoDemo} style={{ width: "100%" }}>
              Open Customer Chat Demo
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="topbar">
        <div className="topbar-brand">Dellivery NDR Desk</div>
        <div className="topbar-nav">
          <button className={`nav-btn ${tab === "live" ? "active" : ""}`} onClick={() => setTab("live")}>Live List</button>
          <button className={`nav-btn ${tab === "attention" ? "active" : ""}`} onClick={() => setTab("attention")}>Attention Queue</button>
          <button className={`nav-btn ${tab === "metrics" ? "active" : ""}`} onClick={() => setTab("metrics")}>Metrics</button>
          <button className="nav-btn" onClick={onGoDemo}>Demo Chat</button>
          <button className="nav-btn" onClick={doSync}>Sync TMS</button>
          {syncStatus && <span style={{ fontSize: 11, color: "#93c5fd" }}>{syncStatus}</span>}
          <button className="nav-btn" onClick={doLogout}>Logout ({user})</button>
        </div>
      </div>

      <div className="container">
        {tab === "metrics" && metrics && (
          <div>
            <div className="filters">
              <input placeholder="Filter by brand (exact)" value={mBrand} onChange={(e) => setMBrand(e.target.value)} />
              <button className="btn btn-secondary" onClick={fetchMetrics}>Refresh</button>
            </div>
            <div className="metrics-grid">
              <div className="metric-card">
                <div className="metric-label">Contacted</div>
                <div className="metric-val">{metrics.contacted}</div>
                <div className="metric-sub">Replied: {metrics.replied}</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Resolved</div>
                <div className="metric-val">{metrics.resolved}</div>
                <div className="metric-sub">Containment: {metrics.containment_pct}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Rescued (Proxy)</div>
                <div className="metric-val">{metrics.rescued}</div>
                <div className="metric-sub">Rescued %: {metrics.rescued_pct}%</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Median Resolve</div>
                <div className="metric-val">{metrics.median_time_to_resolve_min ?? "—"} min</div>
                <div className="metric-sub">From NDR attempted_at</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Cost / Rescue</div>
                <div className="metric-val" style={{ color: metrics.cost_flag_above_10 ? "#de350b" : "#00875a" }}>
                  ₹{metrics.cost_per_rescue_inr}
                </div>
                <div className="metric-sub">{metrics.cost_flag_above_10 ? "ABOVE ₹10 TARGET" : "Within ₹10 target"}</div>
              </div>
            </div>
            <div className="card">
              <h3 style={{ margin: "0 0 6px" }}>Metric Definitions & Cost Assumptions</h3>
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {Object.entries(metrics.definitions).map(([k, v]: any) => (
                  <li key={k}><strong>{k}:</strong> {v}</li>
                ))}
                <li><strong>Channel assumption:</strong> ₹{metrics.cost_assumptions.channel_cost_per_conv_inr}/conv</li>
                <li><strong>Infra assumption:</strong> ₹{metrics.cost_assumptions.infra_cost_per_conv_inr}/conv</li>
                <li><strong>LLM total:</strong> ₹{metrics.cost_assumptions.llm_cost_inr}</li>
              </ul>
            </div>
          </div>
        )}

        {tab !== "metrics" && (
          <div className={selectedId ? "split" : ""}>
            <div className="card">
              <div className="filters">
                <input placeholder="Search AWB..." value={fQuery} onChange={(e) => setFQuery(e.target.value)} />
                <select value={fState} onChange={(e) => setFState(e.target.value)}>
                  <option value="">All States</option>
                  <option value="AWAITING_REPLY">AWAITING_REPLY</option>
                  <option value="COLLECTING">COLLECTING</option>
                  <option value="AWAITING_CONFIRM">AWAITING_CONFIRM</option>
                  <option value="RESOLVED">RESOLVED</option>
                  <option value="ESCALATED">ESCALATED</option>
                  <option value="HUMAN">HUMAN</option>
                  <option value="PROCESSING">PROCESSING</option>
                  <option value="OPTED_OUT">OPTED_OUT</option>
                  <option value="CLOSED_ABUSE">CLOSED_ABUSE</option>
                  <option value="CLOSED_NO_RESPONSE">CLOSED_NO_RESPONSE</option>
                </select>
                <select value={fReason} onChange={(e) => setFReason(e.target.value)}>
                  <option value="">All Reasons</option>
                  <option value="CUSTOMER_NOT_REACHABLE">NOT_REACHABLE</option>
                  <option value="ADDRESS_ISSUE">ADDRESS_ISSUE</option>
                  <option value="FUTURE_DELIVERY_REQUESTED">FUTURE_DELIVERY</option>
                  <option value="COD_NOT_READY">COD_NOT_READY</option>
                  <option value="CUSTOMER_REFUSED">CUSTOMER_REFUSED</option>
                </select>
                <select value={fLang} onChange={(e) => setFLang(e.target.value)}>
                  <option value="">All Langs</option>
                  <option value="en">en</option>
                  <option value="hi">hi</option>
                  <option value="hinglish">hinglish</option>
                  <option value="ta">ta</option>
                </select>
              </div>

              <div style={{ overflowX: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th>AWB</th>
                      <th>Brand</th>
                      <th>Reason</th>
                      <th>Lang</th>
                      <th>State</th>
                      <th>Last Message</th>
                    </tr>
                  </thead>
                  <tbody>
                    {convs.map((c) => (
                      <tr
                        key={c.id}
                        className="clickable"
                        onClick={() => {
                          setSelectedId(c.id);
                          setRevealedPii(null);
                          fetchDetail(c.id);
                        }}
                      >
                        <td className="mono">{c.awb}</td>
                        <td>{c.brand}</td>
                        <td><span className="badge">{c.reason_code}</span></td>
                        <td>{c.language}</td>
                        <td><span className={`badge badge-${c.state}`}>{c.state}</span></td>
                        <td style={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                          {c.last_message}
                        </td>
                      </tr>
                    ))}
                    {convs.length === 0 && (
                      <tr><td colSpan={6} style={{ color: "#5e6c84" }}>No conversations match filters.</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {selectedId && detail && (
              <div className="card" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
                  <div>
                    <strong className="mono">{detail.awb}</strong> • {detail.ndr.brand} •{" "}
                    <span className={`badge badge-${detail.state}`}>{detail.state}</span>
                  </div>
                  <div style={{ display: "flex", gap: 4 }}>
                    {detail.owner !== "human" ? (
                      <button className="btn" onClick={doTakeover}>Takeover</button>
                    ) : (
                      <button className="btn btn-warn" onClick={doRelease}>Release</button>
                    )}
                    <button className="btn btn-secondary" onClick={doClose}>Close</button>
                    <button className="btn btn-secondary" onClick={() => setSelectedId(null)}>×</button>
                  </div>
                </div>

                <div style={{ fontSize: 12, background: "#f8fafc", padding: 8, borderRadius: 4, border: "1px solid #dfe3e8" }}>
                  <div><strong>Reason:</strong> {detail.ndr.reason_code} | <strong>COD:</strong> ₹{detail.ndr.cod_amount} | <strong>Outcome:</strong> {detail.outcome || "—"}</div>
                  {!revealedPii ? (
                    <div style={{ marginTop: 4 }}>
                      <strong>PII (masked):</strong> {detail.ndr.customer_masked.phone} • {detail.ndr.address_masked.city} {detail.ndr.address_masked.pincode}{" "}
                      <button className="btn btn-secondary" style={{ padding: "2px 6px", fontSize: 11 }} onClick={doReveal}>Reveal PII</button>
                    </div>
                  ) : (
                    <div style={{ marginTop: 4, color: "#92400e" }}>
                      <strong>Revealed:</strong> {revealedPii.customer?.name} ({revealedPii.customer?.phone}) • {revealedPii.address?.line1}, {revealedPii.address?.city} {revealedPii.address?.pincode}
                    </div>
                  )}
                </div>

                <div>
                  <strong>Conversation</strong>
                  <div className="scroll-box" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    {detail.messages.map((m: any) => (
                      <div key={m.id} style={{ alignSelf: m.direction === "inbound" ? "flex-start" : "flex-end", background: m.direction === "inbound" ? "#fff" : "#dbeafe", padding: "5px 8px", borderRadius: 4, maxWidth: "85%", border: "1px solid #dfe3e8" }}>
                        <div style={{ fontSize: 10, color: "#5e6c84" }}>{m.sender}</div>
                        <div>{m.text}</div>
                      </div>
                    ))}
                  </div>
                  <form onSubmit={sendOpsReply} style={{ display: "flex", gap: 6, marginTop: 6 }}>
                    <input
                      style={{ flex: 1, padding: "5px 8px" }}
                      placeholder={detail.state === "OPTED_OUT" ? "Opted out — messaging blocked" : "Send ops message..."}
                      value={opsMsg}
                      onChange={(e) => setOpsMsg(e.target.value)}
                      disabled={detail.state === "OPTED_OUT"}
                    />
                    <button className="btn" type="submit" disabled={detail.state === "OPTED_OUT" || !opsMsg.trim()}>Send</button>
                  </form>
                </div>

                <div>
                  <strong>Manual TMS Action</strong>
                  <form onSubmit={runManualAction} style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 4 }}>
                    <select value={manualActionType} onChange={(e) => setManualActionType(e.target.value)}>
                      <option value="reattempt">reattempt</option>
                      <option value="payment_mode">prepaid</option>
                      <option value="rto">rto</option>
                    </select>
                    {manualActionType === "reattempt" && (
                      <>
                        <input type="date" value={manualDate} onChange={(e) => setManualDate(e.target.value)} required />
                        <select value={manualSlot} onChange={(e) => setManualSlot(e.target.value)}>
                          <option value="morning">morning</option>
                          <option value="afternoon">afternoon</option>
                          <option value="evening">evening</option>
                        </select>
                      </>
                    )}
                    <button className="btn btn-secondary" type="submit">Execute Write</button>
                  </form>
                </div>

                <div>
                  <strong>Actions & Idempotency</strong>
                  <div className="scroll-box" style={{ maxHeight: 110 }}>
                    {detail.actions.length === 0 ? "No TMS writes." : detail.actions.map((a: any) => (
                      <div key={a.id} className="mono">
                        #{a.id} {a.type} <span className={`badge badge-${a.status}`}>{a.status}</span> attempts={a.attempts} key={a.idempotency_key.slice(0, 12)}...
                      </div>
                    ))}
                  </div>
                </div>

                <div>
                  <strong>Timeline (Masked)</strong>
                  <div className="scroll-box" style={{ maxHeight: 140 }}>
                    {detail.timeline.map((ev: any) => (
                      <div key={ev.id} className="mono" style={{ marginBottom: 3 }}>
                        [{ev.at.slice(11, 19)}] <strong>{ev.type}</strong> ({ev.actor}) {JSON.stringify(ev.detail)}
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
