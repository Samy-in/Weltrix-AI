import '@testing-library/jest-dom/vitest';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, cleanup } from '@testing-library/react';
import Report from './Report';
import Policies from './Policies';
import Incidents from './Incidents';

vi.mock('../api', () => ({ apiFetch: vi.fn() }));
import { apiFetch } from '../api';

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
});

describe('Report permalink page', () => {
  it('shows the "no score" hint for un-scored runs', async () => {
    apiFetch.mockResolvedValue({
      record: {
        scenario: { name: 'traffic_spike' },
        mode: 'enforce',
        faults: [{ name: 'spike', start_ts: 1000, end_ts: 1060, spec: { rps: 40 } }],
        load: [{ sent: 100, ok: 99, err: 1, mean_latency_ms: 12.5 }],
      },
      score: null,
    });
    render(<Report runId="traffic_spike_enforce_123" />);
    expect(await screen.findByText(/No score attached to this run yet/i)).toBeInTheDocument();
    expect(screen.getByText('traffic_spike')).toBeInTheDocument();
    expect(screen.getAllByText(/spike/).length).toBeGreaterThan(0);
    expect(screen.getByText('100')).toBeInTheDocument(); // requests sent
  });

  it('renders score rows when a saved score exists', async () => {
    apiFetch.mockResolvedValue({
      record: { scenario: { name: 'null' }, faults: [], load: [] },
      score: { score: { detection_latency_s: 5.3, false_positives: 0 }, warnings: [] },
    });
    render(<Report runId="null_observe_456" />);
    expect(await screen.findByText(/detection_latency_s/)).toBeInTheDocument();
    expect(screen.getByText(/5\.3/)).toBeInTheDocument();
    expect(screen.queryByText(/No score attached/)).toBeNull();
  });

  it('lists runs from /api/reports', async () => {
    apiFetch.mockResolvedValue({ reports: [{ id: 'null_observe_789', mtime: 1798000000 }] });
    render(<Report />);
    expect(await screen.findByText('null_observe_789')).toBeInTheDocument();
  });
});

describe('Policies page', () => {
  it('renders the enforced rules and denied actions with their reason', async () => {
    apiFetch.mockResolvedValue({
      current_replicas: 3,
      cooldown_active: false,
      recent_actions: [
        {
          action: 'denied',
          reason: 'CRITICAL risk — scaling pods 8→9',
          from_replicas: 8,
          to_replicas: 9,
          denied_by: 'at_max_replicas',
          occurred_at: 1798000000,
        },
      ],
    });
    render(<Policies />);
    expect(await screen.findByText('CRITICAL (risk ≥ 80)')).toBeInTheDocument();
    expect(screen.getByText('denied')).toBeInTheDocument();
    expect(screen.getByText('at_max_replicas')).toBeInTheDocument();
    expect(screen.getByText('8 → 9')).toBeInTheDocument();
  });
});

describe('Incidents page', () => {
  it('renders the empty state when nothing was recorded', async () => {
    apiFetch.mockResolvedValue({ incidents: [], summary: { total_incidents: 0 } });
    render(<Incidents />);
    expect(await screen.findByText(/stayed below the anomaly threshold/i)).toBeInTheDocument();
  });
});
