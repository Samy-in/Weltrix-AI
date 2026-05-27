import React, { useState, useEffect, useRef } from 'react';
import { Activity, ShieldAlert, Cpu, Zap, Wifi, WifiOff, TrendingUp, MemoryStick, AlertTriangle, Radio } from 'lucide-react';
import MetricsChart from './components/MetricsChart';
import RiskGauge from './components/RiskGauge';
import ModelStatus from './components/ModelStatus';
import AutomationLog from './components/AutomationLog';

function App() {
  const [alerts, setAlerts] = useState([]);
  const [actions, setActions] = useState([]);
  const [status, setStatus] = useState("Connecting...");
  const [connected, setConnected] = useState(false);
  const [metricsData, setMetricsData] = useState([]);
  const [predictions, setPredictions] = useState([]);
  const [riskScore, setRiskScore] = useState(0);
  const [riskLevel, setRiskLevel] = useState("LOW");
  const [currentMetrics, setCurrentMetrics] = useState({ cpu: 0, memory: 0, latency: 0 });
  const [riskForecast, setRiskForecast] = useState("STABLE");
  const [loadShedding, setLoadShedding] = useState(false);
  const [simulationMode, setSimulationMode] = useState(false);
  const [reconnectAttempts, setReconnectAttempts] = useState(0);
  const wsRef = useRef(null);
  const metricsWsRef = useRef(null);

  // Alert & Action WebSocket
  useEffect(() => {
    const connect = () => {
      const ws = new WebSocket("ws://localhost:8000/ws/internal/alerts");
      wsRef.current = ws;

      ws.onopen = () => {
        setStatus("Connected to AI Engine");
        setConnected(true);
        setReconnectAttempts(0);
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === 'action') {
            setActions(prev => [data, ...prev].slice(0, 10));
          } else {
            // Alert
            setAlerts(prev => [{ ...data, id: Date.now() }, ...prev].slice(0, 10));
            if (data.risk_score !== undefined) {
              setRiskScore(data.risk_score);
              setRiskLevel(data.risk_level);
            }
            if (data.load_shedding !== undefined) {
              setLoadShedding(data.load_shedding);
            }
            if (data.simulated) {
              setSimulationMode(true);
            }
          }
        } catch (e) {
          console.error("Failed to parse message", e);
        }
      };

      ws.onclose = () => {
        setStatus("Disconnected — Reconnecting...");
        setConnected(false);
        setReconnectAttempts(prev => prev + 1);
        setTimeout(connect, 3000);
      };

      ws.onerror = () => {
        ws.close();
      };
    };

    connect();
    return () => wsRef.current?.close();
  }, []);

  // Metrics WebSocket
  useEffect(() => {
    const connect = () => {
      const ws = new WebSocket("ws://localhost:8000/ws/metrics/stream");
      metricsWsRef.current = ws;

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === 'metrics') {
            const point = {
              time: new Date(data.timestamp * 1000).toLocaleTimeString('en-US', { hour12: false, hour: '2-digit', minute: '2-digit', second: '2-digit' }),
              cpu: data.cpu,
              memory: data.memory,
              latency: data.latency
            };
            setMetricsData(prev => [...prev, point].slice(-60));
            setCurrentMetrics({ cpu: data.cpu, memory: data.memory, latency: data.latency });
            if (data.risk_score !== undefined) {
              setRiskScore(data.risk_score);
            }
          }
        } catch (e) {
          console.error("Failed to parse metrics", e);
        }
      };

      ws.onclose = () => {
        setTimeout(connect, 3000);
      };

      ws.onerror = () => ws.close();
    };

    connect();
    return () => metricsWsRef.current?.close();
  }, []);

  // Fetch predictions periodically
  useEffect(() => {
    const fetchPredictions = async () => {
      try {
        const res = await fetch('http://localhost:8000/api/predictions');
        const data = await res.json();
        if (data.predictions) {
          setPredictions(data.predictions);
          setRiskForecast(data.risk_forecast || "STABLE");
        }
      } catch (e) { /* API not ready yet */ }
    };

    fetchPredictions();
    const interval = setInterval(fetchPredictions, 10000);
    return () => clearInterval(interval);
  }, []);

  const systemHealthy = riskScore < 30;

  return (
    <div className="dashboard-container">
      <header>
        <div className="logo">
          <h1><Zap className="text-accent" /> Weltrix AI</h1>
        </div>
        <div className="header-right">
          {simulationMode && (
            <div className="badge-sim">
              <Radio size={12} /> Simulation
            </div>
          )}
          <div className={`system-status ${systemHealthy ? 'healthy' : 'anomaly'}`}>
            {systemHealthy ? 'System Healthy' : 'Anomaly Detected'}
          </div>
          <div className={`badge-live ${connected ? '' : 'disconnected'}`}>
            {connected ? <Wifi size={14} /> : <WifiOff size={14} />}
            {connected ? status : `Reconnecting${reconnectAttempts > 0 ? ` (${reconnectAttempts})` : '...'}`}
          </div>
        </div>
      </header>

      {/* Load Shedding Banner */}
      {loadShedding && (
        <div className="load-shedding-banner">
          <AlertTriangle size={16} />
          <span>LOAD SHEDDING ACTIVE — System at capacity. Excess requests being rejected (503).</span>
        </div>
      )}

      {/* Disconnection Banner */}
      {!connected && reconnectAttempts > 2 && (
        <div className="reconnect-banner">
          <WifiOff size={14} />
          <span>Connection lost. Attempting reconnection ({reconnectAttempts})... Ensure the backend is running on port 8000.</span>
        </div>
      )}

      {/* Stats Row */}
      <div className="stats-row">
        <div className="stat-card">
          <div className="stat-icon"><Cpu size={18} color="#5e6ad2" /></div>
          <div className="stat-info">
            <span className="stat-value">{currentMetrics.cpu.toFixed(1)}%</span>
            <span className="stat-label">CPU Usage</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon"><MemoryStick size={18} color="#2ed573" /></div>
          <div className="stat-info">
            <span className="stat-value">{currentMetrics.memory.toFixed(1)}%</span>
            <span className="stat-label">Memory</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon"><Activity size={18} color="#ffa502" /></div>
          <div className="stat-info">
            <span className="stat-value">{currentMetrics.latency.toFixed(3)}s</span>
            <span className="stat-label">Latency</span>
          </div>
        </div>
        <div className="stat-card">
          <div className="stat-icon"><TrendingUp size={18} color={riskForecast === 'STABLE' ? '#2ed573' : riskForecast === 'RISING' ? '#ffa502' : '#ff4757'} /></div>
          <div className="stat-info">
            <span className="stat-value" style={{ color: riskForecast === 'STABLE' ? '#2ed573' : riskForecast === 'RISING' ? '#ffa502' : '#ff4757' }}>
              {riskForecast}
            </span>
            <span className="stat-label">Forecast</span>
          </div>
        </div>
      </div>

      {/* Main Grid */}
      <div className="main-grid">
        {/* Left: Charts + Model Status */}
        <div className="left-column">
          <div className="panel chart-panel">
            <div className="panel-header">
              <Activity size={18} color="#5e6ad2" /> Real-Time Metrics
              {predictions.length > 0 && <span className="prediction-badge">Predictions Active</span>}
            </div>
            <MetricsChart data={metricsData} predictions={predictions} />
          </div>
          <ModelStatus />
        </div>

        {/* Right: Risk Gauge + Alerts + Automation */}
        <div className="right-column">
          <div className="panel gauge-panel">
            <RiskGauge score={riskScore} level={riskLevel} />
          </div>

          <div className="panel alerts-panel">
            <div className="panel-header">
              <ShieldAlert size={18} color="var(--danger)" /> Live ML Alerts
            </div>
            <div className="alerts-feed">
              {alerts.length === 0 && <p className="muted">No anomalies detected. System stable.</p>}
              {alerts.map(alert => (
                <div key={alert.id} className={`alert-card ${alert.risk_level}`}>
                  <div className="alert-time">{alert.time} • <strong>{alert.risk_level}</strong> ({alert.risk_score})</div>
                  <div className="alert-msg">{alert.message}</div>
                  {alert.metrics && (
                    <div className="alert-metrics">
                      <span><Cpu size={11} /> {alert.metrics.cpu?.toFixed(1)}%</span>
                      <span><Activity size={11} /> {alert.metrics.latency?.toFixed(3)}s</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="panel">
            <AutomationLog actions={actions} />
          </div>
        </div>
      </div>
    </div>
  );
}

export default App;
