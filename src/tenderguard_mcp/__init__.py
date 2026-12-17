"""TenderGuard MCP: give your AI agent a deterministic bid-document linter.

Wraps the offline tenderguard-cn engine as an MCP stdio server so Claude,
Codex, ChatGPT and other MCP hosts can check Chinese tender/bid documents
locally — no uploads, no API key, every finding backed by evidence lines.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
