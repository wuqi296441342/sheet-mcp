# -*- coding: utf-8 -*-
"""SheetMCP 端到端实测：真实 CSV + MCP 4工具 + HTTP API + 免费/Pro 限额。"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheet_mcp as sm

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS" if ok else "FAIL"), "|", name, "|", detail)


def main():
    baks = {p: open(p, "rb").read() if os.path.isfile(p) else None for p in (sm.CONF, sm.KEYS, sm.ORDERS)}
    try:
        for p in (sm.CONF, sm.KEYS, sm.ORDERS):
            if os.path.isfile(p):
                os.remove(p)
        os.makedirs(sm.DATA, exist_ok=True)
        sample = os.path.join(sm.ROOT, "examples", "jobs_sample.csv")
        cfg = sm.conf()
        cfg.update({"file": os.path.abspath(sample), "name": "techjobs"})
        open(sm.CONF, "w", encoding="utf-8").write(json.dumps(cfg, ensure_ascii=False, indent=1))
        rows = sm.load_rows(cfg)
        check("1 真实 CSV 加载", len(rows) == 1521, "%d 行" % len(rows))
        cols = sm.columns(rows)
        check("2 自动识别列", len(cols) == 17, "%d 列" % len(cols))
        s = sm.search(rows, q="engineer", limit=10)
        check("3 关键词搜索", s["total"] > 0 and s["count"] == 10, "命中 %d" % s["total"])
        st = sm.stats(rows)
        check("4 统计", st["rows"] == 1521 and len(st["columns"]) == 17)
        check("5 免费上限 100 行", sm.limit_for("", cfg) == 100)
        code = sm.make_key("测试客户", 100000, cfg)
        p, err = sm.verify_key(code, cfg)
        sm.add_key(code, p)
        check("6 Pro 码有效", p and p["q"] == 100000, err)
        check("7 Pro 解锁无限", sm.limit_for(code, cfg) > 1000000)
        bad = code[:-1] + ("0" if code[-1] != "0" else "1")
        p2, err2 = sm.verify_key(bad, cfg)
        check("8 伪造码被拒", p2 is None, err2)
        exp = sm.make_key("测试客户", 1, cfg)
        exp = exp[:3] + sm.base64.urlsafe_b64encode(json.dumps(
            {"b": "x", "q": 1, "exp": int(time.time()) - 10, "n": "aa"}).encode()).decode().rstrip("=") + "." + exp.split(".")[1]
        p3, err3 = sm.verify_key(exp, cfg)
        check("9 过期码被拒", p3 is None, err3)

        def rpc(m, params=None, rid=1):
            return sm.mcp_handle({"jsonrpc": "2.0", "id": rid, "method": m, "params": params or {}}, cfg)
        init = rpc("initialize", {"protocolVersion": "2025-03-26"})
        check("10 MCP initialize", init["result"]["serverInfo"]["name"] == "sheet-mcp-techjobs")
        tl = rpc("tools/list")["result"]["tools"]
        check("11 MCP 4 工具", len(tl) == 4, str([t["name"] for t in tl]))
        call = rpc("tools/call", {"name": "search_rows", "arguments": {"query": "engineer", "limit": 5}})
        txt = call["result"]["content"][0]["text"]
        check("12 MCP 工具真实调用", '"total":' in txt and "engineer" in txt.lower(), txt[:120])
        det = rpc("tools/call", {"name": "row_detail", "arguments": {"index": 0}})
        check("13 row_detail", rows[0]["job_id"] in det["result"]["content"][0]["text"])

        py = sys.executable
        port = 8767
        proc = subprocess.Popen([py, os.path.join(sm.ROOT, "sheet_mcp.py"), "serve", "--port", str(port)],
                                cwd=sm.ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            h = None
            for _ in range(30):
                try:
                    h = json.load(urllib.request.urlopen("http://127.0.0.1:%d/v1/health" % port, timeout=2))
                    break
                except Exception:
                    time.sleep(0.3)
            check("14 HTTP /v1/health", h and h["ok"] and h["rows"] == 1521, str(h))
            sch = json.load(urllib.request.urlopen("http://127.0.0.1:%d/v1/schema" % port, timeout=3))
            check("15 HTTP /v1/schema", len(sch["columns"]) == 17)
            r = json.load(urllib.request.urlopen("http://127.0.0.1:%d/v1/rows?q=engineer&limit=5" % port, timeout=5))
            check("16 HTTP /v1/rows 免费限100", r["count"] == 5 and r["total"] > 0)
            big = json.load(urllib.request.urlopen("http://127.0.0.1:%d/v1/rows?limit=500" % port, timeout=5))
            check("17 免费超上限被截断到100", big["count"] == 100, "count=%d" % big["count"])
            pro = json.load(urllib.request.urlopen("http://127.0.0.1:%d/v1/rows?limit=500&key=%s" % (port, code), timeout=5))
            check("18 Pro 码解除上限", pro["count"] == 500, "count=%d" % pro["count"])
        finally:
            proc.terminate()
            proc.wait(timeout=5)
        print(json.dumps({"passed": sum(1 for _, ok, _ in results if ok), "total": len(results)}, ensure_ascii=False))
        return 0 if all(ok for _, ok, _ in results) else 1
    finally:
        for p, b in baks.items():
            if b is None:
                if os.path.isfile(p):
                    os.remove(p)
            else:
                open(p, "wb").write(b)


if __name__ == "__main__":
    sys.exit(main())
