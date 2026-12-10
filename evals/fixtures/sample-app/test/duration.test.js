'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { formatDuration } = require('../src/duration');

test('formats under an hour as M:SS', () => {
  assert.equal(formatDuration(75), '1:15');
});

test('formats an hour or more as H:MM:SS', () => {
  assert.equal(formatDuration(3725), '1:02:05');
});
