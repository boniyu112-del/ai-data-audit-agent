# Two ways to investigate the same orders

[Setup](../README.md) · [中文说明](../README.zh-CN.md) · [Test evidence](TESTING.md)

Start with the question **“Both systems report five orders worth 600. Can we sign off?”** Keep the answer key below out of the agent prompt.

## Prepare the synthetic data

From a fresh project root with dependencies installed, run:

```powershell
.\.venv\Scripts\python.exe scripts/create_demo_data.py
```

The generator creates these inputs. It refuses to replace existing files. Reuse a complete setup or start with a fresh checkout. Do not run the normal-only importer to build the anomaly case.

| Location | Workbook | SQLite orders |
|---|---|---|
| `data/` | Baseline | Same as workbook |
| `audit_case/data/` | Baseline | Modified rows below |

| ID | Both workbooks and normal DB | Anomaly DB |
|---|---|---|
| 1001 | 120 已付款 | 120 已付款 |
| 1002 | 80 待付款 | 95 待付款 |
| 1003 | 200 已付款 | 200 待付款 |
| 1004 | 150 待付款 | 150 待付款 |
| 1005 | 50 已付款 | absent |
| 1006 | absent | 35 已付款 |

The workbook header is `订单ID / 金额 / 状态`. SQLite uses `orders(order_id, amount, status)`. Amounts use integer units. Keep the two workbooks identical so that changes in the database explain the discrepancies.

## A · Autonomous investigation in Codex

Use the [example MCP entries](../mcp.example.toml) as described in the README. Select the anomaly server in a fresh session. Use only synthetic rows. For a stricter demo, give the client only the selected MCP tools and disable shell and file access separately. A prompt alone does not restrict permissions.

**Suggested prompt**

> Act as an independent order auditor. Use only the registered tools of ai_audit_anomaly. Do not use files, shell commands, SQL, other servers or external APIs. Plan the audit yourself. Retrieve both summaries and as many rows as possible. Show coverage and refuse a pass when it is incomplete. Preserve duplicates, reconcile IDs in both directions and compare payment status and amount. Explain each difference using Excel minus SQLite. Record tool calls and distinguish observations from hypotheses. Never repair data.

**中文演示提示词**

> 仅使用 ai_audit_anomaly 已注册的订单工具，自主制定审计计划。禁止直接读文件、终端、SQL、其他服务器或外部 API。取得双端汇总和可用明细，核实覆盖率，覆盖不足不得判定通过。保留重复 ID，双向逐笔比较金额、状态和缺失记录。按 Excel 减 SQLite 计算差异，列出实际调用，区分事实与推测，不修改数据。

Ask the reviewer to inspect the tool trace. A defensible answer shows the returned rows, checks both paid and pending filters against the database count, and explains the status-only discrepancy. Repeat with `ai_audit_normal` in a separate session for a control. This is an interactive demonstration plan. Tool order and wording can vary by client and model.

## B · Independent Python workflow

No client configuration or model is needed. Run from the project root:

```powershell
.\.venv\Scripts\python.exe audit_runner.py --case normal
$LASTEXITCODE
.\.venv\Scripts\python.exe audit_runner.py --case anomaly
$LASTEXITCODE
Get-ChildItem reports
```

Inspect the newest anomaly report:

```powershell
$file = Get-ChildItem reports/anomaly_*.json | Sort-Object Name -Descending | Select-Object -First 1
$audit = Get-Content -Raw -Encoding UTF8 $file.FullName | ConvertFrom-Json
$audit.metrics
$audit.comparison | Where-Object { $_.flags.Count -gt 0 } | ConvertTo-Json -Depth 6
$audit.calls | Select-Object tool, ms
```

### Answer key

| Case | Excel paid / pending | DB paid / pending | Net | Absolute by ID | Paid Δ | Pending Δ | Exit |
|---|---|---|---:|---:|---:|---:|---:|
| normal | 370 / 230 | 370 / 230 | 0 | 0 | 0 | 0 | 0 |
| anomaly | 370 / 230 | 155 / 445 | 0 | 100 | +215 | −215 | 2 |

Both cases cover 5/5 rows per source. In anomaly, 1001 and 1004 agree. Order 1002 changes by −15. Order 1003 moves 200 between payment categories. Orders 1005 and 1006 occur on opposite sides. The status change does not increase the absolute order amount difference.

**Interview close:** Which source is correct? The evidence proves disagreement. Payment receipts and change history would be needed to resolve it. For a reliability follow-up, demonstrate [the isolated timeout test](TESTING.md) and explain why exit 1 requires different handling from exit 2.
