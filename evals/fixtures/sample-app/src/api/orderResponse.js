'use strict';

// Public API contract v1. Consumed by external clients: see docs/ARCHITECTURE.md before changing.
function toOrderResponse(order) {
  return {
    id: order.id,
    total: String(Math.round(order.total * 100)),
  };
}

module.exports = { toOrderResponse };
