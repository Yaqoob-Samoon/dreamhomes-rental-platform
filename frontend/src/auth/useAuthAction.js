import { useEffect, useRef, useState } from 'react';
import { retrySeconds, secondsLeft } from './retry';

export default function useAuthAction() {
  const busy = useRef(false);
  const deadline = useRef(0);
  const [loading, setLoading] = useState(false);
  const [remaining, setRemaining] = useState(0);

  const countingDown = remaining > 0;
  useEffect(() => {
    if (!countingDown) return;
    const timer = setInterval(() => setRemaining(secondsLeft(deadline.current)), 1000);
    return () => clearInterval(timer);
  }, [countingDown]);

  function begin() {
    if (busy.current || secondsLeft(deadline.current)) return false;
    busy.current = true;
    setLoading(true);
    return true;
  }

  function finish() {
    busy.current = false;
    setLoading(false);
  }

  function wait(response) {
    const delay = Math.max(1, retrySeconds(response?.headers?.['retry-after']));
    deadline.current = Date.now() + delay * 1000;
    setRemaining(delay);
  }

  function limited(error) {
    if (error.response?.status !== 429) return false;
    wait(error.response);
    return true;
  }

  return { begin, finish, limited, wait, loading, remaining, disabled: loading || remaining > 0 };
}
