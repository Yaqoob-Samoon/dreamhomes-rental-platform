import test from 'node:test';
import assert from 'node:assert/strict';
import { retrySeconds, secondsLeft } from '../src/auth/retry.js';

test('parses configured delays and HTTP dates', () => {
  assert.equal(retrySeconds(' 17 '), 17);
  assert.equal(retrySeconds('0'), 0);
  assert.equal(retrySeconds('90000'), 90000);
  assert.equal(retrySeconds('Thu, 01 Jan 2026 00:10:00 GMT', Date.UTC(2026, 0)), 600);
});

test('missing and malformed headers use a finite fallback', () => {
  for (const value of [undefined, '', 'oops', '-3', '5.5', '20s', '9'.repeat(50)]) {
    assert.equal(retrySeconds(value), 60);
  }
});

test('independent deadlines round up and catch up after tab suspension', () => {
  assert.equal(secondsLeft(10000, 9500), 1);
  assert.equal(secondsLeft(30000, 9500), 21);
  assert.equal(secondsLeft(10000, 18000), 0);
  assert.equal(secondsLeft(30000, 18000), 12);
});
