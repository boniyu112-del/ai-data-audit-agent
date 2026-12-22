r"""Windows acceptance tests. Run with .venv\Scripts\python.exe -B test_audit_runner.py."""
import ctypes as ct
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent
SERVER = '''
from pathlib import Path
import asyncio
import os
import sys

Path("pid").write_text(str(os.getpid()))
fault = Path("fault").read_text()
if fault == "startup":
    print("Injected startup failure: dependency unavailable", file=sys.stderr, flush=True)
    sys.exit(17)

from mcp.server.fastmcp import FastMCP
app = FastMCP("isolated-test")

@app.tool()
async def read_excel() -> list[dict[str, str]]:
    if fault == "timeout":
        await asyncio.sleep(90)
    return [{"unexpected": "missing order fields"}]

@app.tool()
def summarize_excel() -> dict[str, int]:
    return {}

@app.tool()
def db_summary() -> dict[str, int]:
    return {"订单数量": 0}

@app.tool()
def db_filter_orders(status: str) -> list[dict[str, str]]:
    return []

app.run(transport="stdio")
'''


def digest():
    return {str(p.relative_to(ROOT).as_posix()): hashlib.sha256(p.read_bytes()).hexdigest()
            for d in (ROOT, ROOT / "audit_case")
            for p in (d / "data/orders.xlsx", d / "data/orders.db")}


class AuditAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Only this dedicated test process and its future children enter the job.
        if __name__ != "__main__":
            raise unittest.SkipTest("Run test_audit_runner.py directly for process isolation")
        k = cls.kernel = ct.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = ct.c_void_p
        cls.job = ct.c_void_p(k.CreateJobObjectW(None, None))
        if not cls.job or not k.AssignProcessToJobObject(cls.job, ct.c_void_p(-1)):
            raise ct.WinError(ct.get_last_error())
        cls.addClassCleanup(k.CloseHandle, cls.job)
        cls.before = digest()
        cls.addClassCleanup(cls.verify_hashes)

    @classmethod
    def verify_hashes(cls):
        after = digest()
        print("SHA256 after", after, flush=True)
        if after != cls.before:
            raise AssertionError((cls.before, after))
        print("SHA256 unchanged: 4/4", flush=True)

    def children(self):
        # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION: four LARGE_INTEGERs, four DWORDs.
        buf = (ct.c_uint32 * 12)()
        if not self.kernel.QueryInformationJobObject(self.job, 1, buf, ct.sizeof(buf), None):
            raise ct.WinError(ct.get_last_error())
        return buf[10] - 1

    def check_cleanup(self):
        deadline = time.monotonic() + 4
        while self.children() and time.monotonic() < deadline:
            time.sleep(.1)
        count = self.children()
        print("remaining descendants:", count, flush=True)
        if count > 0:
            # Never terminate the job: it includes the test harness itself.
            self.fail(f"{count} test descendants still running")
        self.assertEqual(count, 0)
        self.assertEqual(digest(), self.before)

    def execute(self, root, case, code):
        reports = root / "reports"
        existing = set(reports.glob(case + "_*.json"))
        try:
            p = subprocess.run([sys.executable, "-B", str(root / "audit_runner.py"), "--case", case],
                               cwd=root, capture_output=True, timeout=155)
            print(p.stdout.decode(errors="replace").strip(), flush=True)
            self.assertEqual(p.returncode, code, p.stderr[-1500:])
        finally:
            self.check_cleanup()
        paths = set(reports.glob(case + "_*.json")) - existing
        self.assertEqual(len(paths), 1)
        path = paths.pop()
        r = json.loads(path.read_text(encoding="utf8"))
        md = path.with_suffix(".md").read_text(encoding="utf8")
        self.assertEqual(r["exit_code"], code)
        self.assertEqual(r["before"], r["after"])
        if root == ROOT:
            self.assertEqual(r["before"], self.before)
        self.assertEqual(r["verdict"], ["通过", "执行失败", "发现异常"][code])
        self.assertIn(r["verdict"], md.splitlines()[0])
        if code:
            self.assertNotRegex(md.splitlines()[0], r"(?i)PASS|通过")
        if code == 1:
            self.assertTrue(r["errors"])
            self.assertFalse(r["issues"])
        else:
            self.assertFalse(r["errors"])
            self.assertEqual(len(r["issues"]), 4 if code else 0)
            for source in ("Excel", "SQLite"):
                self.assertTrue(r[source]["complete"])
        return r, md

    def fault(self, mode, reason):
        with tempfile.TemporaryDirectory(prefix="mcp-audit-") as tmp:
            root = Path(tmp)
            shutil.copyfile(ROOT / "audit_runner.py", root / "audit_runner.py")
            for rel in self.before:
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()  # hash placeholders only; no business data copied
            (root / "server.py").write_text(SERVER, encoding="utf8")
            (root / "fault").write_text(mode)
            r, md = self.execute(root, "normal", 1)
            print(mode, "server pid", (root / "pid").read_text(), flush=True)
            errors = "\n".join(r["errors"])
            print(ascii(errors[-450:]), flush=True)
            self.assertIn(reason.lower(), errors.lower())
            self.assertIn(reason.lower(), md.lower())
            if mode == "startup":
                self.assertFalse(r["calls"])
            else:
                call = r["calls"][0]
                self.assertEqual(call["tool"], "read_excel")
                if mode == "timeout":
                    print("request ms", call["ms"], flush=True)
                    self.assertGreaterEqual(call["ms"], 29000)
                    self.assertIn("error", call)
                else:
                    self.assertIn("unexpected", call["result"]["result"][0])

    def test_01_startup(self):
        self.fault("startup", "dependency unavailable")

    def test_02_timeout(self):
        self.fault("timeout", "timed out")

    def test_03_malformed(self):
        self.fault("malformed", "KeyError")

    def test_04_normal(self):
        r, _ = self.execute(ROOT, "normal", 0)
        self.assertEqual(set(r["metrics"].values()), {0})

    def test_05_anomaly(self):
        r, _ = self.execute(ROOT, "anomaly", 2)
        self.assertEqual(r["metrics"], {"订单总金额": 0, "金额绝对差异": 100,
                                       "已付款金额": 215, "待付款金额": -215})
        self.assertEqual({row["订单ID"] for row in r["comparison"] if row["flags"]},
                         {1002, 1003, 1005, 1006})


if __name__ == "__main__":
    unittest.main(verbosity=2)
