import { jwtDecode } from 'jwt-decode';
import { useSyncExternalStore } from 'react';

let revision = 0;
let expiryTimer;
const listeners = new Set();

function syncSession() {
  clearTimeout(expiryTimer);
  const token = localStorage.getItem('token');
  if (token) {
    let expires = 0;
    try {
      expires = jwtDecode(token).exp * 1000;
    } catch {
      // Treat unreadable credentials as expired.
    }
    const delay = expires - Date.now();
    if (Number.isFinite(delay) && delay > 0) {
      expiryTimer = setTimeout(syncSession, Math.min(delay, 2147483647));
    } else {
      localStorage.removeItem('token');
    }
  }
  revision++;
  listeners.forEach(listener => listener());
}

syncSession();
window.addEventListener('storage', event => {
  if (event.key === 'token' || event.key === null) syncSession();
});

function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useSessionRevision() {
  return useSyncExternalStore(subscribe, () => revision);
}

export function saveSession(token) {
  localStorage.setItem('token', token);
  syncSession();
}

// A delayed response from a previous login must not clear a newer session.
export function clearSession(expected = localStorage.getItem('token')) {
  if (expected && localStorage.getItem('token') === expected) {
    localStorage.removeItem('token');
    syncSession();
  }
}
