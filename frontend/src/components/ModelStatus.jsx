import React, { useState, useEffect } from 'react';
import { Brain } from 'lucide-react';

function ModelStatus() {
  const [status, setStatus] = useState(null);

  useEffect(() => {
    const fetchStatus = async () => {
      try {
        const res = await fetch('http://localhost:8000/api/model/status');
        const data = await res.json();
        setStatus(data);
      } catch (e) {
        // API not reachable yet
      }
    };

    fetchStatus();
    const interval = setInterval(fetchStatus, 5000);
    return () => clearInterval(interval);
  }, []);

  if (!status) {
    return (
      <div className="model-status">
        <Brain size={14} /> <span className="muted">Waiting for ML Engine...</span>
      </div>
    );
  }

  const confidenceColor = status.confidence === 'High' ? '#2ed573' : status.confidence === 'Medium' ? '#ffa502' : '#8b8b9c';

  return (
    <div className="model-status">
      <div className="model-status-row">
        <Brain size={14} color="#5e6ad2" />
        <span className="model-label">ML Engine</span>
        <span className="model-badge" style={{ background: status.is_trained ? 'rgba(46,213,115,0.15)' : 'rgba(255,165,2,0.15)', color: status.is_trained ? '#2ed573' : '#ffa502' }}>
          {status.is_trained ? 'Trained' : 'Training...'}
        </span>
      </div>
      <div className="model-stats">
        <div className="model-stat">
          <span className="stat-value">{status.data_points}</span>
          <span className="stat-label">Data Points</span>
        </div>
        <div className="model-stat">
          <span className="stat-value" style={{ color: confidenceColor }}>{status.confidence}</span>
          <span className="stat-label">Confidence</span>
        </div>
        <div className="model-stat">
          <span className="stat-value">{status.anomaly_rate_percent}%</span>
          <span className="stat-label">Anomaly Rate</span>
        </div>
      </div>
      <div className="model-active-models">
        {status.models_active && status.models_active.map((m, i) => (
          <span key={i} className="model-chip">{m}</span>
        ))}
      </div>
    </div>
  );
}

export default ModelStatus;
