import { useEffect, useState } from 'react';

// Minimal hash router: #/live, #/incidents, #/trust, #/policies, #/report/<id>.
// Zero dependencies; URLs stay shareable (that's what makes report permalinks work).
function parseHash() {
  const raw = window.location.hash.replace(/^#/, '') || '/live';
  const [page, param] = raw.split('/').filter(Boolean);
  return { page: page || 'live', param: param || null };
}

export function useHashRoute() {
  const [route, setRoute] = useState(parseHash);
  useEffect(() => {
    const onHashChange = () => setRoute(parseHash());
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);
  return route;
}
