"""Read-only MCP order reconciliation. Run with the project's virtualenv."""
import argparse
import asyncio
import hashlib
import json
import sys
import time
import traceback
import tempfile
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent
ID, AMT, STATUS = "订单ID", "金额", "状态"
PAID, DUE = "已付款", "待付款"
COUNT, TOTAL, P, D = "订单数量", "订单总金额", "已付款金额", "待付款金额"


def now():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def hashes():
    result = {}
    for folder in (ROOT, ROOT / "audit_case"):
        for name in ("orders.xlsx", "orders.db"):
            path = folder / "data" / name
            with path.open("rb") as f:
                result[path.relative_to(ROOT).as_posix()] = hashlib.file_digest(f, "sha256").hexdigest()
    return result


async def collect(folder, report):
    params = StdioServerParameters(command=sys.executable, args=["-B", str(folder / "server.py")],
                                   cwd=str(folder))
    with tempfile.TemporaryFile(mode="w+b") as log:
        await collect_session(params, report, log)


async def collect_session(params, report, log):
    async with stdio_client(params, errlog=log) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=30)) as session:
            try:
                await session.initialize()
            except Exception:
                log.seek(max(0, log.seek(0, 2) - 2048))
                detail = log.read().decode(errors="replace").strip()
                raise RuntimeError(f"MCP initialization failed: {detail or 'connection closed'}") from None

            async def call(name, **args):
                entry = dict(tool=name, arguments=args, start=now())
                report["calls"].append(entry)
                start = time.monotonic()
                try:
                    reply = await session.call_tool(name, args)
                    if reply.isError or reply.structuredContent is None:
                        raise RuntimeError(f"{name}: {reply.content}")
                    data = reply.structuredContent
                    entry["result"] = data
                    return data.get("result", data)
                except Exception as exc:
                    entry["error"] = repr(exc)
                    raise
                finally:
                    entry["ms"] = round((time.monotonic() - start) * 1000)

            excel = await call("read_excel")
            report["Excel"] = dict(rows=excel, summary=await call("summarize_excel"))
            db = report["SQLite"] = dict(rows=[], summary=await call("db_summary"))
            for status in (PAID, DUE):
                rows = await call("db_filter_orders", status=status)
                if any(row[STATUS] != status for row in rows):
                    report["issues"].append(f"SQLite 筛选结果异常 {status}")
                db["rows"].extend(rows)
            # Recover individually addressable rows outside the two known statuses.
            if len(db["rows"]) < db["summary"][COUNT]:
                missing = {r[ID] for r in excel} - {r[ID] for r in db["rows"]}
                for key in sorted(missing):
                    row = await call("db_get_order", order_id=key)
                    if row:
                        db["rows"].append(row)


def totals(rows):
    return {COUNT: len(rows), TOTAL: sum(r[AMT] for r in rows),
            P: sum(r[AMT] for r in rows if r[STATUS] == PAID),
            D: sum(r[AMT] for r in rows if r[STATUS] == DUE)}


def index(source, report):
    data = report[source]
    rows, summary = data["rows"], data["summary"]
    groups = defaultdict(list)
    issues = report["issues"]
    for row in rows:
        if type(row[AMT]) is not int:
            raise ValueError(f"{source} 非整数金额 {row}")
        if type(row[ID]) is not int or row[STATUS] not in (PAID, DUE) or row[AMT] <= 0:
            issues.append(f"{source} 字段异常 {row}")
        groups[row[ID]].append(row)
    actual = totals(rows)
    if any(type(summary[k]) is not int for k in actual):
        raise ValueError(f"{source} 汇总格式异常")
    n = summary[COUNT]
    data["coverage"] = f"{len(rows)}/{n}"
    data["complete"] = len(rows) == n
    data["recomputed"] = actual
    if not data["complete"]:
        issues.append(f"{source} 明细覆盖异常 {data['coverage']}")
    for k, v in actual.items():
        if v != summary[k]:
            issues.append(f"{source} {k} 明细 {v} 汇总 {summary[k]}")
    return groups


