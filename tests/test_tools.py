"""Tool tests against the real engine with fictional documents."""

import json

import pytest

from tenderguard_mcp.server import handle_message
from tenderguard_mcp.tools import ToolError, call_tool

BID_WITH_PROBLEMS = """# 虚构项目投标文件
项目名称：虚构市图书馆信息化建设项目
项目编号：DEMO-2027-001
投标总价：1250000元
大写：人民币壹佰贰拾万元整
工期：200天
联系人电话：【待填】
"""

TENDER = """# 虚构项目招标文件
项目名称：虚构市图书馆信息化建设项目
项目编号：DEMO-2027-001
最高限价：120万元
工期：180天
投标有效期：90天
"""


def test_check_document_text_finds_seeded_problems():
    result, markdown = call_tool("check_document", {"text": BID_WITH_PROBLEMS})
    assert result["summary"]["high"] >= 1
    assert result["summary"]["placeholders"] >= 1
    assert markdown.strip()


def test_check_document_file(tmp_path):
    path = tmp_path / "bid.md"
    path.write_text(BID_WITH_PROBLEMS, encoding="utf-8")
    result, _ = call_tool("check_document", {"path": str(path), "role": "bid"})
    assert result["role"]["role"] == "bid"
    assert result["summary"]["high"] >= 1


def test_check_document_rejects_path_and_text_together():
    with pytest.raises(ToolError):
        call_tool("check_document", {"path": "a.md", "text": "x"})


def test_check_document_rejects_bad_role():
    with pytest.raises(ToolError):
        call_tool("check_document", {"text": "x", "role": "boss"})


def test_check_document_missing_file_is_tool_error():
    with pytest.raises(ToolError):
        call_tool("check_document", {"path": "/nonexistent/bid.md"})


def test_compare_documents_text_mode():
    result, markdown = call_tool("compare_documents", {
        "tender_text": TENDER, "bid_text": BID_WITH_PROBLEMS,
    })
    assert result["summary"]["high"] >= 1  # over cap / duration over
    assert markdown.strip()


def test_compare_documents_file_mode(tmp_path):
    tender = tmp_path / "tender.md"
    bid = tmp_path / "bid.md"
    tender.write_text(TENDER, encoding="utf-8")
    bid.write_text(BID_WITH_PROBLEMS, encoding="utf-8")
    result, _ = call_tool("compare_documents", {
        "tender_path": str(tender), "bid_path": str(bid),
    })
    assert result["summary"]["high"] >= 1


def test_compare_requires_both_sides():
    with pytest.raises(ToolError):
        call_tool("compare_documents", {"tender_text": TENDER})


def test_demo_runs_and_reports_seeded_high_findings():
    result, markdown = call_tool("demo", {})
    assert result["summary"]["high"] >= 3
    assert "虚构" in markdown


def test_tools_call_end_to_end_json_serializable():
    resp = handle_message({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "demo", "arguments": {}},
    })
    result = resp["result"]
    assert result["isError"] is False
    assert result["content"][0]["type"] == "text"
    json.dumps(result, ensure_ascii=False)  # must survive the wire
