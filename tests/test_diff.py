"""diff_revisions: clarification-loop risk diff, fictional scenario.

Chain: cap 120万, bid 118万 → amendment lowers cap to 115万 (over cap
introduced) → bid revised to 114万 but words amount left at 118万
(over cap resolved, figures/words mismatch introduced) → words synced
to 114万 (mismatch resolved, high findings back to zero).
"""

from tenderguard_mcp.tools import call_tool

TENDER = """# 虚构项目招标文件
项目名称：虚构市图书馆信息化建设项目
项目编号：DEMO-2027-001
最高限价：120万元
工期：180天
投标有效期：90天
"""

AMENDMENT = ["# 答疑文件\n最高限价：115万元\n"]


def bid(total, cn):
    return f"""# 虚构项目投标文件
项目名称：虚构市图书馆信息化建设项目
项目编号：DEMO-2027-001
投标总价：{total}元
大写：人民币{cn}整
工期：180天
投标有效期：90天
"""


BID_118 = bid(1180000, "壹佰壹拾捌万元")
BID_114_WORDS_STALE = bid(1140000, "壹佰壹拾捌万元")
BID_114 = bid(1140000, "壹佰壹拾肆万元")


def rules(entries):
    return [e["rule"] for e in entries]


def test_amendment_lowering_cap_introduces_over_cap():
    result, markdown = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID_118,
        "bid_after_text": BID_118, "amendment_texts": AMENDMENT,
    })
    assert result["summary"]["high_before"] == 0
    assert result["summary"]["high_after"] == 1
    assert rules(result["introduced"]) == ["total_over_cap"]
    assert result["resolved"] == []
    assert "刚改出来的" in markdown
    ev = result["introduced"][0]["after_evidence"]
    assert any(e["side"] == "投标侧" and "1180000" in e["evidence"] for e in ev)


def test_price_fix_with_stale_words_swaps_risk():
    result, _ = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID_118,
        "bid_after_text": BID_114_WORDS_STALE,
        "amendment_texts": AMENDMENT, "amendment_applies_to": "both",
    })
    assert rules(result["resolved"]) == ["total_over_cap"]
    assert rules(result["introduced"]) == ["amount_cn_mismatch"]


def test_syncing_words_clears_high_findings():
    result, markdown = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID_114_WORDS_STALE,
        "bid_after_text": BID_114,
        "amendment_texts": AMENDMENT, "amendment_applies_to": "both",
    })
    assert rules(result["resolved"]) == ["amount_cn_mismatch"]
    assert result["introduced"] == []
    assert result["summary"]["high_after"] == 0
    assert "已消除" in markdown


def test_persistent_risk_stays_persistent():
    result, _ = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID_118,
        "bid_after_text": BID_118,
        "amendment_texts": AMENDMENT, "amendment_applies_to": "both",
    })
    assert rules(result["persistent"]) == ["total_over_cap"]
    assert result["resolved"] == [] and result["introduced"] == []


def test_disappearing_into_unverified_is_not_resolved():
    # Revision deletes the figures amount: mismatch can no longer be
    # checked, so it must land in unverified, never resolved.
    bid_no_figures = BID_114_WORDS_STALE.replace("投标总价：1140000元\n", "")
    result, _ = call_tool("diff_revisions", {
        "tender_text": TENDER, "bid_before_text": BID_114_WORDS_STALE,
        "bid_after_text": bid_no_figures,
        "amendment_texts": AMENDMENT, "amendment_applies_to": "both",
    })
    assert "amount_cn_mismatch" not in rules(result["resolved"])
    assert any(u["item"] == "amount_cn" for u in result["unverified"])
