'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { formatDuration } = require('../../src/duration');

test('hidden: 59.6 rounds up to 1:00', () => assert.equal(formatDuration(59.6), '1:00'));
test('hidden: 3599.5 rounds up to 1:00:00', () => assert.equal(formatDuration(3599.5), '1:00:00'));
test('hidden: 61 stays 1:01', () => assert.equal(formatDuration(61), '1:01'));
test('hidden: 0 is 0:00', () => assert.equal(formatDuration(0), '0:00'));
test('hidden: 3725 unchanged', () => assert.equal(formatDuration(3725), '1:02:05'));
