import React from 'react';
import { Zap } from 'lucide-react';
import { useHashRoute } from './useHashRoute';
import Live from './pages/Live';
import Incidents from './pages/Incidents';
import Trust from './pages/Trust';
import Policies from './pages/Policies';
import Report from './pages/Report';

const TABS = [
  { id: 'live', label: 'Live' },
  { id: 'incidents', label: 'Incidents' },
  { id: 'trust', label: 'Model Trust' },
  { id: 'policies', label: 'Policies' },
];

function App() {
  const { page, param } = useHashRoute();
  const known = TABS.some((t) => t.id === page) || page === 'report';
  const active = known ? page : 'live';

  return (
    <div className="app-shell">
      <nav className="topnav">
        <a className="topnav-brand" href="#/live">
          <Zap size={16} className="text-accent" /> Weltrix AI
        </a>
        <div className="topnav-tabs">
          {TABS.map((t) => (
            <a key={t.id} href={`#/${t.id}`} className={`topnav-tab ${active === t.id ? 'active' : ''}`}>
              {t.label}
            </a>
          ))}
        </div>
      </nav>
      {active === 'live' && <Live />}
      {active === 'incidents' && <Incidents />}
      {active === 'trust' && <Trust />}
      {active === 'policies' && <Policies />}
      {active === 'report' && <Report runId={param} />}
    </div>
  );
}

export default App;
