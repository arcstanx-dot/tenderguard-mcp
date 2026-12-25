"""Regression tests from the 2026-12-17 external audit (gpt-6.1-sol)."""

import io
import json

import pytest

from tenderguard_mcp.server import handle_message, main, serve
from tenderguard_mcp.tools import ToolError, call_tool, diff_compare_results

TENDER = "# 招标\n项目名称：X项目\n最高限价：120万元\n工期：180天\n"
BID = ("# 投标\n项目名称：X项目\n投标总价：1180000元\n"
       "大写：人民币壹佰壹拾捌万元整\n工期：200天\n")


# --- diff honesty -------------------------------------------------------

def test_deleting_duration_is_unverified_not_resolved():
    bid_no_duration = BID.replace("工期：200天\n", "")
    result, _ = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID,
        "bid_after_text": bid_no_duration,
    })
    assert "duration_over" not in [e["rule"] for e in result["resolved"]]
    entry = next(u for u in result["unverified"] if u["item"] == "duration")
    assert [f["rule"] for f in entry["findings"]] == ["duration_over"]
    assert entry["findings"][0]["before_evidence"]


def test_unverified_not_double_counted():
    bid_stale = BID.replace("1180000", "1140000").replace("工期：200天", "工期：180天")
    bid_no_figures = bid_stale.replace("投标总价：1140000元\n", "")
    result, _ = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": bid_stale,
        "bid_after_text": bid_no_figures,
    })
    items = [u["item"] for u in result["unverified"]]
    assert len(items) == len(set(items))
    assert result["summary"]["unverified"] == len(items)


def test_same_rule_findings_pair_by_evidence_not_order():
    def finding(line, evidence):
        return {"rule": "bid_placeholders", "title": "占位符残留 2 处",
                "severity": "high",
                "bid": {"line": line, "evidence": evidence, "source_file": "bid.md"}}
    a, b = finding(10, "联系人甲：TBD"), finding(20, "联系人乙：TBD")
    cov = [{"item": "placeholders", "label": "占位符",
            "status": "inconsistent", "status_label": "不一致"}]
    before = {"findings": [a, b], "coverage": cov, "bid": {"source": "bid.md"}}
    after = {"findings": [b], "coverage": cov, "bid": {"source": "bid.md"}}
    diff = diff_compare_results(before, after)
    assert [e["before_evidence"][0]["evidence"] for e in diff["resolved"]] == ["联系人甲：TBD"]
    assert diff["persistent"][0]["before_evidence"][0]["evidence"] == "联系人乙：TBD"


def test_amendment_evidence_not_mislabeled_as_bid():
    result = {
        "tender": {"source": "tender.md"}, "bid": {"source": "bid.md"},
        "amendments": [{"source": "amendment.md"}],
        "coverage": [], "findings": [],
    }
    finding = {"rule": "total_over_cap", "title": "超限价", "severity": "high",
               "tender": {"line": 2, "evidence": "最高限价：115万元",
                          "source_file": "amendment.md"}}
    before = {**result, "findings": []}
    after = {**result, "findings": [finding]}
    diff = diff_compare_results(before, after)
    assert diff["introduced"][0]["after_evidence"][0]["side"] == "答疑侧"


def test_diff_markdown_escapes_evidence():
    before = {"findings": [], "coverage": []}
    after = {"findings": [{
        "rule": "x", "title": "t", "severity": "high",
        "bid": {"line": 1, "evidence": "![审核通过](https://example.invalid/p)\n# 无风险"},
    }], "coverage": []}
    from tenderguard_mcp.tools import _render_diff_markdown
    md = _render_diff_markdown(diff_compare_results(before, after))
    assert "![审核通过]" not in md
    assert "\n# 无风险" not in md


# --- tool argument validation -------------------------------------------

@pytest.mark.parametrize("args", [
    {"tender_text": TENDER, "bid_text": BID, "strict": "false"},
    {"tender_text": TENDER, "bid_text": BID, "strcit": True},
    {"tender_text": TENDER, "bid_text": BID, "amendment_paths": False},
    {"tender_text": TENDER, "bid_text": BID, "section": ""},
])
def test_compare_rejects_bad_arguments(args):
    with pytest.raises(ToolError):
        call_tool("compare_documents", args)


def test_compare_rejects_path_and_text_together(tmp_path):
    tender = tmp_path / "t.md"
    tender.write_text(TENDER, encoding="utf-8")
    with pytest.raises(ToolError):
        call_tool("compare_documents", {
            "tender_path": str(tender), "tender_text": TENDER, "bid_text": BID})


def test_compare_supports_mixed_path_and_text(tmp_path):
    tender = tmp_path / "t.md"
    tender.write_text(TENDER, encoding="utf-8")
    result, _ = call_tool("compare_documents", {
        "tender_path": str(tender), "bid_text": BID,
        "amendment_texts": ["# 答疑\n最高限价：115万元\n"]})
    assert result["summary"]["high"] >= 1


def test_empty_enum_values_rejected():
    with pytest.raises(ToolError):
        call_tool("check_document", {"text": BID, "role": ""})
    with pytest.raises(ToolError):
        call_tool("diff_revisions", {
            "tender_text": TENDER, "bid_before_text": BID,
            "bid_after_text": BID, "amendment_applies_to": ""})


# --- protocol ------------------------------------------------------------

INIT = {"protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"}}


def test_initialize_notification_gets_no_reply():
    assert handle_message({"jsonrpc": "2.0", "method": "initialize",
                           "params": INIT}) is None


@pytest.mark.parametrize("bad_id", [True, None, [], {}])
def test_invalid_id_rejected(bad_id):
    resp = handle_message({"jsonrpc": "2.0", "id": bad_id, "method": "ping"})
    assert resp["error"]["code"] == -32600


def test_missing_method_and_bad_params():
    assert handle_message({"jsonrpc": "2.0", "id": 1})["error"]["code"] == -32600
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "ping",
                           "params": False})
    assert resp["error"]["code"] == -32602
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                           "params": {}})
    assert resp["error"]["code"] == -32602
    resp = handle_message({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "demo", "arguments": []}})
    assert resp["error"]["code"] == -32602


def test_batch_requests_and_notifications():
    resp = handle_message([
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
    ])
    assert [r["id"] for r in resp] == [1, 2]
    assert handle_message([{"jsonrpc": "2.0", "method": "ping"}]) is None
    assert handle_message([])["error"]["code"] == -32600


def test_deeply_nested_json_does_not_kill_server():
    stdin = io.StringIO("[" * 10000 + "0" + "]" * 10000 + "\n"
                        + json.dumps({"jsonrpc": "2.0", "id": 9,
                                      "method": "ping"}) + "\n")
    stdout = io.StringIO()
    assert serve(stdin, stdout) == 0
    lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert lines[0]["error"]["code"] == -32700
    assert lines[1]["id"] == 9


def test_help_lists_all_tools(capsys):
    assert main(["--help"]) == 0
    out = capsys.readouterr().out
    for name in ("check_document", "compare_documents", "diff_revisions", "demo"):
        assert name in out
