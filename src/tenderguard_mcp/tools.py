"""Tool definitions and dispatch for the TenderGuard MCP server.

Thin adapter over the tenderguard-cn engine: every tool runs locally,
reads only the paths the caller passes, and never touches the network.
"""

from __future__ import annotations

import re

from tenderguard import (
    TenderGuardError,
    check_file,
    check_text,
    compare_files,
    compare_texts,
    render_compare_markdown,
    render_markdown,
)
from tenderguard import read_document
from tenderguard.cli import run_demo

ROLES = ["auto", "tender", "bid", "amendment", "report", "template"]

TOOLS = [
    {
        "name": "check_document",
        "description": (
            "Check one Chinese tender/bid document offline with deterministic "
            "rules: rejection-clause scan, amount in figures vs words, "
            "cross-document consistency conflicts, placeholder leftovers, "
            "formal requirements for bids. Every finding cites evidence lines. "
            "Pass a local file path (PDF/DOCX/XLSX/TXT/MD/CSV) or raw text. "
            "Nothing is uploaded. 'Not detected' never means 'missing' — "
            "signatures/seals may live on scanned pages; report that honestly."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Local path to the document to check.",
                },
                "text": {
                    "type": "string",
                    "description": "Raw document text (alternative to path).",
                },
                "role": {
                    "type": "string",
                    "enum": ROLES,
                    "default": "auto",
                    "description": "Document role; auto-detected by default.",
                },
            },
        },
    },
    {
        "name": "compare_documents",
        "description": (
            "Compare a Chinese tender document against a bid document, item "
            "by item: project name/number/lot, bid price vs price cap, amount "
            "in figures vs words, duration, validity, deposit, key personnel, "
            "placeholders. Returns a coverage table plus two-sided evidence. "
            "Optional amendment (clarification) files override deadline/cap "
            "when unambiguous. Runs fully offline; files never leave the "
            "machine. Items marked not-extracted/not-checked are NOT passes."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tender_path": {"type": "string", "description": "Local path to the tender document."},
                "bid_path": {"type": "string", "description": "Local path to the bid document."},
                "tender_text": {"type": "string", "description": "Raw tender text (alternative to tender_path)."},
                "bid_text": {"type": "string", "description": "Raw bid text (alternative to bid_path)."},
                "amendment_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional clarification/amendment file paths.",
                },
                "bid_extra_paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional extra bid-package files (commercial/technical/pricing).",
                },
                "section": {
                    "type": "string",
                    "description": "Pin to one lot/section, e.g. 第一标段.",
                },
                "strict": {
                    "type": "boolean",
                    "default": False,
                    "description": "Treat partial coverage as a failure signal.",
                },
            },
        },
    },
    {
        "name": "diff_revisions",
        "description": (
            "Diff two revisions of a Chinese bid against the tender (and "
            "optional clarification/amendment for the after state): which "
            "risks were resolved, which are newly introduced, which "
            "persist, and which became unverifiable. Built for the "
            "clarification loop — 答疑改了，标书也改了，查清哪些风险消失了，"
            "哪些是刚改出来的。Every item cites before/after evidence "
            "lines. A finding that disappears only because its coverage "
            "became not-extracted/not-checked is reported as unverified, "
            "never as resolved. Runs fully offline."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "tender_path": {"type": "string", "description": "Local path to the tender document."},
                "tender_text": {"type": "string", "description": "Raw tender text (alternative to tender_path)."},
                "bid_before_path": {"type": "string", "description": "Local path to the earlier bid revision."},
                "bid_before_text": {"type": "string", "description": "Raw earlier bid text."},
                "bid_after_path": {"type": "string", "description": "Local path to the revised bid."},
                "bid_after_text": {"type": "string", "description": "Raw revised bid text."},
                "amendment_paths": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Clarification/amendment files applied to the after state only.",
                },
                "amendment_texts": {
                    "type": "array", "items": {"type": "string"},
                    "description": "Raw clarification/amendment texts applied to the after state only.",
                },
                "amendment_applies_to": {
                    "type": "string", "enum": ["after", "both"], "default": "after",
                    "description": "after: amendment lands between revisions; both: amendment already in force for both revisions (bid-only revision loop).",
                },
                "section": {"type": "string", "description": "Pin to one lot/section, e.g. 第一标段."},
                "strict": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "demo",
        "description": (
            "Run the built-in fictional tender/bid pair with seeded problems "
            "(over price cap, figures-vs-words mismatch, duration over, "
            "placeholder). No file needed — use it to verify the server works "
            "and to show users what a report looks like."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
]


class ToolError(Exception):
    """Caller-facing tool failure (returned as isError content)."""


def _require_str(args: dict, key: str) -> str | None:
    value = args.get(key)
    if value is not None and not isinstance(value, str):
        raise ToolError(f"参数 {key} 必须是字符串")
    return value


def _str_list(args: dict, key: str) -> list[str]:
    value = args.get(key) or []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ToolError(f"参数 {key} 必须是字符串数组")
    return value



# --- diff_revisions -------------------------------------------------------
# Findings that merely report an amendment override are context, not risk.
_DIFF_IGNORE_RULES = {"amendment_override"}
_UNVERIFIED_STATUSES = {"not_extracted", "not_checked"}


def _finding_key(finding: dict) -> tuple:
    title = re.sub(r"\d+", "#", finding.get("title", ""))
    return (finding.get("rule") or finding.get("rule_id") or "", title)


def _evidence_lines(finding: dict, result: dict) -> list[dict]:
    """Flatten tender/bid/occurrence evidence with honest side labels."""
    out = []
    tender_src = result.get("tender", {}).get("source")
    for slot, label in (("tender", "招标侧"), ("bid", "投标侧")):
        ev = finding.get(slot)
        if ev:
            side = label
            # Older engines parked bid evidence in the tender slot;
            # trust source_file over the slot name.
            if slot == "tender" and ev.get("source_file") and ev["source_file"] != tender_src:
                side = "投标侧"
            out.append({"side": side, "line": ev.get("line"),
                        "evidence": ev.get("evidence", ""),
                        "source_file": ev.get("source_file")})
    seen = {(e["line"], e["evidence"]) for e in out}
    for occ in finding.get("occurrences", []):
        key = (occ.get("line"), occ.get("evidence", ""))
        if key in seen:
            continue
        seen.add(key)
        out.append({"side": "投标侧", "line": occ.get("line"),
                    "evidence": occ.get("evidence", ""),
                    "source_file": occ.get("source_file")})
    return out


def _diff_item(finding, before, after, before_result, after_result) -> dict:
    return {
        "rule_id": finding.get("rule_id"),
        "rule": finding.get("rule"),
        "severity": finding.get("severity"),
        "title": finding.get("title"),
        "detail": finding.get("detail"),
        "before_evidence": _evidence_lines(before, before_result) if before else [],
        "after_evidence": _evidence_lines(after, after_result) if after else [],
    }



def diff_compare_results(before: dict, after: dict) -> dict:
    """Categorize findings between two compare results.

    Resolved / introduced / persistent by rule identity; a finding
    that vanishes while its coverage item turns unverifiable is
    reported as unverified, never as resolved.
    """
    def grouped(result):
        groups: dict[tuple, list[dict]] = {}
        for f in result.get("findings", []):
            if f.get("rule") in _DIFF_IGNORE_RULES:
                continue
            groups.setdefault(_finding_key(f), []).append(f)
        return groups

    b_groups, a_groups = grouped(before), grouped(after)
    resolved, introduced, persistent = [], [], []
    for key in sorted(set(b_groups) | set(a_groups), key=str):
        b_list, a_list = b_groups.get(key, []), a_groups.get(key, [])
        paired = min(len(b_list), len(a_list))
        for i in range(paired):
            persistent.append(_diff_item(a_list[i], b_list[i], a_list[i], before, after))
        for f in b_list[paired:]:
            resolved.append(_diff_item(f, f, None, before, after))
        for f in a_list[paired:]:
            introduced.append(_diff_item(f, None, f, before, after))

    b_cov = {r["item"]: r for r in before.get("coverage", [])}
    a_cov = {r["item"]: r for r in after.get("coverage", [])}
    unverified = []
    for item, a_row in a_cov.items():
        b_row = b_cov.get(item)
        if a_row["status"] in _UNVERIFIED_STATUSES and b_row \
                and b_row["status"] not in _UNVERIFIED_STATUSES:
            unverified.append({
                "item": item, "label": a_row["label"],
                "before_status": b_row["status_label"],
                "after_status": a_row["status_label"],
                "note": a_row.get("note") or "改版后未抽到/未检查，不能确认已消除",
            })
    # A resolved finding whose coverage item is now unverifiable was
    # not proven fixed — move it to unverified.
    rule_to_items = {
        "total_over_cap": "max_price", "amount_cn_mismatch": "amount_cn",
    }
    still_resolved = []
    for entry in resolved:
        item = rule_to_items.get(entry["rule"])
        if item and a_cov.get(item, {}).get("status") in _UNVERIFIED_STATUSES:
            unverified.append({
                "item": item, "label": a_cov[item]["label"],
                "before_status": "不一致", "after_status": a_cov[item]["status_label"],
                "note": f"「{entry['title']}」改版后未核实，不能算已消除",
            })
        else:
            still_resolved.append(entry)

    return {
        "tool": "tenderguard-mcp diff_revisions",
        "summary": {
            "resolved": len(still_resolved),
            "introduced": len(introduced),
            "persistent": len(persistent),
            "unverified": len(unverified),
            "high_before": before.get("summary", {}).get("high"),
            "high_after": after.get("summary", {}).get("high"),
            "unverified_total_after": sum(
                1 for r in a_cov.values() if r["status"] in _UNVERIFIED_STATUSES),
            "coverage_after": after.get("coverage_status"),
        },
        "resolved": still_resolved,
        "introduced": introduced,
        "persistent": persistent,
        "unverified": unverified,
        "amendment_notes": [
            f["title"] for f in after.get("findings", [])
            if f.get("rule") in _DIFF_IGNORE_RULES
        ],
    }


def _render_diff_markdown(diff: dict) -> str:
    s = diff["summary"]
    lines = [
        "# TenderGuard 改版风险 Diff",
        "",
        "答疑改了，标书也改了。查清哪些风险消失了，哪些是刚改出来的。",
        "",
        f"- 高危：改版前 {s['high_before']} → 改版后 {s['high_after']}",
        f"- 已消除 {s['resolved']} 项；新增 {s['introduced']} 项；"
        f"仍存在 {s['persistent']} 项；未核实 {s['unverified']} 项",
        f"- 改版后覆盖状态：{s['coverage_after']}"
        f"（未抽到/未检查共 {s['unverified_total_after']} 项，不计为通过）",
    ]
    for note in diff["amendment_notes"]:
        lines.append(f"- 答疑覆盖：{note}")

    def section(title, entries, empty):
        lines.extend(["", f"## {title}", ""])
        if not entries:
            lines.append(empty)
        for e in entries:
            lines.append(f"### [{e['severity']}] {e.get('rule_id') or ''} {e['title']}")
            if e.get("detail"):
                lines.append(f"  {e['detail']}")
            for tag, key in (("改版前", "before_evidence"), ("改版后", "after_evidence")):
                for ev in e[key]:
                    src = f"（{ev['source_file']}）" if ev.get("source_file") else ""
                    lines.append(f"  - {tag} {ev['side']}{src}第 {ev['line']} 行：{ev['evidence']}")
            lines.append("")

    section("已消除", diff["resolved"], "无。")
    section("新增（刚改出来的）", diff["introduced"], "无新增风险。")
    section("仍存在", diff["persistent"], "无。")
    lines.extend(["", "## 未核实风险", ""])
    if not diff["unverified"]:
        lines.append("无新增未核实项（存量未抽到/未检查见上方计数，未检出≠不存在）。")
    for u in diff["unverified"]:
        lines.append(f"- {u['label']}：{u['before_status']} → {u['after_status']}；{u['note']}")
    lines.extend(["", "---",
                  "确定性规则离线对照，只报风险变化与证据行；未核实不等于已消除，"
                  "检查结果不能替代对文件原文的审阅。", ""])
    return "\n".join(lines)


def _diff_revisions(args: dict) -> tuple[dict, str]:
    def pick(path_key, text_key, label):
        path, text = _require_str(args, path_key), _require_str(args, text_key)
        if bool(path) == bool(text):
            raise ToolError(f"{label} 需要 {path_key} 与 {text_key} 二选一")
        return path, text

    t_path, t_text = pick("tender_path", "tender_text", "招标文件")
    b_path, b_text = pick("bid_before_path", "bid_before_text", "改版前投标文件")
    a_path, a_text = pick("bid_after_path", "bid_after_text", "改版后投标文件")
    amendment_paths = _str_list(args, "amendment_paths")
    amendment_texts = _str_list(args, "amendment_texts")
    section = _require_str(args, "section")
    strict = bool(args.get("strict", False))
    applies = _require_str(args, "amendment_applies_to") or "after"
    if applies not in ("after", "both"):
        raise ToolError("amendment_applies_to 必须是 after 或 both")

    if t_path and b_path and a_path and not amendment_texts:
        before = compare_files(
            t_path, b_path,
            amendments=amendment_paths if applies == "both" else [],
            section=section, strict=strict)
        after = compare_files(t_path, a_path, amendments=amendment_paths,
                               section=section, strict=strict)
    else:
        tender = t_text or read_document(t_path)
        bid_before = b_text or read_document(b_path)
        bid_after = a_text or read_document(a_path)
        amendments = [(f"答疑{i + 1}", t) for i, t in enumerate(amendment_texts)]
        amendments += [(p, read_document(p)) for p in amendment_paths]
        before = compare_texts(
            tender, bid_before,
            amendments=amendments if applies == "both" else [],
            section=section, strict=strict)
        after = compare_texts(tender, bid_after, amendments=amendments,
                               section=section, strict=strict)
    diff = diff_compare_results(before, after)
    return diff, _render_diff_markdown(diff)


def call_tool(name: str, args: dict) -> tuple[dict, str]:
    """Run a tool; return (structured result, markdown report)."""
    if not isinstance(args, dict):
        raise ToolError("工具参数必须是 JSON 对象")
    try:
        if name == "check_document":
            role = _require_str(args, "role") or "auto"
            if role not in ROLES:
                raise ToolError(f"role 必须是 {ROLES} 之一")
            path, text = _require_str(args, "path"), _require_str(args, "text")
            if bool(path) == bool(text):
                raise ToolError("path 与 text 必须二选一")
            result = check_file(path, role=role) if path else check_text(text, role=role)
            return result, render_markdown(result)
        if name == "compare_documents":
            tender_path = _require_str(args, "tender_path")
            bid_path = _require_str(args, "bid_path")
            tender_text = _require_str(args, "tender_text")
            bid_text = _require_str(args, "bid_text")
            amendments = _str_list(args, "amendment_paths")
            bid_extras = _str_list(args, "bid_extra_paths")
            section = _require_str(args, "section")
            strict = bool(args.get("strict", False))
            if tender_path and bid_path:
                result = compare_files(
                    tender_path, bid_path, amendments=amendments,
                    section=section, strict=strict, bid_extras=bid_extras,
                )
            elif tender_text and bid_text:
                if amendments or bid_extras:
                    raise ToolError("text 模式不支持 amendment_paths/bid_extra_paths，请用文件路径")
                result = compare_texts(tender_text, bid_text, section=section, strict=strict)
            else:
                raise ToolError("需要 tender_path+bid_path，或 tender_text+bid_text")
            return result, render_compare_markdown(result)
        if name == "diff_revisions":
            return _diff_revisions(args)
        if name == "demo":
            result = run_demo()
            markdown = (
                "# TenderGuard 演示（内置虚构样例，非真实项目）\n\n"
                "样例故意埋了超限价、大小写金额不一致、工期超期与占位符。\n\n"
                + render_compare_markdown(result)
            )
            return result, markdown
    except TenderGuardError as exc:
        raise ToolError(str(exc)) from exc
    raise ToolError(f"未知工具：{name}")
