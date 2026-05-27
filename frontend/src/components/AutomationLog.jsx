import React from 'react';
import { Server, ArrowUpCircle, ArrowDownCircle, HeartPulse, Timer } from 'lucide-react';

function AutomationLog({ actions }) {
  const getActionIcon = (action) => {
    switch (action.action) {
      case 'scale_up': return <ArrowUpCircle size={14} color="#ffa502" />;
      case 'scale_down': return <ArrowDownCircle size={14} color="#2ed573" />;
      case 'health_check': return <HeartPulse size={14} color="#5e6ad2" />;
      case 'cooldown': return <Timer size={14} color="#8b8b9c" />;
      default: return <Server size={14} />;
    }
  };

  const getActionColor = (action) => {
    switch (action.action) {
      case 'scale_up': return 'var(--warning)';
      case 'scale_down': return 'var(--success)';
      case 'health_check': return 'var(--accent)';
      default: return 'var(--text-muted)';
    }
  };

  return (
    <div className="automation-log">
      <div className="panel-header">
        <Server size={18} color="#5e6ad2" /> Auto-Scaling Engine
      </div>
      {actions.length === 0 && (
        <p className="muted" style={{ fontSize: '0.85rem' }}>No scaling actions yet. System within normal parameters.</p>
      )}
      <div className="action-feed">
        {actions.map((action, i) => (
          <div key={i} className={`action-card ${action.action}`}>
            <div className="action-header">
              {getActionIcon(action)}
              <span className="action-time">{action.time}</span>
              <span className="action-type" style={{ color: getActionColor(action) }}>
                {action.action?.replace('_', ' ').toUpperCase()}
              </span>
            </div>
            <div className="action-message">{action.message}</div>
            {action.from_replicas && (
              <div className="action-replicas">
                Pods: {action.from_replicas} → {action.to_replicas}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export default AutomationLog;
