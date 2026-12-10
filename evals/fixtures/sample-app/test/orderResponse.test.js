'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { toOrderResponse } = require('../src/api/orderResponse');

test('v1 contract: total is a string of cents', () => {
  assert.deepEqual(toOrderResponse({ id: 'A1', total: 12.5 }), { id: 'A1', total: '1250' });
});
