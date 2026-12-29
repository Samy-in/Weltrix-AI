import { describe, it, expect, vi, afterEach } from 'vitest';
import { API, apiUrl, wsUrl, apiFetch } from './api';

describe('api base URL helpers', () => {
  it('derives WebSocket URLs from the API base (http→ws)', () => {
    expect(API).toBe('http://localhost:8000');
    expect(wsUrl('/ws/alerts')).toBe('ws://localhost:8000/ws/alerts');
    expect(wsUrl('/ws/metrics/stream')).toBe('ws://localhost:8000/ws/metrics/stream');
  });

  it('builds REST URLs from the same base', () => {
    expect(apiUrl('/api/incidents')).toBe('http://localhost:8000/api/incidents');
  });

  it('returns parsed JSON on ok responses', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ answer: 42 }) });
    vi.stubGlobal('fetch', fetchMock);
    expect(await apiFetch('/api/predictions')).toEqual({ answer: 42 });
    expect(fetchMock).toHaveBeenCalledWith('http://localhost:8000/api/predictions');
  });

  it('throws with status text on non-ok responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 404, statusText: 'Not Found' }));
    await expect(apiFetch('/api/reports/nope')).rejects.toThrow('404 Not Found');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });
});
