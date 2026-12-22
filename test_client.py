import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ROOT = Path(__file__).resolve().parent
FILE = ROOT / "data" / "orders.xlsx"


async def main():
    db = FILE.with_suffix(".db")
    db_before = db.read_bytes()
    before = FILE.read_bytes()
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            names = {t.name for t in tools}
            print(sorted(names))
            assert names == {"add", "subtract", "multiply", "divide", "get_system_time",
                             "read_excel", "summarize_excel", "filter_orders",
                             "db_summary", "db_filter_orders", "db_get_order",
                             "api_get_user", "api_get_post", "api_get_user_posts"}
            inputs = {"db_summary": set(), "db_filter_orders": {"status"},
                      "db_get_order": {"order_id"}}
            for tool in tools:
                if tool.name in inputs:
                    assert set(tool.inputSchema["properties"]) == inputs[tool.name]
                if tool.name in {"read_excel", "summarize_excel", "filter_orders"}:
                    expected = {"status"} if tool.name == "filter_orders" else set()
                    assert set(tool.inputSchema["properties"]) == expected

            async def call(name, **args):
                response = await session.call_tool(name, arguments=args)
                assert not response.isError, response.content
                data = response.structuredContent
                value = data.get("result", data)
                print(name, ascii(args), json.dumps(value))
                return value

            for name, expected in [("add", 20), ("subtract", 4), ("multiply", 96), ("divide", 1.5)]:
                assert await call(name, a=12, b=8) == expected
            assert datetime.fromisoformat(await call("get_system_time")).tzinfo
            orders = [
                {"订单ID": i, "金额": amount, "状态": status}
                for i, amount, status in [
                    (1001, 120, "已付款"), (1002, 80, "待付款"), (1003, 200, "已付款"),
                    (1004, 150, "待付款"), (1005, 50, "已付款"),
                ]
            ]
            assert await call("read_excel") == orders
            assert await call("summarize_excel") == {
                "订单数量": 5, "订单总金额": 600, "已付款金额": 370, "待付款金额": 230
            }
            for status in ["已付款", "待付款", "已取消", "../server.py"]:
                assert await call("filter_orders", status=status) == [
                    row for row in orders if row["状态"] == status
                ]
            probe = await session.call_tool("read_excel", arguments={"path": "../server.py"})
            print("extra path rejected:", probe.isError)
            if not probe.isError:
                assert probe.structuredContent["result"] == orders

            summary = await call("summarize_excel")
            assert await call("db_summary") == summary
            for status in ["已付款", "待付款", "unknown", "' OR 1=1 --", "'; DROP TABLE orders;--"]:
                assert await call("db_filter_orders", status=status) == [
                    row for row in orders if row["状态"] == status
                ]
            for row in orders:
                assert await call("db_get_order", order_id=row["订单ID"]) == row
            assert await call("db_get_order", order_id=-1) == {}
            bad = await session.call_tool("db_get_order", arguments={"order_id": "1 OR 1=1"})
            assert bad.isError
            probe = await session.call_tool("db_summary", arguments={
                "path": "../server.py", "sql": "SELECT 1"
            })
            assert probe.isError or probe.structuredContent == summary
            assert await call("db_summary") == summary

            for name, key in [("api_get_user", "user_id"), ("api_get_post", "post_id"),
                              ("api_get_user_posts", "user_id")]:
                tool = next(t for t in tools if t.name == name)
                assert set(tool.inputSchema["properties"]) == {key}
                for invalid in (0, -1, True, "https://example.org"):
                    assert (await session.call_tool(name, {key: invalid})).isError
            print("PASS - API schemas and invalid IDs")
            if "--live" in sys.argv:
                failures = []
                for name, key in [("api_get_user", "user_id"), ("api_get_post", "post_id"),
                                  ("api_get_user_posts", "user_id")]:
                    response = await session.call_tool(name, {key: 1})
                    if response.isError:
                        failures.append((name, response.content[0].text))
                        continue
                    data = response.structuredContent
                    if name == "api_get_user_posts":
                        posts = data["result"]
                        assert posts and all(p["userId"] == 1 for p in posts)
                        print(name, "count", len(posts))
                    else:
                        assert data["id"] == 1
                        print(name, "id", data["id"], sorted(data))
                assert not failures, failures
    assert db.read_bytes() == db_before
    print("PASS - database unchanged")
    assert FILE.read_bytes() == before
    print("PASS - workbook unchanged")


if __name__ == "__main__":
    asyncio.run(main())
