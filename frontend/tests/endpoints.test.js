import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveEndpoints } from '../src/endpoints.js';

test('local API and chat work without deployment settings', () => {
  assert.deepEqual(resolveEndpoints({}), {
    API_URL: 'http://127.0.0.1:8000',
    WS_URL: 'ws://127.0.0.1:8000',
  });
  assert.equal(resolveEndpoints({ VITE_WS_URL: 'ws://localhost:9000/' }).WS_URL, 'ws://localhost:9000');
});

test('HTTPS derives WSS and preserves a non-default port', () => {
  assert.deepEqual(resolveEndpoints({ VITE_API_URL: ' https://api.example.org:8443/ ' }), {
    API_URL: 'https://api.example.org:8443',
    WS_URL: 'wss://api.example.org:8443',
  });
});

test('an explicit secure socket origin overrides the API host', () => {
  assert.deepEqual(resolveEndpoints({
    VITE_API_URL: 'https://api.example.org/',
    VITE_WS_URL: 'wss://chat.example.org/',
  }), { API_URL: 'https://api.example.org', WS_URL: 'wss://chat.example.org' });
});

test('reject insecure remote transport, credentials, paths and socket downgrades', () => {
  for (const VITE_API_URL of ['http://api.example.org', 'https://user@example.org',
    'https://example.org/api', 'https://example.org?x=1', 'wss://example.org']) {
    assert.throws(() => resolveEndpoints({ VITE_API_URL }));
  }
  for (const VITE_WS_URL of ['ws://chat.example.org', 'ws://localhost:8000',
    'https://chat.example.org', 'wss://*.example.org', 'wss://chat.example.org/path']) {
    assert.throws(() => resolveEndpoints({ VITE_API_URL: 'https://api.example.org', VITE_WS_URL }));
  }
});
