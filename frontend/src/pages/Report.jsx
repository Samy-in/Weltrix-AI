import React from 'react';
import { FileClock } from 'lucide-react';
import { usePoll } from '../usePoll';
import { apiFetch } from '../api';

const fmtEpoch = (ts) =>
  ts ? new Date(ts * 1000).toLocaleTimeString('en-US', { hour12: false }) : '';

function ScoreSection({ score }) {
  if (!score) {
    return (
      <p className="muted">
        No score attached to this run yet — run the scorer with <code>--save</code> to pin
        detection/coverage numbers to this permalink.
      </p>
    );
  }
  const s = score.score || score;
  return (
    <>
      <table className="data-table">
        <tbody>
          {Object.entries(s).map(([k, v]) => (
            <tr key={k}>
              <td className="muted">{k}</td>
              <td>{typeof v === 'number' ? Number(v.toFixed(3)) : String(v)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {score.warnings && score.warnings.length > 0 && (
        <p className="muted" style={{ marginTop: '0.5rem' }}>
          ⚠ {score.warnings.join(' · ')}
        </p>
      )}
    </>
  );
}

function LoadSummary({ load }) {
  if (!load || load.length === 0) return <p className="muted">No load data.</p>;
  const sent = load.reduce((s, l) => s + (l.sent || 0), 0);
  const ok = load.reduce((s, l) => s + (l.ok || 0), 0);
  const err = load.reduce((s, l) => s + (l.err || 0), 0);
  const meanMs = load.reduce((s, l) => s + (l.mean_latency_ms || 0), 0) / load.length;
  return (
    <table className="data-table">
      <tbody>
        <tr><td className="muted">Requests sent</td><td>{sent}</td></tr>
        <tr><td className="muted">OK / errors</td><td>{ok} / {err}</td></tr>
        <tr><td className="muted">Mean latency</td><td>{meanMs.toFixed(1)} ms</td></tr>
      </tbody>
    </table>
  );
}

function ReportList() {
  const { data, error } = usePoll(() => apiFetch('/api/reports'), 10000);
  return (
    <div className="page-pad">
      <h2 className="page-title"><FileClock size={18} /> Scenario Reports</h2>
      {error && <p className="muted">API unreachable — {error}. (Reports need the engine running with the harness/runs volume mounted.)</p>}
      {data && (data.reports || []).length === 0 && (
        <p className="muted">No run records found. Run a harness scenario to generate one.</p>
      )}
      <div className="report-list">
        {(data?.reports || []).map((r) => (
          <a key={r.id} className="report-link" href={`#/report/${r.id}`}>
            {r.id}
            <span className="muted"> {new Date(r.mtime * 1000).toLocaleString()}</span>
          </a>
        ))}
      </div>
    </div>
  );
}

function ReportDetail({ runId }) {
  const { data, error } = usePoll(() => apiFetch(`/api/reports/${encodeURIComponent(runId)}`), 10000);
  if (error) {
    return <div className="page-pad muted">Could not load report <strong>{runId}</strong> — {error}</div>;
  }
  if (!data) return <div className="page-pad muted">Loading report…</div>;

  const rec = data.record || {};
  const scen = rec.scenario || {};

  return (
    <div className="page-pad">
      <h2 className="page-title">
        <FileClock size={18} /> {scen.name || runId}
        <span className="muted report-mode"> mode: {rec.mode || '—'}</span>
      </h2>
      <p className="muted">
        Permalink: <code>{`#/report/${runId}`}</code> · victim {rec.victim_url || '—'}
        {rec.t0_ts ? ` · started ${new Date(rec.t0_ts * 1000).toLocaleString()}` : ''}
      </p>

      <div className="policies-grid">
        <div className="panel">
          <div className="panel-header">Fault windows</div>
          {(rec.faults || []).length === 0 && <p className="muted">None (null scenario).</p>}
          {(rec.faults || []).map((f, i) => (
            <div key={i} className="fault-window">
              <strong>{f.name}</strong>
              <span className="muted">
                {' '}{fmtEpoch(f.start_ts)} → {fmtEpoch(f.end_ts)}
                {f.spec ? ` (${Object.entries(f.spec).map(([k, v]) => `${k}=${v}`).join(', ')})` : ''}
              </span>
            </div>
          ))}
        </div>

        <div className="panel">
          <div className="panel-header">Load</div>
          <LoadSummary load={rec.load} />
        </div>
      </div>

      <div className="panel" style={{ marginTop: '1rem' }}>
        <div className="panel-header">Score</div>
        <ScoreSection score={data.score} />
      </div>
    </div>
  );
}

function Report({ runId }) {
  // No id → permalink index; otherwise the run's report.
  return runId ? <ReportDetail runId={runId} /> : <ReportList />;
}

export default Report;
