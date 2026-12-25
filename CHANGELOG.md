# Changelog

## Unreleased

- New tool `extract_key_fields` (path or text): structured key fields
  (project name, price cap / bid total, deposit, duration,
  qualifications) with evidence lines, parsed submission/opening
  deadlines, and rejection-clause sentences — for deadline reminders
  and one-page summaries without a full check/compare run. Fields that
  were not extracted are absent, never reported as missing. Version
  bumped to 0.2.0 (unreleased; latest GitHub Release is still 0.1.0,
  PyPI pending). README gains a Contributing entry point and an M8ven
  badge placeholder (official badge code pending, not hand-written).

- Audit fixes (external review, 2026-12-17): diff no longer reports a
  risk as resolved when its coverage item became unverifiable or
  vanished (all engine rules mapped, not just two); unverified entries
  merge per coverage item and keep the original finding; same-rule
  findings pair by evidence identity; amendment evidence is labelled
  as such; diff Markdown escapes document-derived text.
- Protocol hardening: notifications (including `initialize`) never get
  replies; request IDs, method, params and initialize fields are
  validated; unknown tools and non-object arguments are protocol
  errors; JSON-RPC batches are handled; deeply nested/oversized frames
  fail one frame instead of killing the server; internal errors no
  longer echo exception text to the host.
- Argument validation: `strict` must be a boolean, unknown arguments
  are rejected, empty enum/section values are errors, compare rejects
  path+text for the same side and now supports mixed path/text sides
  plus `amendment_texts`. `--help` lists all tools.

## 0.1.0 — 2026-12-17

- MCP stdio server (JSON-RPC 2.0, stdlib only) wrapping the
  tenderguard-cn engine: `initialize`, `ping`, `tools/list`, `tools/call`.
- Tools: `check_document` (path or text, role-aware), `compare_documents`
  (tender vs bid, amendments, bid extras, section pinning, strict mode),
  `diff_revisions` (revision risk diff for the clarification loop:
  resolved / newly introduced / persistent / unverifiable, with
  before/after evidence; unverifiable is never reported as resolved),
  `demo` (built-in fictional pair with seeded problems).
- Tool results carry both a Markdown report and `structuredContent`.
- README led by the diff positioning with a real `diff_revisions`
  screenshot (`docs/terminal-diff.png`; demo smoke shot kept as
  `docs/terminal-demo.png`),
  bilingual docs, family links, CONTRIBUTING with redaction rules.
- Agent Skill (`skills/tenderguard-mcp/SKILL.md`): when to call, how to
  report coverage honestly, redaction rules.
