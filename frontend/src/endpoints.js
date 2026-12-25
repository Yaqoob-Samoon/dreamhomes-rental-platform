function origin(value, secure, local) {
  const input = value.trim();
  if (!/^[a-z]+:\/\/(?:[a-zA-Z0-9.-]+|\[::1\])(?::[0-9]+)?\/?$/.test(input)) {
    throw new Error('Expected a server origin without paths or credentials');
  }
  const url = new URL(input);
  const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (url.protocol !== secure && !(loopback && url.protocol === local)) {
    throw new Error(`Expected ${secure} outside local development`);
  }
  return url.origin;
}

export function resolveEndpoints({ VITE_API_URL, VITE_WS_URL }) {
  const API_URL = origin(VITE_API_URL || 'http://127.0.0.1:8000', 'https:', 'http:');
  const WS_URL = VITE_WS_URL
    ? origin(VITE_WS_URL, 'wss:', 'ws:')
    : API_URL.replace(/^http/, 'ws');
  if (API_URL.startsWith('https:') && !WS_URL.startsWith('wss:')) {
    throw new Error('HTTPS requires a secure WebSocket connection');
  }
  return { API_URL, WS_URL };
}
