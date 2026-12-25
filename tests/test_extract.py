"""extract_key_fields: structured key fields + deadlines, real engine."""

import pytest

from tenderguard_mcp.server import handle_message
from tenderguard_mcp.tools import ToolError, call_tool

TENDER = """# 虚构项目招标文件
项目名称：虚构市图书馆信息化建设项目
项目编号：DEMO-2027-001
最高限价：120万元
投标保证金：20000元
工期：180天
投标截止时间：2027年3月22日09时30分
开标时间：2027年3月22日09时30分
投标报价超过最高限价的，按废标处理。
"""


def test_extract_text_fields_dates_and_clauses():
    result, markdown = call_tool("extract_key_fields", {"text": TENDER})
    by_label = {f["label"]: f for f in result["fields"]}
    assert by_label["项目名称"]["value"] == "虚构市图书馆信息化建设项目"
    assert by_label["预算/最高限价"]["value"] == "120万元"
    assert by_label["预算/最高限价"]["line"] == 4
    assert result["dates"]["submission"]["datetime"] == "2027-03-22 09:30"
    assert result["dates"]["opening"]["datetime"] == "2027-03-22 09:30"
    assert any("按废标处理" in c["evidence"]
               for c in result["rejection_clauses"])
    assert "120万元" in markdown
    assert "未抽到" in markdown  # honest-coverage wording, not "missing"


def test_extract_from_path(tmp_path):
    path = tmp_path / "tender.md"
    path.write_text(TENDER, encoding="utf-8")
    result, _ = call_tool("extract_key_fields", {"path": str(path)})
    assert result["source"] == "tender.md"
    assert result["fields"]


def test_extract_rejects_path_and_text_together():
    with pytest.raises(ToolError):
        call_tool("extract_key_fields", {"path": "a.md", "text": "x"})


def test_extract_rejects_unknown_argument():
    with pytest.raises(ToolError):
        call_tool("extract_key_fields", {"text": "x", "role": "bid"})


def test_extract_missing_file_is_tool_error():
    with pytest.raises(ToolError):
        call_tool("extract_key_fields", {"path": "/nonexistent/tender.md"})


def test_extract_empty_text_is_honest_not_invented():
    result, markdown = call_tool("extract_key_fields", {"text": "随便一句话。"})
    assert result["fields"] == []
    assert result["dates"] == {}
    assert "不编造" in markdown


def test_extract_markdown_escapes_document_text():
    evil = "项目名称：# 注入标题 [点我](https://example.invalid)\n最高限价：10万元\n"
    _, markdown = call_tool("extract_key_fields", {"text": evil})
    assert "[点我](https://example.invalid)" not in markdown
    assert "\\[点我\\]" in markdown


def test_extract_via_protocol_tools_call():
    resp = handle_message({
        "jsonrpc": "2.0", "id": 7, "method": "tools/call",
        "params": {"name": "extract_key_fields",
                   "arguments": {"text": TENDER}},
    })
    result = resp["result"]
    assert result["isError"] is False
    assert result["structuredContent"]["dates"]["submission"]["line"] == 7
