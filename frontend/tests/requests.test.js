import test from 'node:test';
import assert from 'node:assert/strict';
import { createLatestRequest, filterParams, mergeChatMessages, runLatestRead } from '../src/requests.js';

test('a clear-filter read supersedes an in-flight filtered read', () => {
  const manager = createLatestRequest();
  const filtered = manager.start();
  assert.deepEqual(filterParams({ city: 'Karachi', bedrooms: '2', min_rent: '' }), { city: 'Karachi', bedrooms: '2' });
  const cleared = manager.start();
  assert.deepEqual(filterParams({ city: '', bedrooms: '', min_rent: '' }), {});
  assert.equal(filtered.signal.aborted, true);
  assert.equal(filtered.isCurrent(), false);
  assert.equal(cleared.isCurrent(), true);
});

test('obsolete results are ignored even if the transport resolves after cancellation', async () => {
  const manager = createLatestRequest();
  let displayed = '';
  let resolveOld;
  const previous = manager.start();
  const late = new Promise(resolve => { resolveOld = resolve; }).then(result => {
    if (previous.isCurrent()) displayed = result;
  });
  const next = manager.start();
  if (next.isCurrent()) displayed = 'current';
  resolveOld('obsolete');
  await late;
  assert.equal(displayed, 'current');
  manager.cancel();
  assert.equal(next.isCurrent(), false);
});

test('chat history and live frames merge only for the current peer and viewer', () => {
  const message = (id, sender, receiver, read = false) => ({
    id, sender_id: sender, receiver_id: receiver, message: 'test',
    created_at: '2026-01-01T00:00:00Z', is_read: read,
  });
  const previous = [message(3, 7, 1), message(1, 1, 7, true)];
  const incoming = [message(1, 1, 7), message(2, 7, 1), message(4, 9, 1),
    message(5, 7, 9), { type: 'new_notification' }, null];
  const merged = mergeChatMessages(previous, incoming, 1, 7);
  assert.deepEqual(merged.map(m => m.id), [1, 2, 3]);
  assert.equal(merged[0].is_read, true);
  assert.deepEqual(mergeChatMessages(merged, [message(4, 9, 1)], 1, 9).map(m => m.id), [4]);
});

test('latest read ignores late success, error and settling callbacks', async () => {
  const manager = createLatestRequest();
  const calls = [];
  let finishOld;
  const old = runLatestRead(manager,
    () => new Promise(resolve => { finishOld = resolve; }),
    { onSuccess: value => calls.push(value), onError: () => calls.push('old error'), onSettled: () => calls.push('old settled') }
  );
  await Promise.resolve();
  const current = runLatestRead(manager,
    () => Promise.resolve('current'),
    { onSuccess: value => calls.push(value), onError: () => calls.push('current error'), onSettled: () => calls.push('current settled') }
  );
  finishOld('old');
  await Promise.all([old, current]);
  assert.deepEqual(calls, ['current', 'current settled']);
});

test('cancellation before or during an asynchronous read prevents stale updates', async () => {
  const manager = createLatestRequest();
  const calls = [];
  const handlers = {
    onSuccess: () => calls.push('success'),
    onError: () => calls.push('error'),
    onSettled: () => calls.push('settled'),
  };
  const beforeStart = runLatestRead(manager, () => { calls.push('started'); }, handlers);
  manager.cancel();
  await beforeStart;
  let rejectRead;
  const during = runLatestRead(manager, () => new Promise((_, reject) => { rejectRead = reject; }), handlers);
  await Promise.resolve();
  manager.cancel();
  rejectRead(new Error('late error'));
  await during;
  assert.deepEqual(calls, []);
});

test('current synchronous transport failure is handled after the caller returns', async () => {
  const manager = createLatestRequest();
  const calls = [];
  const pending = runLatestRead(manager, () => { throw new Error('offline'); }, {
    onSuccess: () => calls.push('success'),
    onError: error => calls.push(error.message),
    onSettled: () => calls.push('settled'),
  });
  assert.deepEqual(calls, []);
  await pending;
  assert.deepEqual(calls, ['offline', 'settled']);
});
