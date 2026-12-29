// API base for all new surfaces. Override per-environment with:
//   <script>window.WELTRIX_API = 'https://engine.example.com'</script>
// before this module loads (see index.html).
export const API =
  (typeof window !== 'undefined' && window.WELTRIX_API) || 'http://localhost:8000';

export const apiUrl = (path) => `${API}${path}`;

// WebSocket URLs must derive from the same base (http→ws) so LAN/remote
// deployments and WELTRIX_API overrides work for live streams too.
export const wsUrl = (path) => `${API.replace(/^http/, 'ws')}${path}`;

export async function apiFetch(path) {
  const res = await fetch(apiUrl(path));
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}
