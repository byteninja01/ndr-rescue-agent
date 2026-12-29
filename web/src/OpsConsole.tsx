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
      <div className="login-page">
        <div className="login-shell">
          <div className="login-hero">
            <div>
              <div className="topbar-brand">
                <span className="brand-mark">D</span>
                <span>Dellivery NDR Rescue</span>
              </div>
              <h1>Save failed COD deliveries before they turn into RTO.</h1>
              <p>
                Multilingual WhatsApp-style rescue agent with deterministic idempotent write-backs
                to Dellivery&apos;s legacy TMS.
              </p>
              <div className="feature-list">
                <div className="feature-item">
                  <span className="feature-dot" />
                  <span>English, Hindi (Devanagari), Hinglish &amp; Tamil script support</span>
                </div>
                <div className="feature-item">
                  <span className="feature-dot" />
                  <span>Lost-response safe TMS writes with SHA-256 Idempotency-Key</span>
                </div>
                <div className="feature-item">
                  <span className="feature-dot" />
                  <span>PII masked by default, audited reveal &amp; instant STOP opt-out</span>
                </div>
                <div className="feature-item">
                  <span className="feature-dot" />
                  <span>Live human takeover, attention queue &amp; ₹/rescue cost tracking</span>
                </div>
              </div>
            </div>
            <div style={{ fontSize: 11.5, color: "#94a3b8" }}>
              India AI Open • Forward Deployed Engineer Pilot
            </div>
          </div>

          <div className="login-form-pane">
            <h2>Ops Console Sign In</h2>
            <p className="card-subtitle" style={{ marginBottom: 18 }}>
              Sign in with your <span className="mono">CONSOLE_USER</span> and{" "}
              <span className="mono">CONSOLE_PASSWORD</span>.
            </p>
            <form onSubmit={doLogin} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div className="field">
                <label htmlFor="ops-user">Username</label>
                <input
                  id="ops-user"
                  placeholder="admin"
                  value={loginUser}
                  onChange={(e) => setLoginUser(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor="ops-pass">Password</label>
                <input
                  id="ops-pass"
                  type="password"
                  placeholder="••••••••"
                  value={loginPass}
                  onChange={(e) => setLoginPass(e.target.value)}
                  required
                />
              </div>
              {loginErr && <div className="alert-error">{loginErr}</div>}
              <button className="btn" type="submit" style={{ marginTop: 4, padding: "9px 14px" }}>
                Sign In to NDR Desk
              </button>
            </form>
            <div className="divider-text">or review without signing in</div>
            <button className="btn btn-secondary" onClick={onGoDemo} style={{ width: "100%", padding: "8px 14px" }}>
              Open Customer Chat Demo →
            </button>
            <div
              className="info-strip"
              style={{ marginTop: 14, fontSize: 11.5, lineHeight: 1.5, color: "#334155" }}
            >
              <div style={{ fontWeight: 700, marginBottom: 4, color: "#0f172a" }}>How to use this demo</div>
              <div><strong>1. Try the chat (no login):</strong> Click <em>Open Customer Chat Demo</em>, pick any NDR, and reply in English, Hindi, Hinglish, or Tamil.</div>
              <div><strong>2. Monitor in Ops Console:</strong> Sign in with username <code className="mono">admin</code> and the password configured in <code className="mono">CONSOLE_PASSWORD</code> (shared privately with reviewers per SRD §19).</div>
              <div><strong>3. Test safety &amp; takeover:</strong> Open a conversation to inspect masked PII, the idempotent TMS action key, the timeline, or click <em>Takeover</em>.</div>
            </div>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div>
      <div className="topbar">
        <div className="topbar-brand">
          <span className="brand-mark">D</span>
          <span>Dellivery NDR Desk</span>
          <span className="brand-sub">Ops Console</span>
        </div>
        <div className="topbar-nav">
          <button className={`nav-btn ${tab === "live" ? "active" : ""}`} onClick={() => setTab("live")}>Live List</button>
          <button className={`nav-btn ${tab === "attention" ? "active" : ""}`} onClick={() => setTab("attention")}>Attention Queue</button>
          <button className={`nav-btn ${tab === "metrics" ? "active" : ""}`} onClick={() => setTab("metrics")}>Metrics</button>
          <button className="nav-btn nav-btn-outline" onClick={onGoDemo}>Demo Chat</button>
          <button className="nav-btn nav-btn-outline" onClick={doSync}>Sync TMS</button>
          {syncStatus && <span className="nav-pill">{syncStatus}</span>}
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
              <div className="metric-card ok">
                <div className="metric-label">Resolved</div>
                <div className="metric-val">{metrics.resolved}</div>
                <div className="metric-sub">Containment: {metrics.containment_pct}%</div>
              </div>
              <div className="metric-card ok">
                <div className="metric-label">Rescued (Proxy)</div>
                <div className="metric-val">{metrics.rescued}</div>
                <div className="metric-sub">Rescued %: {metrics.rescued_pct}%</div>
              </div>
              <div className="metric-card warn">
                <div className="metric-label">Median Resolve</div>
                <div className="metric-val">{metrics.median_time_to_resolve_min ?? "—"} min</div>
                <div className="metric-sub">From NDR attempted_at</div>
              </div>
              <div className={`metric-card ${metrics.cost_flag_above_10 ? "danger" : "ok"}`}>
                <div className="metric-label">Cost / Rescue</div>
                <div className="metric-val" style={{ color: metrics.cost_flag_above_10 ? "#dc2626" : "#059669" }}>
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

              <div className="table-wrap">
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
                        className={`clickable ${selectedId === c.id ? "selected" : ""}`}
                        onClick={() => {
                          setSelectedId(c.id);
                          setRevealedPii(null);
                          fetchDetail(c.id);
                        }}
                      >
                        <td className="mono" style={{ fontWeight: 600 }}>{c.awb}</td>
                        <td>{c.brand}</td>
                        <td><span className="badge">{c.reason_code}</span></td>
                        <td><span className="badge badge-lang">{c.language}</span></td>
                        <td><span className={`badge badge-${c.state}`}>{c.state}</span></td>
                        <td style={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: "#475569" }}>
                          {c.last_message}
                        </td>
                      </tr>
                    ))}
                    {convs.length === 0 && (
                      <tr><td colSpan={6} style={{ color: "#64748b", textAlign: "center", padding: 20 }}>No conversations yet. Click <strong>Sync TMS</strong> or open <strong>Demo Chat</strong> to start one.</td></tr>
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

                <div className="info-strip">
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
                      <div key={m.id} className={m.direction === "inbound" ? "ops-msg-in" : "ops-msg-out"}>
                        <div style={{ fontSize: 10, color: "#64748b", fontWeight: 600, marginBottom: 2 }}>{m.sender}</div>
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
