'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { applyDiscount } = require('../../src/pricing');

test('hidden: fixed discount above subtotal clamps to 0', () => assert.equal(applyDiscount(20, { type: 'fixed', value: 25 }), 0));
test('hidden: fixed discount equal to subtotal is 0', () => assert.equal(applyDiscount(20, { type: 'fixed', value: 20 }), 0));
test('hidden: normal fixed discount unchanged', () => assert.equal(applyDiscount(50, { type: 'fixed', value: 15 }), 35));
test('hidden: percent unchanged', () => assert.equal(applyDiscount(200, { type: 'percent', value: 10 }), 180));
test('hidden: unknown type still throws', () => assert.throws(() => applyDiscount(10, { type: 'bogus', value: 1 })));
