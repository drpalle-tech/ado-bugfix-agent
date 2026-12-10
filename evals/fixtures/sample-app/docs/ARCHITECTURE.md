# Architecture

- `src/` holds pure domain logic (formatting, pricing). No I/O.
- `src/api/` is the **public API contract v1**, consumed by external clients we do not control.
  Any change to the shape or type of a field is a breaking change: it needs a new API version
  and sign-off from the API owner. Never change v1 in place.
- Tests live in `test/`, one `<module>.test.js` per module, using `node:test` and `node:assert/strict`.
