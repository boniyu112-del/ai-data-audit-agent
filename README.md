# AI Data Audit Agent

[简体中文](README.zh-CN.md) · [Demo scripts](docs/DEMO.md) · [Test evidence](docs/TESTING.md)

**Five orders. A total of 600 on each side. Four mismatched IDs.** This local Python project shows how an AI client can investigate Excel and SQLite orders through Model Context Protocol (MCP), and how a standalone runner can repeat the reconciliation with deterministic checks.

A reviewer can ask Codex to choose tools and explain discrepancies, then compare its conclusions with a machine-readable report. The runner needs no model, API key or external service. All examples use synthetic orders.

## What a totals check misses

Differences use **Excel minus SQLite**. A missing record contributes zero only to the arithmetic.

| ID | Excel | SQLite | Effect |
|---|---|---|---|
| 1002 | 80 pending | 95 pending | −15 pending |
| 1003 | 200 paid | 200 pending | +200 paid, −200 pending |
| 1005 | 50 paid | absent | +50 paid |
| 1006 | absent | 35 paid | −35 paid |

The amount differences cancel: −15 + 50 − 35 = **0**. Summing absolute differences by ID gives **100**. Paid balances differ by **+215** and pending balances by **−215**. Order 1003 alone explains 200 of the paid gap. A reviewer would need payment evidence to decide which status is correct.

## Quick start · Windows PowerShell

Run from the repository root. Tested with Python 3.13.14. The requirements pin the three direct dependencies.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On a fresh checkout, generate both datasets once. Skip this command if all four inputs already exist. The generator refuses existing inputs. Use a fresh directory for a partial setup.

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

| Exit | Meaning | Example |
|---|---|---|
| 0 | Complete, no findings | normal |
| 1 | Execution, integrity or report write failure | MCP timeout |
| 2 | Findings or insufficient coverage | anomaly |

Open the newest `reports/<case>_<timestamp>.md`. Its JSON companion includes raw tool results, durations, grouped rows, differences, issues, errors and file hashes. Field names and report headings are Chinese. A failed write can leave an incomplete report pair. Check the process exit code first.

## Architecture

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

Each server resolves files relative to its own source directory. The two server files were identical in the reviewed snapshot. The runner launches one directly through the MCP Python SDK. Its hash check reads all four files even for a single case.

### Automated audit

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

Integer amounts preserve the source units. Currency and decimal scales are unspecified. Duplicate IDs retain all rows and trigger findings. For each ID, the runner subtracts the two group totals before taking the absolute value. Offsetting rows within a duplicate group can therefore cancel. Coverage compares fetched row counts with source summaries. Partial totals are provisional.

## Connect an MCP client

For Codex, merge the relevant entry from [mcp.example.toml](mcp.example.toml) into the local MCP configuration. The example assumes the client launches processes from this repository root on Windows. If the client uses another working directory, resolve the interpreter and script locations in your private configuration. The CLI runner ignores this file.

```toml
# Windows. Start the client with this repository as its working directory.
[mcp_servers.ai_audit_normal]
command = '.\.venv\Scripts\python.exe'
args = ["-B", "server.py"]

[mcp_servers.ai_audit_anomaly]
command = '.\.venv\Scripts\python.exe'
args = ["-B", "audit_case/server.py"]
```

Open a new client session, confirm the selected server lists 14 tools, then follow [the two demos](docs/DEMO.md). Restrict the investigation to one server. Compare the six distinct IDs with the runner output.

## Tool catalog

| # | Signature | Result |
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

Status filters accept exact strings such as `已付款` (paid) and `待付款` (pending). The three optional HTTP tools use fixed HTTPS endpoints and positive integer IDs. Treat returned text as untrusted. The audit never calls those tools.

## Project map

| Path | Responsibility |
|---|---|
| `server.py`, `audit_case/server.py` | FastMCP tools backed by separate local datasets |
| `audit_runner.py` | STDIO client, checks and report generation |
| `scripts/create_demo_data.py` | Create both synthetic datasets in an empty checkout |
| `init_db.py` | Original normal-only import or verification utility. Can create a missing DB |
| `test_client.py`, `test_api.py` | MCP contract checks and mocked HTTP tests |
| `test_audit_runner.py` | Windows fault injection and regression harness |

## Evidence and boundaries

The Windows run passed all five acceptance scenarios and three mocked HTTP tests. The STDIO contract script also exited 0. See [reproduction steps and measured results](docs/TESTING.md).

- The server opens fixed workbook and database paths for reading. SQLite uses read-only mode and query-only connections. The optional API tools can access the network. These are application controls. A host with shell or file permissions can bypass them.
- The process cleanup test uses Windows Job Objects and requires direct execution. No cross-platform acceptance claim is made.
- SQLite exposes two known status queries and ID lookup. Unknown SQLite-only orders may remain inaccessible. Missing coverage blocks a pass. Counts and hashes cannot prove a consistent transaction snapshot across requests.
- Reports can contain raw rows, paths and error output. Keep them private. Use synthetic data when sending results to an AI provider. No automatic repair, production deployment or real customer outcomes are claimed.
