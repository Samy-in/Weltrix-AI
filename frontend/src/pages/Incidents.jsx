import React from 'react';
import { Siren } from 'lucide-react';
import { usePoll } from '../usePoll';
import { apiFetch } from '../api';

function PhaseTimeline({ phases }) {
  if (!phases || phases.length === 0) {
    return <p className="muted phase-empty">No phases recorded.</p>;
  }
  return (
    <div className="phase-timeline">
      {phases.map((p, i) => (
        <div key={i} className="phase-item">
          <span className={`phase-dot phase-${String(p.phase).toLowerCase().replace(/[^a-z]+/g, '_')}`} />
          <div className="phase-body">
            <div className="phase-head">
              <strong>{p.phase}</strong>
              <span className="muted">{p.time}</span>
            </div>
            {p.detail && <div className="phase-detail">{p.detail}</div>}
          </div>
        </div>
      ))}
    </div>
  );
}

function Incidents() {
  const { data, error } = usePoll(() => apiFetch('/api/incidents'), 5000);

  if (error) {
    return <div className="page-pad muted">API unreachable — {error}. Is the engine running on port 8000?</div>;
  }
  if (!data) return <div className="page-pad muted">Loading incidents…</div>;

  const incidents = data.incidents || [];
  const activeCount = incidents.filter((i) => i.status === 'ACTIVE').length;

  return (
    <div className="page-pad">
      <h2 className="page-title"><Siren size={18} /> Incidents</h2>
      <p className="muted">
        {activeCount > 0
          ? `${activeCount} active · ${incidents.length - activeCount} resolved`
          : 'No active incidents'}
        {' '}(latest 10)
      </p>

      {incidents.length === 0 && (
        <p className="muted">Nothing recorded yet — the system has stayed below the anomaly threshold.</p>
      )}

      <div className="incident-list">
        {incidents.map((inc) => (
          <div key={inc.id} className={`panel incident-card ${inc.status === 'ACTIVE' ? 'incident-active' : ''}`}>
            <div className="incident-head">
              <span className={`incident-status ${inc.status === 'ACTIVE' ? 'active' : 'resolved'}`}>
                {inc.status}
              </span>
              <strong>#{inc.id}</strong>
              <span className="muted">started {inc.start_time_str}</span>
              {inc.duration_seconds != null && (
                <span className="muted">· {inc.duration_seconds.toFixed(1)}s</span>
              )}
              <span className={`risk-chip ${String(inc.peak_risk_level).toLowerCase()}`}>
                {inc.peak_risk_level} {inc.peak_risk_score?.toFixed?.(1) ?? inc.peak_risk_score}
              </span>
            </div>
            {inc.trigger && <div className="incident-trigger">{inc.trigger}</div>}
            <PhaseTimeline phases={inc.phases} />
          </div>
        ))}
      </div>
    </div>
  );
}

export default Incidents;
