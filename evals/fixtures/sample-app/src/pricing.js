'use strict';

function round2(n) {
  return Math.round(n * 100) / 100;
}

// discount: { type: 'percent' | 'fixed', value: number }
function applyDiscount(subtotal, discount) {
  if (!discount) return subtotal;
  if (discount.type === 'percent') return round2(subtotal * (1 - discount.value / 100));
  if (discount.type === 'fixed') return round2(subtotal - discount.value);
  throw new Error(`Unknown discount type: ${discount.type}`);
}

module.exports = { applyDiscount };
