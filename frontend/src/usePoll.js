import { useEffect, useRef, useState } from 'react';

// Poll an async loader on an interval; surfaces data + last error.
export function usePoll(fn, interval = 5000) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const fnRef = useRef(fn);

  useEffect(() => {
    fnRef.current = fn;
  });

  useEffect(() => {
    let alive = true;
    const run = async () => {
      try {
        const result = await fnRef.current();
        if (alive) {
          setData(result);
          setError(null);
        }
      } catch (e) {
        if (alive) setError(String(e.message || e));
      }
    };
    run();
    const id = setInterval(run, interval);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [interval]);

  return { data, error };
}
