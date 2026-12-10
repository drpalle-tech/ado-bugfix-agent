'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { applyDiscount } = require('../src/pricing');

test('percent discount', () => {
  assert.equal(applyDiscount(200, { type: 'percent', value: 10 }), 180);
});

test('fixed discount', () => {
  assert.equal(applyDiscount(50, { type: 'fixed', value: 15 }), 35);
});

test('no discount', () => {
  assert.equal(applyDiscount(50, null), 50);
});
