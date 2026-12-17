# Contributing to tenderguard-mcp

Thanks for helping make agent-side bid checking more reliable.

## Ground rules

- **Deterministic first.** Checks belong in the
  [tenderguard-cn](https://github.com/arcstanx-dot/tenderguard-cn)
  engine as rules with tests. This repo is a thin MCP adapter: protocol
  handling, tool schemas, result shaping. No model calls, no network
  calls, no telemetry — ever.
- **Honest coverage.** Never present "not detected" as "missing", and
  never let a partial parse look like a pass. If a change affects
  coverage reporting, say so in the PR.
- **Real tests.** New behaviour needs a test that exercises the real
  stdio protocol or the real engine. Mock-only tests don't count as
  verification.

## Redaction red lines (issues, PRs, fixtures)

Bid documents are sensitive. **Never** attach or paste:

- real tender/bid documents, in whole or in part;
- real project names, tender numbers, company names, or prices;
- personal data: names with ID numbers, phone numbers, signatures,
  seals, certificates;
- screenshots or logs containing any of the above.

Use fictional samples (like the built-in `demo` pair) or minimal
synthetic reproductions with invented names and amounts. A PR or issue
containing unredacted material will be closed and the content removed.

## Development

```bash
pip install -e '.[dev]'
pytest
```

Manual smoke test (real stdio handshake):

```bash
printf '%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"smoke","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"demo","arguments":{}}}' \
  | tenderguard-mcp
```

## Pull requests

- One change per PR; describe what changed and how you verified it
  (test output, smoke run).
- Update `CHANGELOG.md` under the unreleased section.
- README claims must match tested behaviour — no aspirational features.
