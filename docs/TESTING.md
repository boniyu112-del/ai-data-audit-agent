# Test evidence and reproduction

[English setup](../README.md) · [中文安装](../README.zh-CN.md) · [Demo](DEMO.md)

## Local run · 2026-12-22

Windows, CPython 3.13.14, MCP 1.30.0, openpyxl 3.1.5, Pydantic 2.14.4. Times describe one workstation run. The local virtual environment was already installed. No live HTTP requests were required.

From the repository root, complete the README setup and generate all four inputs before running these commands. Run without Python optimization because the contract script uses assertions.

```powershell
.\.venv\Scripts\python.exe -B test_api.py
.\.venv\Scripts\python.exe -B test_client.py
.\.venv\Scripts\python.exe -B test_audit_runner.py
$LASTEXITCODE
```

| Entry point | Observed result | Scope |
|---|---|---|
| test_api.py | 3 tests OK, exit 0 | Mocked HTTP requests, response failures and redirects |
| test_client.py | Exit 0 | 14 registered tools, schemas, calls, invalid arguments and unchanged normal inputs |
| test_audit_runner.py | 5 tests OK in 48.549 s, suite exit 0 | Real runner subprocesses, isolated faults and two local regressions |

The client also accepts `--live` for optional JSONPlaceholder calls. That mode was not run. The acceptance harness checks the runner's exit code separately from its own.

## Acceptance results

| Direct test name | Injected condition or fixture | Actual runner exit | Observed evidence |
|---|---|---:|---|
| test_01_startup | Temporary server exits 17 before initialization | 1 | MCP initialization failed, dependency unavailable |
| test_02_timeout | Temporary read_excel sleeps for 90 s | 1 | SDK timeout of 30 s, measured call 30,002 ms |
| test_03_malformed | read_excel returns a record with only an unexpected field | 1 | `KeyError: '金额'` during reconciliation |
| test_04_normal | Matching five-row fixtures | 0 | Complete, no issues, four zero differences |
| test_05_anomaly | Four mismatched IDs | 2 | Complete, 4 issues, no execution errors |

Run just one scenario by passing its full name, for example:

```powershell
.\.venv\Scripts\python.exe -B test_audit_runner.py AuditAcceptance.test_02_timeout
```

The first three cases copy the runner into temporary directories, create empty placeholders for the four hash inputs and start a disposable FastMCP script. The startup case exits before FastMCP initializes. The harness checks both the JSON verdict and Markdown heading, the expected error text in both reports, and an empty business issue list. Temporary evidence is removed when each context closes. Regression reports remain under the ignored `reports/` directory.

The Windows Job Object covered the harness and its descendants. The measured remaining child count was **0 after each case**. Run this script directly in a dedicated process. Imported test discovery skips the class. A host that disallows job assignment can prevent this check. The harness detects leaked descendants, it does not enforce an OS sandbox.

## Integrity and fixture parity

The acceptance harness compared SHA256 for all four inputs after each scenario and at suite cleanup. All four were unchanged. An independent comparison over the seven original Python files and four inputs also found no changes during the suite.

```powershell
Get-FileHash -Algorithm SHA256 -Path data/orders.xlsx,data/orders.db,audit_case/data/orders.xlsx,audit_case/data/orders.db
```

Run the hash command before and after tests in the same checkout. Regenerated workbooks can differ at the byte level because of timestamps and metadata. Compare the records and the computed results across checkouts.

A separate temporary checkout used the installed interpreter with a copy of the servers, runner, client test and generator. First generation exited 0. Repeating generation exited 1 without replacing inputs. The contract test exited 0. Both cases reproduced the original rows, summaries, comparisons, metrics, findings and codes. This checked fixture reproducibility, not a clean dependency installation.

## What this run does not establish

The five acceptance cases do not independently inject duplicate IDs, incomplete coverage, a failed report write or a file changing mid-run. No production traffic, real payment verification, model accuracy benchmark, live Codex configuration test or non-Windows test is represented here.
