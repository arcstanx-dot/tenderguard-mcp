<div align="center">

# TenderGuard MCP

**English** | [简体中文](README.zh-CN.md)

**答疑改了，标书也改了。查清哪些风险消失了，哪些是刚改出来的。**

*The clarification changed. The bid changed. Know which risks disappeared — and which ones your edit just created.*

[![CI](https://github.com/arcstanx-dot/tenderguard-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/arcstanx-dot/tenderguard-mcp/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-142D46.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0D9488.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-stdio-0D9488.svg)](https://modelcontextprotocol.io)

</div>

Your agent can read a 700-page bid. It will still miss that the price in
figures says ¥1,250,000 while the price in words says ¥1,200,000 — and
that one mismatch can get the whole bid rejected （废标）.

TenderGuard MCP is an [MCP](https://modelcontextprotocol.io) server that
hands that job to deterministic rules instead of vibes. Claude, Codex,
ChatGPT or any MCP host calls four tools; the checks run **fully
offline** on the local machine — no uploads, no API key, no model in the
loop — and every finding cites the exact evidence lines on both sides.

## At a glance

| | |
| --- | --- |
| Version | 0.1.0 (GitHub Release; source install, PyPI pending) |
| Tools | `check_document` · `compare_documents` · `diff_revisions` · `demo` |
| Tests | 26 automated tests; engine has 189 |
| Privacy | Fully offline stdio MCP; no uploads, no API key, no model in the checking loop |
| Machine-readable summary | [`llms.txt`](llms.txt) · [`codemeta.json`](codemeta.json) · [`CITATION.cff`](CITATION.cff) |

![Real diff_revisions run: over-cap risk resolved, figures-vs-words mismatch newly introduced](docs/terminal-diff.png)

*Real run, not a mockup: `diff_revisions` on a fictional clarification loop — cap lowered ¥1.20M → ¥1.15M by amendment, bid revised ¥1.18M → ¥1.14M but the amount in words left stale. Over-cap risk: resolved. Figures-vs-words mismatch: newly introduced. Both with evidence lines.*

## 30-second setup

```bash
# Not on PyPI yet — install from source (pulls the tenderguard-cn engine from PyPI):
pip install "git+https://github.com/arcstanx-dot/tenderguard-mcp.git"
pip install "tenderguard-mcp[all] @ git+https://github.com/arcstanx-dot/tenderguard-mcp.git"  # + PDF/DOCX/XLSX readers
```

Claude Desktop (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "tenderguard": {
      "command": "tenderguard-mcp"
    }
  }
}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.tenderguard]
command = "tenderguard-mcp"
```

Restart the host, then ask: *"Use tenderguard demo to show me what a
report looks like"* — or point it at real files: *"Compare this tender
against our bid and list every high-severity finding with evidence."*

Ready-made configs live in [`examples/`](examples/).

## Tools

| Tool | What it does |
| --- | --- |
| `check_document` | Lint one tender/bid file (path or text): rejection-clause scan, figures-vs-words amounts, consistency conflicts, placeholder leftovers, formal requirements. Role auto-detected. |
| `compare_documents` | Tender vs bid, item by item: name/number/lot, price vs cap, amounts, duration, validity, deposit, key personnel, placeholders — coverage table + two-sided evidence. Supports amendments, extra bid files, lot pinning, strict mode. |
| `diff_revisions` | **Revision risk diff**: earlier vs revised bid against the tender (+ clarification). Reports resolved / newly introduced / persistent / unverifiable risks with before/after evidence. A risk that vanishes only because coverage became not-extracted is unverified, never resolved. |
| `demo` | Built-in fictional tender/bid pair with seeded problems. No file needed; verifies the server end to end. |

Each call returns a human-readable Markdown report **and**
`structuredContent` JSON (summary counts, findings with rule IDs and
evidence, coverage status) so agents can reason over exact numbers
instead of re-parsing prose.

## Why deterministic rules, not just a prompt?

- **Reproducible.** Same file, same findings, every run. A prompt-only
  review samples; rules scan everything.
- **Evidence, not opinion.** Findings quote source lines from both
  documents. Your agent explains and fixes; the engine proves.
- **Honest coverage.** Not-extracted and not-checked items are reported
  as such — never silently counted as passed. "Not detected" never
  means "missing" (signatures may live on scanned pages). Partial
  parsing is flagged, never dressed up as a pass.
- **Private by construction.** Documents are read from local paths and
  checked in-process. The server makes no network calls at all.

> Privacy note: the engine runs locally, but the surrounding agent may
> transmit tool outputs or excerpts to its model provider. For sensitive
> documents, use the standalone
> [TenderGuard-CN CLI](https://github.com/arcstanx-dot/tenderguard-cn)
> unless your agent environment is approved for such data.

## What it checks

Project name/number/lot consistency · bid price vs price cap (budget is
not the cap) · amount in figures vs Chinese uppercase words · duration,
bid validity, deposit · key personnel · placeholder leftovers
（【待填】/XXX/TBD) · rejection clauses （废标条款） · formal requirements
for bids (signature/seal/deviation table detection) · amendment
overrides for deadline and cap, with conflicts escalated to humans
instead of auto-picked · multi-lot guards that refuse cross-lot
comparisons.

Formats: PDF, DOCX, XLSX, TXT, Markdown, CSV. Scanned-image PDFs have no
text layer and are reported as incompletely parsed — never as passed.

## Agent Skill included

[`skills/tenderguard-mcp/SKILL.md`](skills/tenderguard-mcp/SKILL.md)
teaches an agent when to call which tool, how to report coverage
honestly, and the redaction rules for feedback. Drop it into your
agent's skills directory alongside the MCP config.

## The TenderGuard family

- [tenderguard-cn](https://github.com/arcstanx-dot/tenderguard-cn) — the
  engine: CLI + Python library, 189 tests, on PyPI.
- [tenderguard-desktop](https://github.com/arcstanx-dot/tenderguard-desktop) — offline GUI for non-technical bid staff.
- [tenderguard-action](https://github.com/arcstanx-dot/tenderguard-action) — the same checks as a GitHub Action in CI.
- **tenderguard-mcp** (this repo) — the engine as MCP tools for agents.

## Limits, stated plainly

Early release. Some fields may not be extracted from unusual layouts;
scanned pages are not OCR'd; multi-lot comparisons are restricted when
data cannot be isolated. This is a pre-submission mechanical check — it
does not certify compliance, and no report replaces professional human
review of the original documents.

## Development

```bash
pip install -e '.[dev]'
pytest
```

The server is stdlib-only JSON-RPC 2.0 over stdio
(`initialize` / `ping` / `tools/list` / `tools/call`); the only runtime
dependency is `tenderguard-cn`.

## License

MIT
