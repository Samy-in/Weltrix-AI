import React from 'react';
import { SlidersHorizontal } from 'lucide-react';
import { usePoll } from '../usePoll';
import { apiFetch } from '../api';

// Mirrors backend/automation/scaler.py — kept in sync deliberately so the
// UI shows exactly what the engine enforces. (A /api/policies endpoint that
// reads these from the scaler instance is a natural follow-up.)
const RULES = [
  ['CRITICAL (risk ≥ 80)', 'scale up +2 replicas', 'var(--danger)'],
  ['HIGH (risk 60–80)', 'scale up +1 replica', 'var(--warning)'],
  ['MEDIUM (risk 30–60)', 'health check on all pods (10s cooldown)', 'var(--accent)'],
  ['LOW × 3 consecutive', 'scale down −1 replica', 'var(--success)'],
  ['Cooldown', '30s minimum between scaling actions', 'var(--text-muted)'],
  ['Replica bounds', 'min 2 · max 8 (scale_down never parks at 0)', 'var(--text-muted)'],
  ['Shield denials', 'logged to the audit trail with a denied_by reason', 'var(--text-muted)'],
];

const actionColor = (a) => {
  if (a === 'scale_up') return 'var(--success)';
  if (a === 'scale_down') return 'var(--accent)';
  if (a === 'denied' || a === 'cooldown') return 'var(--warning)';
  return 'var(--text-muted)';
};

const fmtTime = (a) => {
  if (a.occurred_at_str) return a.occurred_at_str;
  if (a.occurred_at) return new Date(a.occurred_at * 1000).toLocaleTimeString('en-US', { hour12: false });
  return '';
};

function Policies() {
  const scaler = usePoll(() => apiFetch('/api/scaler/status'), 5000);
  const pool = usePoll(() => apiFetch('/api/pool/status'), 5000);

  if (scaler.error) {
    return <div className="page-pad muted">API unreachable — {scaler.error}. Is the engine running on port 8000?</div>;
  }
  const s = scaler.data;
  const engine = pool.data?.engine;

  return (
    <div className="page-pad">
      <h2 className="page-title"><SlidersHorizontal size={18} /> Policies</h2>
      <p className="muted">The scaling policy the engine enforces, and the audit trail of every decision — including the ones it was denied.</p>

      <div className="policies-grid">
        <div className="panel">
          <div className="panel-header">Policy rules (enforced by AutoScaler)</div>
          <table className="data-table">
            <tbody>
              {RULES.map(([rule, effect, color]) => (
                <tr key={rule}>
                  <td style={{ color }}>{rule}</td>
                  <td>{effect}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="panel">
          <div className="panel-header">Current state</div>
          {!s && <p className="muted">Loading…</p>}
          {s && (
            <table className="data-table">
              <tbody>
                <tr><td className="muted">Current replicas</td><td>{s.current_replicas}</td></tr>
                <tr>
                  <td className="muted">Cooldown</td>
                  <td style={{ color: s.cooldown_active ? 'var(--warning)' : 'var(--success)' }}>
                    {s.cooldown_active ? 'active' : 'inactive'}
                  </td>
                </tr>
                {s.mode && <tr><td className="muted">Mode</td><td>{s.mode}</td></tr>}
                {s.executor && <tr><td className="muted">Executor</td><td>{s.executor}</td></tr>}
                {engine && engine.current_workers != null && (
                  <tr><td className="muted">Engine workers (scraper pool)</td><td>{engine.current_workers}</td></tr>
                )}
                {pool.data && pool.data.current_workers != null && (
                  <tr><td className="muted">API workers (local pool)</td><td>{pool.data.current_workers}</td></tr>
                )}
              </tbody>
            </table>
          )}
        </div>
      </div>

      <div className="panel" style={{ marginTop: '1rem' }}>
        <div className="panel-header">Decision audit trail (latest 5)</div>
        {!s && <p className="muted">Loading…</p>}
        {s && (s.recent_actions || []).length === 0 && (
          <p className="muted">No scaling decisions recorded yet.</p>
        )}
        {s && (s.recent_actions || []).length > 0 && (
          <table className="data-table">
            <thead>
              <tr>
                <th>time</th><th>action</th><th>replicas</th><th>reason</th><th>denied by</th>
              </tr>
            </thead>
            <tbody>
              {s.recent_actions.map((a, i) => (
                <tr key={a.id ?? i}>
                  <td className="muted">{fmtTime(a)}</td>
                  <td style={{ color: actionColor(a.action) }}>{a.action}</td>
                  <td>
                    {a.from_replicas != null && a.to_replicas != null
                      ? `${a.from_replicas} → ${a.to_replicas}`
                      : '—'}
                  </td>
                  <td className="reason-cell">{a.reason || a.message}</td>
                  <td>{a.denied_by ? <span className="denied-chip">{a.denied_by}</span> : ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

export default Policies;
