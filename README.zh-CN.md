# AI Data Audit Agent

[English](README.md) · [演示脚本](docs/DEMO.md) · [测试与复现](docs/TESTING.md)

**两边各 5 笔订单，总额都是 600，却有 4 个订单 ID 对不上。** 这个 Python 项目用模拟数据演示如何通过 MCP 让 Codex 自主调查 Excel 与 SQLite 的差异，再用独立工作流逐笔复核结论。

Codex 负责选择工具、解释证据和提出待核实的问题。独立脚本按固定规则生成可复查的 JSON 和 Markdown，无需模型、API 密钥或外部服务。

## 为什么要逐笔核对

差异方向统一为 **Excel 减 SQLite**。记录缺失仅在计算时按零处理。

| ID | Excel | SQLite | 影响 |
|---|---|---|---|
| 1002 | 80 待付款 | 95 待付款 | 待付款 −15 |
| 1003 | 200 已付款 | 200 待付款 | 已付款 +200，待付款 −200 |
| 1005 | 50 已付款 | 缺失 | 已付款 +50 |
| 1006 | 缺失 | 35 已付款 | 已付款 −35 |

金额差异 −15、+50 和 −35 恰好抵消。按 ID 汇总后的绝对差异为 **100**，已付款净差为 **+215**，待付款净差为 **−215**。其中订单 1003 解释了 200 的已付款差额，应优先核对支付凭证。仅凭这两个数据源无法认定哪一端正确或发生了实际损失。

## 快速运行 · Windows PowerShell

在项目根目录执行。实测 Python 3.13.14，依赖文件固定了三个直接依赖的版本。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

新检出的项目先生成两套模拟数据。已有四个文件时跳过这一步。生成器检测到已有输入会拒绝执行，文件不全时请在新的空白项目副本中复现。

```powershell
.\.venv\Scripts\python.exe scripts/create_demo_data.py
```

```powershell
.\.venv\Scripts\python.exe audit_runner.py --case normal
$LASTEXITCODE
.\.venv\Scripts\python.exe audit_runner.py --case anomaly
$LASTEXITCODE
Get-ChildItem reports
```

| 退出码 | 含义 | 示例 |
|---|---|---|
| 0 | 明细覆盖完整，未发现异常 | normal |
| 1 | 执行、文件校验或报告写入失败 | MCP 超时 |
| 2 | 存在业务异常或覆盖不足 | anomaly |

打开最新的 `reports/<case>_<时间戳>.md`，同名 JSON 包含工具原始返回、耗时、逐笔对比、异常、错误与文件哈希。报告写入失败时可能仅留下部分文件，应先检查实际退出码。

## 系统架构

```mermaid
flowchart LR
  C["Codex + audit prompt"] -->|MCP over STDIO| S
  R["audit_runner.py"] -->|MCP over STDIO| S
  S{"Selected FastMCP process"} --> N["server.py"]
  S --> A["audit_case/server.py"]
  N --> X["data/orders.xlsx + orders.db"]
  A --> Y["audit_case/data/orders.xlsx + orders.db"]
  S -.->|Optional API tools only| J["JSONPlaceholder"]
  R -->|SHA256 before and after| H["All four local inputs"]
  R --> O["reports/*.json and *.md"]
  C --> T["Audit in chat"]
```

两个 Server 在本次核查时源码一致，各自根据脚本目录定位数据。独立工作流使用 MCP Python SDK 启动所选 Server。即使只运行一种模式，哈希检查也需要四个输入文件。

## 自动审计流程

```mermaid
flowchart TD
  A["Select case and hash four inputs"] --> B["Initialize STDIO session"]
  B --> C["Read Excel rows and both summaries"]
  C --> D["Fetch paid and pending SQLite rows"]
  D --> E{"Below SQLite count?"}
  E -->|Yes| F["Look up missing IDs known to Excel"]
  E -->|No| G
  F --> G["Check coverage, fields and recomputed totals"]
  G --> H["Group by ID, compare both directions and calculate deltas"]
  H --> I["Recheck SHA256"]
  X["Exception during execution"] --> I
  I --> K{"Execution or hash error?"}
  K -->|Yes| L["1 / execution failure"]
  K -->|No| M{"Coverage or business issues?"}
  M -->|Yes| N["2 / findings"]
  M -->|No| P["0 / pass"]
  L --> Q["Write JSON and Markdown"]
  N --> Q
  P --> Q
  Q -->|Write failure| W["Return 1"]
```