def reconcile(report):
    left, right = (index(s, report) for s in ("Excel", "SQLite"))
    metrics = report["metrics"] = dict.fromkeys([TOTAL, "金额绝对差异", P, D], 0)
    report["comparison"] = []
    for key in sorted(left.keys() | right.keys(), key=str):
        a, b = left[key], right[key]
        flags = []
        for label, rows in (("Excel", a), ("SQLite", b)):
            if len(rows) > 1:
                flags.append(label + "重复ID")
        if not a:
            flags.append("仅SQLite存在")
        elif not b:
            flags.append("仅Excel存在")
        else:
            for field in (AMT, STATUS):
                if sorted(r[field] for r in a) != sorted(r[field] for r in b):
                    flags.append(field + "差异")
            if not flags and a != b:
                flags.append("字段差异")
        x, y = totals(a), totals(b)
        diff = {k: x[k] - y[k] for k in (TOTAL, P, D)}
        diff["金额绝对差异"] = abs(diff[TOTAL])
        for k in metrics:
            metrics[k] += diff[k]
        report["comparison"].append({ID: key, "Excel": a, "SQLite": b, "flags": flags, "delta": diff})
        if flags:
            report["issues"].append(f"{key} " + "、".join(flags))


def markdown(r):
    lines = [f"# 订单审计 · {r['case']} · {r['verdict']}",
             f"{r['start']} 至 {r['end']}，耗时 {r['ms']} ms，退出码 {r['exit_code']}",
             "## 明细覆盖与复算"]
    for s in ("Excel", "SQLite"):
        data = r.get(s, {})
        if "coverage" in data:
            lines += [f"- {s} 已取/应取 {data['coverage']}，汇总 {data['summary']}，复算 {data['recomputed']}"]
    lines += ["## 差异", "按已取得明细计算 Excel 减 SQLite，缺失按零计。绝对差异按 ID 汇总后取绝对值再求和。覆盖不足时仅代表部分数据。"]
    lines += [f"- {k} {v}" for k, v in r.get("metrics", {}).items()]
    lines += ["## 异常", *["- " + i for i in r["issues"]], "## 双向逐笔核对",
              "|ID|Excel 金额及状态|SQLite 金额及状态|净差|已付差|待付差|结果|",
              "|---|---|---|---|---|---|---|"]
    for item in r.get("comparison", []):
        def show(s):
            return "、".join(f"{v[AMT]} {v[STATUS]}" for v in item[s]) or "缺失"
        d = item["delta"]
        lines.append(f"|{item[ID]}|{show('Excel')}|{show('SQLite')}|{d[TOTAL]}|{d[P]}|{d[D]}|{'、'.join(item['flags']) or '一致'}|")
    lines += ["## 工具调用"]
    for c in r["calls"]:
        lines.append(f"- {c['start']} {c['tool']} {c['arguments']} {c['ms']} ms {c.get('error','OK')}")
    for k in ("before", "after", "errors"):
        lines += [f"## {k}", "~~~", json.dumps(r.get(k), ensure_ascii=False, indent=2), "~~~"]
    return "\n\n".join(lines).replace("|\n\n|", "|\n|") + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", required=True, choices=["normal", "anomaly"])
    try:
        case = parser.parse_args().case
    except SystemExit as exc:
        return int(bool(exc.code))
    folder = ROOT if case == "normal" else ROOT / "audit_case"
    start = time.monotonic()
    report = dict(case=case, start=now(), calls=[], issues=[], errors=[])
    try:
        report["before"] = hashes()
        asyncio.run(asyncio.wait_for(collect(folder, report), timeout=120))
        reconcile(report)
    except Exception:
        report["errors"].append(traceback.format_exc())
    try:
        report["after"] = hashes()
        if report["after"] != report.get("before"):
            report["errors"].append("SHA256 校验失败")
    except Exception:
        report["errors"].append(traceback.format_exc())
    code = 1 if report["errors"] else 2 if report["issues"] else 0
    report.update(exit_code=code, verdict=["通过", "执行失败", "发现异常"][code],
                  end=now(), ms=round((time.monotonic() - start) * 1000))
    base = ROOT / "reports" / (case + datetime.now().strftime("_%Y%m%d_%H%M%S_%f"))
    try:
        base.parent.mkdir(exist_ok=True)
        base.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        base.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    except Exception:
        traceback.print_exc()
        return 1
    print(f"{base.name} exit={code} issues={len(report['issues'])}")
    return code


if __name__ == "__main__":
    sys.exit(main())
