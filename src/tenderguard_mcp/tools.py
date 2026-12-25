"""Tool definitions and dispatch for the TenderGuard MCP server.

Thin adapter over the tenderguard-cn engine: every tool runs locally,
reads only the paths the caller passes, and never touches the network.
"""

from __future__ import annotations

import re
from pathlib import Path

from tenderguard import (
    TenderGuardError,
    check_file,
    check_text,
    compare_texts,
    render_compare_markdown,
    render_markdown,
)
from tenderguard.cli import run_demo
from tenderguard.extract import (
    extract_dates,
    extract_key_info,
    scan_rejection_clauses,
)
from tenderguard.readers import read_document_with_meta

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
            "additionalProperties": False,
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
            "additionalProperties": False,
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
                "amendment_texts": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional raw clarification/amendment texts.",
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
            "additionalProperties": False,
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
        "name": "extract_key_fields",
        "description": (
            "Extract the key fields of one Chinese tender/bid document as "
            "structured data with evidence lines: project name, price cap / "
            "bid total, deposit, duration, qualification requirements, plus "
            "parsed submission/opening deadlines and rejection-clause "
            "sentences. Use it to build a deadline reminder or a one-page "
            "summary without a full check/compare run. A field that is not "
            "in the result was not extracted — that never proves it is "
            "missing from the document; say so honestly. Runs fully offline."
        ),
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Local path to the document.",
                },
                "text": {
                    "type": "string",
                    "description": "Raw document text (alternative to path).",
                },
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
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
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
    value = args.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ToolError(f"参数 {key} 必须是字符串数组")
    return value


def _require_bool(args: dict, key: str) -> bool:
    value = args.get(key, False)
    if not isinstance(value, bool):
        raise ToolError(f"参数 {key} 必须是布尔值")
    return value


def _section(args: dict) -> str | None:
    section = _require_str(args, "section")
    if section is not None and not section.strip():
        raise ToolError("参数 section 不能为空字符串")
    return section


_ALLOWED_KEYS = {
    tool["name"]: set(tool["inputSchema"].get("properties", {})) for tool in TOOLS
}


def _reject_unknown_keys(name: str, args: dict) -> None:
    unknown = sorted(set(args) - _ALLOWED_KEYS.get(name, set()))
    if unknown:
        raise ToolError(
            f"工具 {name} 不接受参数：{', '.join(unknown)}"
            f"（可用参数：{', '.join(sorted(_ALLOWED_KEYS.get(name, set()))) or '无'}）"
        )


def _read_side(path: str | None, text: str | None, label: str,
               text_source: str) -> tuple[str, str, dict | None]:
    """Resolve one document side to (text, source name, parse meta)."""
    if bool(path) == bool(text):
        raise ToolError(f"{label} 需要文件路径与文本二选一（不能都给或都不给）")
    if text:
        return text, text_source, None
    p = Path(path)
    body, meta = read_document_with_meta(p)
    return body, p.name, meta


def _read_optional_files(paths: list[str]) -> list[tuple]:
    """Amendment/extra files: unreadable ones mark coverage partial
    (mirrors engine compare_files) instead of aborting the whole run."""
    out = []
    for path in paths:
        p = Path(path)
        try:
            body, meta = read_document_with_meta(p)
        except TenderGuardError:
            body, meta = "", {"format": p.suffix.lstrip("."), "pages": None}
        out.append((p.name, body, meta))
    return out



# --- diff_revisions -------------------------------------------------------
# Findings that merely report an amendment override are context, not risk.
_DIFF_IGNORE_RULES = {"amendment_override"}
_UNVERIFIED_STATUSES = {"not_extracted", "not_checked"}


def _finding_key(finding: dict) -> tuple:
    title = re.sub(r"\d+", "#", finding.get("title", ""))
    return (finding.get("rule") or finding.get("rule_id") or "", title)