金额使用原始整数单位，数据源未标注币种或小数位。重复 ID 会保留所有行并触发异常。绝对差异先按 ID 汇总两端金额，再取差额的绝对值求和，同一 ID 内部的偏差可能抵消。覆盖率依据实际取回笔数和汇总笔数计算，覆盖不足时金额仅代表已取得的明细。

## MCP 配置与演示

将 [mcp.example.toml](mcp.example.toml) 中需要的条目合并到本机 Codex 配置。示例假定 Windows 客户端从项目根目录启动子进程。如果工作目录不同，请只在私人配置里调整解释器和脚本路径。独立脚本不读取此配置。

```toml
# Windows. Start the client with this repository as its working directory.
[mcp_servers.ai_audit_normal]
command = '.\.venv\Scripts\python.exe'
args = ["-B", "server.py"]

[mcp_servers.ai_audit_anomaly]
command = '.\.venv\Scripts\python.exe'
args = ["-B", "audit_case/server.py"]
```

新建客户端会话，确认目标 Server 注册了 14 个工具。按[演示指南](docs/DEMO.md)限定单一数据环境，让 Codex 自主核查，再与独立脚本的 6 个订单 ID 对照。

## 14 个 MCP 工具

| 序号 | 调用签名 | 作用 |
|---|---|---|
| 1 | `add(a, b)` | + |
| 2 | `subtract(a, b)` | − |
| 3 | `multiply(a, b)` | × |
| 4 | `divide(a, b)` | ÷ |
| 5 | `get_system_time()` | ISO 8601 |
| 6 | `read_excel()` | All worksheet orders / 全部订单 |
| 7 | `summarize_excel()` | Count and amounts / 笔数与金额 |
| 8 | `filter_orders(status)` | Exact Excel status / Excel 状态筛选 |
| 9 | `db_summary()` | Count and amounts / 笔数与金额 |
| 10 | `db_filter_orders(status)` | Exact SQLite status / SQLite 状态筛选 |
| 11 | `db_get_order(order_id)` | One record or `{}` / 单笔或空对象 |
| 12 | `api_get_user(user_id)` | JSONPlaceholder user / 用户 |
| 13 | `api_get_post(post_id)` | JSONPlaceholder post / 帖子 |
| 14 | `api_get_user_posts(user_id)` | JSONPlaceholder posts / 用户帖子 |

状态筛选使用精确字符串 `已付款` 和 `待付款`。三个可选 HTTP 工具使用固定 HTTPS 地址和正整数 ID，返回文本按不可信数据处理。订单审计不会调用这些工具。

## 项目结构

| 文件 | 职责 |
|---|---|
| `server.py`、`audit_case/server.py` | 正常和异常环境的 FastMCP 服务 |
| `audit_runner.py` | STDIO 客户端、差异计算和报告 |
| `scripts/create_demo_data.py` | 在新项目副本生成两套模拟数据 |
| `init_db.py` | 原有正常环境导入及校验工具，数据库缺失时会创建 |
| `test_client.py`、`test_api.py` | MCP 接口验证和离线 HTTP 模拟测试 |
| `test_audit_runner.py` | Windows 故障注入及回归验收 |

## 测试证据和边界

本次 Windows 验收的 5 个场景及 3 项 HTTP 模拟测试全部通过，STDIO 接口测试退出码为 0。详见[实测记录](docs/TESTING.md)。

- Server 固定读取指定工作簿，SQLite 使用只读连接和查询限制。可选 API 工具能够联网。这些限制只在应用层生效，具备终端或文件权限的宿主仍能直接访问文件。
- 子进程检查使用 Windows Job Objects，须直接执行测试脚本。其他平台尚未验收。
- SQLite 仅支持按状态筛选和按 ID 回查。仅数据库存在、状态未知的记录可能无法枚举，覆盖不足会阻止通过。笔数与哈希无法证明跨请求的事务快照一致。
- 报告可能包含完整订单、本机路径和错误输出，应留在本地。向 AI 服务提供演示数据时只使用模拟记录。项目不自动修复数据，未宣称生产部署或真实企业使用效果。
