// API base for all new surfaces. Override per-environment with:
//   <script>window.WELTRIX_API = 'https://engine.example.com'</script>
// before this module loads (see index.html).
export const API =
  (typeof window !== 'undefined' && window.WELTRIX_API) || 'http://localhost:8000';

export const apiUrl = (path) => `${API}${path}`;

export async function apiFetch(path) {
  const res = await fetch(apiUrl(path));
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json();
}
