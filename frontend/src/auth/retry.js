// Axios normalizes header names. Accept delta seconds or a standard HTTP date.
export function retrySeconds(value, now = Date.now()) {
  const raw = String(value ?? '').trim();
  if (/^\d+$/.test(raw)) {
    const seconds = Number(raw);
    if (Number.isSafeInteger(now + seconds * 1000)) return seconds;
  }
  if (/^[A-Za-z]{3}, .+ GMT$/.test(raw)) {
    const delay = Math.ceil((Date.parse(raw) - now) / 1000);
    if (delay >= 0) return delay;
  }
  return 60;
}

export function secondsLeft(deadline, now = Date.now()) {
  return Math.max(0, Math.ceil((deadline - now) / 1000));
}
