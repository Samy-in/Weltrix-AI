import React from 'react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceLine, Area, AreaChart } from 'recharts';

function MetricsChart({ data, predictions }) {
  // Merge actual data with predictions for visualization
  const chartData = [...data];
  
  if (predictions && predictions.length > 0) {
    predictions.forEach((pred, i) => {
      chartData.push({
        time: `+${(i + 1) * 5}s`,
        cpu_predicted: pred.cpu?.value,
        cpu_upper: pred.cpu?.upper,
        cpu_lower: pred.cpu?.lower,
        memory_predicted: pred.memory?.value,
        latency_predicted: pred.latency?.value,
        isPrediction: true
      });
    });
  }

  return (
    <div className="metrics-chart-container">
      <div className="chart-section">
        <h4 className="chart-title">CPU & Memory Usage (%)</h4>
        <ResponsiveContainer width="100%" height={200}>
          <AreaChart data={chartData} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
            <defs>
              <linearGradient id="cpuGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#5e6ad2" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#5e6ad2" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="memGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#2ed573" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#2ed573" stopOpacity={0} />
              </linearGradient>
              <linearGradient id="predGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#a855f7" stopOpacity={0.2} />
                <stop offset="95%" stopColor="#a855f7" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="time" stroke="#8b8b9c" fontSize={11} />
            <YAxis stroke="#8b8b9c" fontSize={11} domain={[0, 100]} />
            <Tooltip
              contentStyle={{ background: '#1a1a2e', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '8px' }}
              labelStyle={{ color: '#f0f0f5' }}
            />
            <ReferenceLine y={90} stroke="#ff4757" strokeDasharray="5 5" label={{ value: 'CPU Threshold', position: 'right', fill: '#ff4757', fontSize: 10 }} />
            <Area type="monotone" dataKey="cpu" stroke="#5e6ad2" fill="url(#cpuGradient)" strokeWidth={2} dot={false} name="CPU %" />
            <Area type="monotone" dataKey="memory" stroke="#2ed573" fill="url(#memGradient)" strokeWidth={2} dot={false} name="Memory %" />
            {/* Prediction lines */}
            <Line type="monotone" dataKey="cpu_predicted" stroke="#a855f7" strokeWidth={2} strokeDasharray="5 5" dot={false} name="CPU Predicted" />
            <Area type="monotone" dataKey="cpu_upper" stroke="none" fill="url(#predGradient)" dot={false} name="" />
          </AreaChart>
        </ResponsiveContainer>
      </div>

      <div className="chart-section">
        <h4 className="chart-title">Request Latency (seconds)</h4>
        <ResponsiveContainer width="100%" height={150}>
          <AreaChart data={chartData} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
            <defs>
              <linearGradient id="latGradient" x1="0" y1="0" x2="0" y2="1">
                <stop offset="5%" stopColor="#ffa502" stopOpacity={0.3} />
                <stop offset="95%" stopColor="#ffa502" stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" />
            <XAxis dataKey="time" stroke="#8b8b9c" fontSize={11} />
            <YAxis stroke="#8b8b9c" fontSize={11} />
            <Tooltip
              contentStyle={{ background: '#1a1a2e', border: '1px solid rgba(255,255,255,0.1)', borderRadius: '8px' }}
              labelStyle={{ color: '#f0f0f5' }}
            />
            <ReferenceLine y={2.0} stroke="#ff4757" strokeDasharray="5 5" label={{ value: 'Latency Threshold', position: 'right', fill: '#ff4757', fontSize: 10 }} />
            <Area type="monotone" dataKey="latency" stroke="#ffa502" fill="url(#latGradient)" strokeWidth={2} dot={false} name="Latency (s)" />
            <Line type="monotone" dataKey="latency_predicted" stroke="#a855f7" strokeWidth={2} strokeDasharray="5 5" dot={false} name="Predicted" />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export default MetricsChart;