def _evidence_lines(finding: dict, result: dict) -> list[dict]:
    """Flatten tender/bid/occurrence evidence with honest side labels."""
    bid_sources = {result.get("bid", {}).get("source")}
    bid_sources |= {e.get("source") for e in result.get("bid_extras", [])}
    amendment_sources = {e.get("source") for e in result.get("amendments", [])}
    amendment_sources |= {e.get("source") for e in result.get("excluded_amendments", [])}

    def side_for(slot_label: str, source_file) -> str:
        # The engine parks bid evidence in the tender slot for the
        # figures-vs-words check; trust a known source over the slot.
        # An unknown source keeps the slot label — "not the tender
        # file" does not prove "bid side" (amendments are neither).
        if source_file and source_file in amendment_sources:
            return "答疑侧"
        if source_file and source_file in bid_sources:
            return "投标侧"
        return slot_label

    out = []
    for slot, label in (("tender", "招标侧"), ("bid", "投标侧")):
        ev = finding.get(slot)
        if ev:
            out.append({"side": side_for(label, ev.get("source_file")),
                        "line": ev.get("line"),
                        "evidence": ev.get("evidence", ""),
                        "source_file": ev.get("source_file")})
    seen = {(e["side"], e["source_file"], e["line"], e["evidence"]) for e in out}
    for occ in finding.get("occurrences", []):
        entry = {"side": side_for("投标侧", occ.get("source_file")),
                 "line": occ.get("line"),
                 "evidence": occ.get("evidence", ""),
                 "source_file": occ.get("source_file")}
        key = (entry["side"], entry["source_file"], entry["line"], entry["evidence"])
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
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



# Engine rule -> coverage item it is verified by. A resolved finding
# whose item is unverifiable (or missing) after the revision was not
# proven fixed. Suffix patterns cover the *_mismatch / *_not_detected
# families; explicit entries cover the rest of the engine's rules.
_RULE_TO_ITEM = {
    "total_over_cap": "max_price",
    "total_over_budget": "max_price",
    "amount_cn_mismatch": "amount_cn",
    "duration_over": "duration",
    "validity_short": "validity",
    "bid_placeholders": "placeholders",
}


def _rule_item(rule: str | None) -> str | None:
    if not rule:
        return None
    if rule in _RULE_TO_ITEM:
        return _RULE_TO_ITEM[rule]
    for suffix in ("_mismatch", "_not_detected"):
        if rule.endswith(suffix):
            return rule[: -len(suffix)]
    return None


def _pair_group(b_list: list[dict], a_list: list[dict], before: dict, after: dict):
    """Pair same-rule findings by evidence identity, not array order.

    Exact evidence-text matches pair first (a surviving finding keeps
    its identity even if a sibling was deleted); leftovers pair in
    order, then surplus before/after items are resolved/introduced.
    """
    def evidence_key(finding, result):
        return tuple(sorted(
            (e["side"], e["evidence"]) for e in _evidence_lines(finding, result)
        ))

    a_keys = [evidence_key(f, after) for f in a_list]
    used: set[int] = set()
    pairs, b_left = [], []
    for b in b_list:
        key = evidence_key(b, before)
        match = next(
            (i for i, k in enumerate(a_keys) if i not in used and k and k == key),
            None,
        )
        if match is None:
            b_left.append(b)
        else:
            used.add(match)
            pairs.append((b, a_list[match]))
    a_left = [f for i, f in enumerate(a_list) if i not in used]
    paired = min(len(b_left), len(a_left))
    pairs.extend(zip(b_left[:paired], a_left[:paired]))
    return pairs, b_left[paired:], a_left[paired:]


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
        pairs, b_left, a_left = _pair_group(
            b_groups.get(key, []), a_groups.get(key, []), before, after)
        for b_f, a_f in pairs:
            persistent.append(_diff_item(a_f, b_f, a_f, before, after))
        for f in b_left:
            resolved.append(_diff_item(f, f, None, before, after))
        for f in a_left:
            introduced.append(_diff_item(f, None, f, before, after))

    b_cov = {r["item"]: r for r in before.get("coverage", [])}
    a_cov = {r["item"]: r for r in after.get("coverage", [])}
    # One unverified entry per degraded coverage item; findings moved
    # out of resolved attach to that entry instead of double-counting.
    unverified_by_item: dict[str, dict] = {}
    for item, a_row in a_cov.items():
        b_row = b_cov.get(item)
        if a_row["status"] in _UNVERIFIED_STATUSES and b_row \
                and b_row["status"] not in _UNVERIFIED_STATUSES:
            unverified_by_item[item] = {
                "item": item, "label": a_row["label"],
                "before_status": b_row["status_label"],
                "after_status": a_row["status_label"],
                "note": a_row.get("note") or "改版后未抽到/未检查，不能确认已消除",
                "findings": [],
            }
    still_resolved = []
    for entry in resolved:
        item = _rule_item(entry["rule"])
        a_row = a_cov.get(item) if item else None
        if item and (a_row is None or a_row["status"] in _UNVERIFIED_STATUSES):
            bucket = unverified_by_item.setdefault(item, {
                "item": item,
                "label": a_row["label"] if a_row else item,
                "before_status": "不一致",
                "after_status": a_row["status_label"] if a_row else "覆盖项缺失",
                "note": "改版后未核实，不能算已消除",
                "findings": [],
            })
            bucket["findings"].append({
                "rule_id": entry.get("rule_id"),
                "rule": entry.get("rule"),
                "severity": entry.get("severity"),
                "title": entry.get("title"),
                "before_evidence": entry.get("before_evidence", []),
            })
        else:
            still_resolved.append(entry)
    unverified = list(unverified_by_item.values())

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


