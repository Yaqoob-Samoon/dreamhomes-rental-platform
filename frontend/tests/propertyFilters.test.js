import test from 'node:test';
import assert from 'node:assert/strict';
import { EMPTY_PROPERTY_FILTERS, PROPERTY_TYPES, propertyTypeLabel } from '../src/propertyFilters.js';
import { filterParams } from '../src/requests.js';

test('bungalows display a corrected label and preserve the legacy server filter value', () => {
  assert.ok(PROPERTY_TYPES.includes('Banglow'));
  assert.equal(propertyTypeLabel('Banglow'), 'Bungalow');
  assert.equal(propertyTypeLabel('Commercial'), 'Commercial');
  assert.deepEqual(filterParams({ ...EMPTY_PROPERTY_FILTERS, property_type: 'Banglow' }), { property_type: 'Banglow' });
  assert.deepEqual(filterParams(EMPTY_PROPERTY_FILTERS), {});
});
