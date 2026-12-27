import test from 'node:test';
import assert from 'node:assert/strict';
import { allowed, command, decisionReason, karachiDate, mergeNotifications, notificationPath, requestError } from '../src/workflows.js';

const row = { id: 9, property_id: 7, version: 4 };

test('only versioned server actions can generate requests', () => {
  for (const version of [0, undefined, '1', -1, 2.5]) {
    assert.throws(() => command('application', { ...row, version, actions: ['approve'] }, 'approve'));
  }
  assert.throws(() => command('rental', { ...row, actions: ['cancel'] }, 'confirm'));
  assert.equal(allowed({ ...row, actions: [] }, 'renew'), false);
});

test('approval, rejection and withdrawal use distinct versioned commands', () => {
  for (const action of ['approve', 'reject', 'withdraw']) {
    const request = command('application', { ...row, actions: [action] }, action);
    assert.equal(request.method, 'put');
    assert.equal(request.url, '/applications/9/' + (action === 'withdraw' ? 'withdraw' : 'status'));
    assert.deepEqual(request.data, action === 'withdraw' ? { version: 4 } : { version: 4, status: { approve: 'APPROVED', reject: 'REJECTED' }[action] });
  }
  assert.match(decisionReason({ status: 'REJECTED', decision_reason: 'PROPERTY_TERMS_CHANGED' }), /listing changed/);
  assert.match(decisionReason({ status: 'WITHDRAWN', decision_reason: 'APPLICANT_WITHDRAWAL' }), /withdrew/);
});

test('both acknowledgments send only the observed rental version, cancellation needs a reason', () => {
  const rental = { ...row, actions: ['confirm', 'complete', 'cancel'] };
  for (const action of ['confirm', 'complete']) {
    assert.deepEqual(command('rental', rental, action, { tenant_id: 5 }), {
      method: 'put', url: '/rentals/9/' + action, data: { version: 4 },
    });
  }
  assert.throws(() => command('rental', rental, 'cancel', { reason: '   ' }));
  assert.deepEqual(command('rental', rental, 'cancel', { reason: '  Changed plans  ' }).data, {
    version: 4, reason: 'Changed plans',
  });
});

test('verified review belongs to the specific rental cycle', () => {
  const rental = { ...row, actions: ['review'] };
  const review = { rating: '4', comment: 'Good', verification: 'VERIFIED', rental_id: 2 };
  assert.deepEqual(command('rental', rental, 'review', review), {
    method: 'post', url: '/properties/7/reviews',
    data: { rental_id: 9, version: 4, rating: 4, comment: 'Good' },
  });
  assert.throws(() => command('rental', rental, 'review', { ...review, rating: 6 }));
  assert.throws(() => command('rental', { ...rental, actions: [] }, 'review', review));
});

test('property lifecycle uses query versions, including deletion', () => {
  for (const action of ['delete', 'renew', 'submit']) {
    const req = command('property', { ...row, actions: [action] }, action);
    assert.deepEqual(req.params, { version: 4 });
    assert.equal(req.method, action === 'delete' ? 'delete' : 'put');
    assert.equal(req.url, '/properties/9' + (action === 'delete' ? '' : '/' + action));
  }
});

test('reconnected inbox merges overlapping frames without resurrecting unread state', () => {
  const item = { id: 4, is_read: false };
  const current = mergeNotifications([item], [item, { id: 5, is_read: false }]);
  const read = mergeNotifications(current, [{ ...item, is_read: true }]);
  const synced = mergeNotifications(read, [item, item, { id: 2, is_read: true }, null]);
  assert.deepEqual(synced.map(n => n.id), [5, 4, 2]);
  assert.equal(synced.filter(n => !n.is_read).length, 1);
});

test('business links route to private history when public listing is unavailable', () => {
  for (const [type, tab] of [['APPLICATION_STATUS', 'applications'], ['RENTAL_STATUS', 'rentals'],
    ['NEW_APPLICATION', 'applications'], ['PROPERTY_REJECTED', 'properties'], ['NEW_REVIEW', 'properties']]) {
    assert.equal(notificationPath({ type, related_id: 7 }, 'LANDLORD'), '/dashboard?tab=' + tab + '&property=7');
  }
  assert.equal(notificationPath({ type: 'PROPERTY_REVIEW', related_id: 7 }, 'ADMIN'), '/admin');
});

test('Karachi date boundary and safe conflict messages', () => {
  assert.equal(karachiDate(new Date('2030-12-31T18:59:59Z')), '2030-12-31');
  assert.equal(karachiDate(new Date('2030-12-31T19:00:00Z')), '2031-01-01');
  assert.match(requestError({ response: { status: 409 } }), /not repeated/);
  assert.doesNotMatch(requestError({ response: { status: 500, data: { detail: 'private' } } }), /private/);
});