_MD_SPECIALS = re.compile(r"([\\`*_\[\]()#!<>|])")


def _md(text) -> str:
    """Escape document-derived text so evidence cannot inject Markdown
    structure (headings, images, links) into the report."""
    flat = " ".join(str(text if text is not None else "").splitlines())
    return _MD_SPECIALS.sub(r"\\\1", flat)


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
        lines.append(f"- 答疑覆盖：{_md(note)}")

    def section(title, entries, empty):
        lines.extend(["", f"## {title}", ""])
        if not entries:
            lines.append(empty)
        for e in entries:
            lines.append(
                f"### [{e.get('severity') or '未分级'}] "
                f"{e.get('rule_id') or ''} {_md(e.get('title'))}")
            if e.get("detail"):
                lines.append(f"  {_md(e['detail'])}")
            for tag, key in (("改版前", "before_evidence"), ("改版后", "after_evidence")):
                for ev in e[key]:
                    src = f"（{_md(ev['source_file'])}）" if ev.get("source_file") else ""
                    where = f"第 {ev['line']} 行" if ev.get("line") else "行号不明"
                    lines.append(
                        f"  - {tag} {ev['side']}{src}{where}：{_md(ev['evidence'])}")
            lines.append("")

    section("已消除", diff["resolved"], "无。")
    section("新增（刚改出来的）", diff["introduced"], "无新增风险。")
    section("仍存在", diff["persistent"], "无。")
    lines.extend(["", "## 未核实风险", ""])
    if not diff["unverified"]:
        lines.append("无新增未核实项（存量未抽到/未检查见上方计数，未检出≠不存在）。")
    for u in diff["unverified"]:
        lines.append(
            f"- {_md(u['label'])}：{u['before_status']} → {u['after_status']}；"
            f"{_md(u['note'])}")
        for f in u.get("findings", []):
            lines.append(
                f"  - 原风险 [{f.get('severity') or '未分级'}] "
                f"{f.get('rule_id') or ''} {_md(f.get('title'))}（未证明已消除）")
    lines.extend(["", "---",
                  "确定性规则离线对照，只报风险变化与证据行；未核实不等于已消除，"
                  "检查结果不能替代对文件原文的审阅。", ""])
    return "\n".join(lines)


def _diff_revisions(args: dict) -> tuple[dict, str]:
    tender, tender_src, tender_meta = _read_side(
        _require_str(args, "tender_path"), _require_str(args, "tender_text"),
        "招标文件", "<tender>")
    bid_before, before_src, before_meta = _read_side(
        _require_str(args, "bid_before_path"),
        _require_str(args, "bid_before_text"), "改版前投标文件", "<bid-before>")
    bid_after, after_src, after_meta = _read_side(
        _require_str(args, "bid_after_path"),
        _require_str(args, "bid_after_text"), "改版后投标文件", "<bid-after>")
    amendments = [(f"答疑{i + 1}", t)
                  for i, t in enumerate(_str_list(args, "amendment_texts"))]
    amendments += _read_optional_files(_str_list(args, "amendment_paths"))
    section = _section(args)
    strict = _require_bool(args, "strict")
    applies = args.get("amendment_applies_to", "after")
    if applies not in ("after", "both"):
        raise ToolError("amendment_applies_to 必须是 after 或 both")

    before = compare_texts(
        tender, bid_before, tender_source=tender_src, bid_source=before_src,
        amendments=amendments if applies == "both" else [],
        tender_meta=tender_meta, bid_meta=before_meta,
        section=section, strict=strict)
    after = compare_texts(
        tender, bid_after, tender_source=tender_src, bid_source=after_src,
        amendments=amendments,
        tender_meta=tender_meta, bid_meta=after_meta,
        section=section, strict=strict)
    diff = diff_compare_results(before, after)
    return diff, _render_diff_markdown(diff)


