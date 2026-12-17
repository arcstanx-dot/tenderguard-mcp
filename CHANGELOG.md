# Changelog

## 0.1.0 (unreleased)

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
