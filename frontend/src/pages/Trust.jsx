import React from 'react';
import { Brain, LineChart } from 'lucide-react';
import { usePoll } from '../usePoll';
import { apiFetch } from '../api';

const mapeColor = (m) =>
  m == null ? 'var(--text-muted)' : m < 5 ? 'var(--success)' : m < 15 ? 'var(--warning)' : 'var(--danger)';

function MapeTable({ acc }) {
  const metrics = (acc && acc.metrics) || {};
  const rows = Object.entries(metrics);
  if (rows.length === 0) {
    return (
      <p className="muted">
        No resolved forecast points yet — MAPE fills in as forecasts mature
        (each horizon needs ~25s of samples before it starts resolving).
      </p>
    );
  }
  return (
    <table className="data-table">
      <thead>
        <tr>
          <th>metric</th>
          {[1, 2, 3, 4, 5].map((s) => <th key={s}>step {s}</th>)}
          <th>overall</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([metric, buckets]) => (
          <tr key={metric}>
            <td>{metric}</td>
            {[1, 2, 3, 4, 5].map((s) => {
              const b = buckets[String(s)];
              return (
                <td key={s} style={{ color: mapeColor(b && b.mape) }}>
                  {b ? `${b.mape.toFixed(2)}% (n=${b.n})` : '—'}
                </td>
              );
            })}
            <td style={{ color: mapeColor(buckets.overall && buckets.overall.mape) }}>
              {buckets.overall ? `${buckets.overall.mape.toFixed(2)}% (n=${buckets.overall.n})` : '—'}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Trust() {
  const model = usePoll(() => apiFetch('/api/model/status'), 5000);
  const acc = usePoll(() => apiFetch('/api/forecasts/accuracy'), 30000);

  if (model.error) {
    return <div className="page-pad muted">API unreachable — {model.error}. Is the engine running on port 8000?</div>;
  }
  const status = model.data;

  return (
    <div className="page-pad">
      <h2 className="page-title"><Brain size={18} /> Model Trust</h2>
      <p className="muted">How much to trust the ensemble right now, and how accurate its forecasts have been.</p>

      {!status && <p className="muted">Loading model status…</p>}
      {status && (
        <>
          <div className="stats-row">
            <div className="stat-card">
              <div className="stat-info">
                <span className="stat-value" style={{ color: status.is_trained ? 'var(--success)' : 'var(--warning)' }}>
                  {status.is_trained ? 'Trained' : 'Training…'}
                </span>
                <span className="stat-label">Ensemble state</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-info">
                <span className="stat-value">{status.data_points}</span>
                <span className="stat-label">Data points</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-info">
                <span className="stat-value">{status.confidence}</span>
                <span className="stat-label">Confidence</span>
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-info">
                <span className="stat-value">{status.anomaly_rate_percent}%</span>
                <span className="stat-label">Anomaly rate</span>
              </div>
            </div>
          </div>

          <div className="model-active-models" style={{ justifyContent: 'flex-start' }}>
            {(status.models_active || []).map((m, i) => (
              <span key={i} className="model-chip">{m}</span>
            ))}
          </div>
        </>
      )}

      <div className="panel" style={{ marginTop: '1rem' }}>
        <div className="panel-header">
          <LineChart size={18} color="#5e6ad2" /> Forecast accuracy (MAPE by horizon step)
        </div>
        {acc.error && <p className="muted">Accuracy endpoint unreachable — {acc.error}</p>}
        {acc.data && (
          <>
            <p className="muted" style={{ textAlign: 'left' }}>
              {acc.data.resolved_points} resolved forecast points.
              Percent-error floors: cpu/memory 1%, latency 0.01 (near-zero denominator guard).
              Lower is better; MAPE grows with horizon on noisy metrics — cpu degrades
              steeply by step 5 (a known limitation), so trust short horizons most.
              Memory and latency forecasts are the accurate ones.
            </p>
            <MapeTable acc={acc.data} />
          </>
        )}
        {!acc.data && !acc.error && <p className="muted">Loading accuracy…</p>}
      </div>
    </div>
  );
}

export default Trust;
