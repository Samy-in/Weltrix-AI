import React, { useState, useEffect } from 'react';
import { Activity, ShieldAlert, Cpu, Terminal, Zap, CheckCircle2, Clock } from 'lucide-react';

function App() {
  const [alerts, setAlerts] = useState([]);
  const [status, setStatus] = useState("Connecting...");

  useEffect(() => {
    // Connect to Backend WebSocket
    const ws = new WebSocket("ws://localhost:8000/ws/internal/alerts");

    ws.onopen = () => {
      setStatus("Connected to AI Engine");
      setAlerts([{
        time: new Date().toLocaleTimeString(),
        risk_level: "INFO",
        message: "AstraOps ML Engine connection established. Awaiting metrics...",
        id: "init",
        metrics: { cpu: 0, latency: 0 }
      }]);
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        setAlerts(prev => [{...data, id: Date.now()}, ...prev].slice(0, 10)); // Keep last 10
      } catch(e) {
        console.error("Failed to parse alert", e);
      }
    };

    ws.onclose = () => {
      setStatus("Disconnected - Reconnecting...");
      setTimeout(() => setStatus("Connecting..."), 3000);
    };

    return () => ws.close();
  }, []);

  return (
    <div className="dashboard-container">
      <header>
        <div className="logo">
          <h1><Zap className="text-accent" /> AstraOps AI</h1>
        </div>
        <div className="badge-live">
          <div className="dot"></div> {status}
        </div>
      </header>

      <div className="grid">
        {/* Left Column: Roadmap & System Vision */}
        <div className="panel">
          <div className="panel-header">
            <Terminal /> Architecture Roadmap & Vision
          </div>
          <p style={{ color: "var(--text-muted)", marginBottom: "1.5rem" }}>
            The AI-driven DevOps intelligence layer for self-healing infrastructure. Here is the blueprint you requested for what needs to be added next:
          </p>

          <ul className="roadmap-list">
            <li className="roadmap-item">
              <CheckCircle2 className="status-icon" />
              <div className="roadmap-content">
                <h4>Phase 1: Observability Foundation (Completed)</h4>
                <p>FastAPI deployed. Exporting `Prometheus` metrics. `Grafana` connected. Simulated load endpoints established.</p>
              </div>
            </li>
            
            <li className="roadmap-item">
              <CheckCircle2 className="status-icon" />
              <div className="roadmap-content">
                <h4>Phase 2: Anomaly Detection (In Progress)</h4>
                <p>Python scraper ingesting metric data. `Isolation Forest` ML model active. WebSocket streaming to this Frontend.</p>
              </div>
            </li>

            <li className="roadmap-item">
              <Clock className="status-icon pending" />
              <div className="roadmap-content">
                <h4>Phase 3: Predictive Scaling (Next)</h4>
                <p>Train Time-Series forecasting model to predict traffic growth 10 minutes ahead of time. Build predictive confidence UI showing future load spikes.</p>
              </div>
            </li>

            <li className="roadmap-item">
              <Clock className="status-icon pending" />
              <div className="roadmap-content">
                <h4>Phase 4: Automation Engine (Future)</h4>
                <p>Integrate Kubernetes Python Client. Write Auto-Replica scaling logic to dynamically scale and restart pods based on real-time risks actively monitored.</p>
              </div>
            </li>
          </ul>
        </div>

        {/* Right Column: Live Alerts Stream */}
        <div className="panel" style={{ background: "rgba(20, 20, 25, 0.8)" }}>
          <div className="panel-header">
            <ShieldAlert color="var(--danger)" /> Live ML Alerts
          </div>
          <p style={{ fontSize: "0.85rem", color: "var(--text-muted)", marginBottom: "1rem" }}>
            Listening to Isolation Forest & Rolling Mean models via WebSocket...
          </p>
          
          <div className="alerts-feed">
            {alerts.length === 0 && <p style={{color: "var(--text-muted)"}}>No anomalies detected. System stable.</p>}
            
            {alerts.map(alert => (
              <div key={alert.id} className={`alert-card ${alert.risk_level === 'INFO' ? 'INFO' : ''}`}>
                <div className="alert-time">{alert.time} • Risk: <strong>{alert.risk_level}</strong></div>
                <div className="alert-msg">{alert.message}</div>
                {alert.metrics && alert.metrics.cpu > 0 && (
                  <div style={{ fontSize: "0.75rem", marginTop: "0.5rem", color: "var(--text-muted)", display: "flex", gap: "15px" }}>
                    <span><Cpu size={12}/> CPU: {alert.metrics.cpu.toFixed(1)}%</span>
                    <span><Activity size={12}/> Latency: {(alert.metrics.latency).toFixed(2)}s</span>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  )
}

export default App;