def _render_extract_markdown(result: dict) -> str:
    lines = [
        "# TenderGuard 关键字段抽取",
        "",
        f"来源：{_md(result['source'])}。未出现在下表的字段是未抽到，"
        "不等于文件中没有——请人工核对原文。",
        "",
        "| 字段 | 值 | 行号 | 证据 |",
        "| --- | --- | --- | --- |",
    ]
    for f in result["fields"]:
        lines.append(
            f"| {_md(f['label'])} | {_md(f['value'])} | {f['line']} "
            f"| {_md(f['evidence'])} |")
    if not result["fields"]:
        lines.append("| （未抽到关键字段） |  |  |  |")
    lines.extend(["", "## 关键时间", ""])
    labels = {"submission": "投标截止", "opening": "开标",
              "clarification": "澄清提问截止", "acquisition": "招标文件获取截止"}
    shown = False
    for key, label in labels.items():
        entry = result["dates"].get(key)
        if entry:
            shown = True
            lines.append(
                f"- {label}：{_md(entry['datetime'])}"
                f"（原文：{_md(entry['raw'])}，第 {entry['line']} 行，"
                f"置信度 {entry['confidence']}）")
    if not shown:
        lines.append("- 未抽到带明确语义的关键时间，不编造。")
    for note in result["date_notes"]:
        lines.append(f"- {_md(note)}")
    lines.extend(["", "## 废标条款句", ""])
    if result["rejection_clauses"]:
        for c in result["rejection_clauses"]:
            lines.append(f"- 第 {c['line']} 行：{_md(c['evidence'])}")
    else:
        lines.append("- 未检出废标条款句（未检出不等于没有，扫描页无文本层时查不到）。")
    lines.append("")
    return "\n".join(lines)


def _extract_key_fields(args: dict) -> tuple[dict, str]:
    text, source, _meta = _read_side(
        _require_str(args, "path"), _require_str(args, "text"),
        "文件", "<document>")
    dates, date_notes = extract_dates(text)
    result = {
        "tool": "tenderguard-mcp extract_key_fields",
        "source": source,
        "fields": extract_key_info(text),
        "dates": dates,
        "date_notes": date_notes,
        "rejection_clauses": scan_rejection_clauses(text),
        "note": "未抽到的字段不等于文件中缺失；抽取结果供人工核对，不替代原文审阅。",
    }
    return result, _render_extract_markdown(result)


def call_tool(name: str, args: dict) -> tuple[dict, str]:
    """Run a tool; return (structured result, markdown report)."""
    if not isinstance(args, dict):
        raise ToolError("工具参数必须是 JSON 对象")
    if name not in _ALLOWED_KEYS:
        raise ToolError(f"未知工具：{name}")
    _reject_unknown_keys(name, args)
    try:
        if name == "check_document":
            role = args.get("role", "auto")
            if role not in ROLES:
                raise ToolError(f"role 必须是 {ROLES} 之一")
            path, text = _require_str(args, "path"), _require_str(args, "text")
            if bool(path) == bool(text):
                raise ToolError("path 与 text 必须二选一（不能都给或都不给）")
            result = check_file(path, role=role) if path else check_text(text, role=role)
            return result, render_markdown(result)
        if name == "compare_documents":
            tender, tender_src, tender_meta = _read_side(
                _require_str(args, "tender_path"),
                _require_str(args, "tender_text"), "招标文件", "<tender>")
            bid, bid_src, bid_meta = _read_side(
                _require_str(args, "bid_path"),
                _require_str(args, "bid_text"), "投标文件", "<bid>")
            amendments = [(f"答疑{i + 1}", t) for i, t in
                          enumerate(_str_list(args, "amendment_texts"))]
            amendments += _read_optional_files(_str_list(args, "amendment_paths"))
            result = compare_texts(
                tender, bid, tender_source=tender_src, bid_source=bid_src,
                amendments=amendments,
                tender_meta=tender_meta, bid_meta=bid_meta,
                section=_section(args), strict=_require_bool(args, "strict"),
                bid_extras=_read_optional_files(_str_list(args, "bid_extra_paths")),
            )
            return result, render_compare_markdown(result)
        if name == "diff_revisions":
            return _diff_revisions(args)
        if name == "extract_key_fields":
            return _extract_key_fields(args)
        # demo
        result = run_demo()
        markdown = (
            "# TenderGuard 演示（内置虚构样例，非真实项目）\n\n"
            "样例故意埋了超限价、大小写金额不一致、工期超期与占位符。\n\n"
            + render_compare_markdown(result)
        )
        return result, markdown
    except TenderGuardError as exc:
        raise ToolError(str(exc)) from exc
