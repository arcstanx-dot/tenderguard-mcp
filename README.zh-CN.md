<div align="center">

# TenderGuard MCP

[English](README.md) | **简体中文**

**答疑改了，标书也改了。查清哪些风险消失了，哪些是刚改出来的。**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-142D46.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0D9488.svg)](LICENSE)
[![MCP](https://img.shields.io/badge/MCP-stdio-0D9488.svg)](https://modelcontextprotocol.io)

</div>

你的 agent 能读完 700 页标书，却照样会漏掉：投标总价数字写
1,250,000 元，大写写的是壹佰贰拾万元——这一处对不上，整份标就可能
被废。

TenderGuard MCP 是一个 [MCP](https://modelcontextprotocol.io) Server，
把这类检查交给确定性规则，而不是模型感觉。Claude、Codex 等能启动本地 stdio
Server 的 MCP 宿主调用五个工具（ChatGPT 这类仅远程连接器无法直接
启动本地 Server）；检查**全程离线**在本机运行——不上传、
不要 API Key、没有模型参与判定——每条发现都带双向原文证据行号。

![真实 diff_revisions 运行：超限价风险已消除，大小写不一致为新增](docs/terminal-diff.png)

*真实运行截图，非效果图：虚构答疑闭环——限价 120 万经答疑降至 115 万，报价 118 万改到 114 万但大写金额未同步。超限价风险已消除，大小写不一致是刚改出来的，两条都带证据行。*

## 30 秒接入

```bash
# 尚未发布到 PyPI，先从源码安装（引擎 tenderguard-cn 从 PyPI 自动带上）：
pip install "git+https://github.com/arcstanx-dot/tenderguard-mcp.git"
pip install "tenderguard-mcp[all] @ git+https://github.com/arcstanx-dot/tenderguard-mcp.git"  # 再加 PDF/DOCX/XLSX 读取
```

Claude Desktop（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "tenderguard": {
      "command": "tenderguard-mcp"
    }
  }
}
```

Codex（`~/.codex/config.toml`）：

```toml
[mcp_servers.tenderguard]
command = "tenderguard-mcp"
```

重启宿主后直接说：*“用 tenderguard demo 给我看看报告长什么样”*，
或指向真实文件：*“把这份招标文件和我们的投标文件对照一遍，
高危问题逐条带证据列出来。”*

现成配置在 [`examples/`](examples/)。

## 工具

| 工具 | 作用 |
| --- | --- |
| `check_document` | 检查单份招标/投标文件（路径或文本）：废标条款扫描、金额大小写、一致性冲突、占位符残留、形式要件；角色自动识别。 |
| `compare_documents` | 招标 vs 投标逐项对照：名称/编号/标段、总价 vs 限价、大小写金额、工期、有效期、保证金、关键人员、占位符——覆盖表 + 双向证据；支持答疑变更、附加投标文件、标段指定、严格模式。 |
| `diff_revisions` | **改版风险 Diff**：改版前 vs 改版后投标稿对照招标文件（+答疑），输出已消除/新增/仍存在/未核实风险，附改版前后证据行。风险若因未抽到而消失，报未核实、绝不算已消除。 |
| `extract_key_fields` | 从单份文件抽取结构化关键字段（名称、限价/总价、保证金、工期、资质）带证据行号，解析投标截止/开标时间，列出废标条款句——做截止提醒和一页摘要用。未抽到的字段不出现，绝不报成缺失。 |
| `demo` | 内置虚构招标/投标样例，故意埋了问题；无需文件，验证服务全链路。 |

每次调用同时返回 Markdown 报告和 `structuredContent` JSON
（汇总计数、带规则编号与证据的发现、覆盖状态），agent 可以按确切
数字推理，不用再解析散文。

## 为什么用确定性规则，而不是只靠提示词？

- **可复现**：同一文件每次结果一致。提示词审标是抽查，规则是全查。
- **给证据，不给感觉**：发现引用双侧原文行。agent 负责解释和整改，
  引擎负责证明。
- **覆盖诚实**：未抽到、未检查的项明说，绝不默默算通过；
  “未检出”不等于“缺失”（签章可能在扫描页上）；解析不完整会明示，
  不会包装成通过。
- **隐私靠构造**：文件从本地路径读取、在进程内检查，服务器不发
  任何网络请求。

> 隐私说明：引擎在本机运行，但外围 agent 可能把工具输出或片段传给
> 其模型服务商。敏感文件请用独立的
> [TenderGuard-CN CLI](https://github.com/arcstanx-dot/tenderguard-cn)
> 检查，除非你的 agent 环境已被批准处理此类数据。
>
> 文件访问边界：文件参数以运行本 Server 的账户权限读取——绝对路径、
> `../`、符号链接都会跟随，没有内置目录沙箱。只指向你打算让 agent
> 读取的文件；环境敏感时请用受限账户运行。

## 检查什么

项目名称/编号/标段一致性 · 投标总价 vs 最高限价（预算不等于限价）·
数字金额 vs 中文大写 · 工期、投标有效期、保证金 · 关键人员 ·
占位符残留（【待填】/XXX/TBD）· 废标条款 · 投标形式要件
（签字/盖章/偏离表检出）· 答疑变更对截止时间与限价的覆盖，
冲突时升级人工确认而非自动取舍 · 多标段护栏，拒绝跨标段比较。

格式：TXT、Markdown、CSV 开箱可用；PDF、DOCX、XLSX 需 `[all]`
扩展（见上方安装）。扫描件 PDF 无文本层，
会报告为解析不完整——绝不当通过。

## 附带 Agent Skill

[`skills/tenderguard-mcp/SKILL.md`](skills/tenderguard-mcp/SKILL.md)
教 agent 何时调哪个工具、如何诚实汇报覆盖、反馈时如何脱敏。
和 MCP 配置一起放进 agent 的 skills 目录即可。

## TenderGuard 家族

- [tenderguard-cn](https://github.com/arcstanx-dot/tenderguard-cn)——
  引擎：CLI + Python 库，189 个测试，已上 PyPI。
- [tenderguard-desktop](https://github.com/arcstanx-dot/tenderguard-desktop)——给非技术标书人员的离线桌面版。
- [tenderguard-action](https://github.com/arcstanx-dot/tenderguard-action)——同一套检查进 CI 的 GitHub Action。
- **tenderguard-mcp**（本仓库）——引擎的 MCP 工具版，给 agent 用。

## 局限，明说

早期版本。非常规版式下个别字段可能抽不到；扫描页不做 OCR；
多标段数据无法隔离时对照受限。这是递交前的机械检查，不判定合规，
任何报告都替代不了人工审阅原文。

## 开发

```bash
pip install -e '.[dev]'
pytest
```

服务器是纯标准库 JSON-RPC 2.0 over stdio
（`initialize` / `ping` / `tools/list` / `tools/call`），运行时唯一
依赖是 `tenderguard-cn`。

## 参与贡献

欢迎贡献——先看 [CONTRIBUTING.md](CONTRIBUTING.md)（规矩 + 脱敏红线：
真实标书绝不贴进 issue/PR），再开
[issue](https://github.com/arcstanx-dot/tenderguard-mcp/issues) 或 PR。
一个 PR 只做一件事并附真实测试；新检查规则进
[tenderguard-cn](https://github.com/arcstanx-dot/tenderguard-cn) 引擎，
本仓库保持薄 MCP 适配层。

<!-- M8ven 徽章占位：本 Server 已被 M8ven 收录，在此加入 M8ven 官方
     徽章可升 Verified Publisher。确切徽章代码须从 M8ven 后台复制，
     不要手写徽章 URL；认领时用官方片段替换本注释。 -->

## 许可

MIT
