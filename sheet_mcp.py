#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SheetMCP — 把任意 CSV/JSON/JSONL 一键变成 MCP 工具 + HTTP API（零依赖）。

用法：
  python sheet_mcp.py init --file data.csv --name mydata       # 扫描生成配置
  python sheet_mcp.py mcp                                       # stdio MCP（4 工具）
  python sheet_mcp.py serve --port 8766                         # HTTP JSON API
  python sheet_mcp.py genkey --buyer 客户A --quota 100000       # 发 Pro 授权码

免费版：最多返回 100 行；Pro 授权码解锁无限行。无服务器、无数据库、纯本地。
"""
import argparse
import base64
import csv
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data")
CONF = os.path.join(DATA, "config.json")
KEYS = os.path.join(DATA, "pro_keys.json")
ORDERS = os.path.join(DATA, "orders.jsonl")
FREE_LIMIT = 100

DEFAULT = {"name": "dataset", "file": "", "secret": "", "free_limit": FREE_LIMIT}


def conf():
    d = dict(DEFAULT)
    if os.path.isfile(CONF):
        try:
            d.update(json.load(open(CONF, encoding="utf-8")))
        except Exception:
            pass
    if not d.get("secret"):
        d["secret"] = secrets.token_hex(12)
    return d


def load_rows(cfg=None):
    cfg = cfg or conf()
    path = cfg.get("file") or ""
    if not path or not os.path.isfile(path):
        return []
    low = path.lower()
    if low.endswith(".jsonl"):
        return [json.loads(l) for l in open(path, encoding="utf-8-sig") if l.strip()]
    if low.endswith(".json"):
        d = json.load(open(path, encoding="utf-8"))
        return d if isinstance(d, list) else d.get("rows", d.get("jobs", []))
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def columns(rows):
    cols = []
    for r in rows[:200]:
        for k in r.keys():
            if k not in cols:
                cols.append(k)
    return cols


def search(rows, q="", limit=20, offset=0, col=""):
    ql = str(q or "").lower().strip()
    out = []
    for r in rows:
        if col and ql and ql not in str(r.get(col, "")).lower():
            continue
        if ql and ql not in json.dumps(r, ensure_ascii=False).lower():
            continue
        out.append(r)
    lim = max(int(limit or 20), 0)
    off = max(int(offset or 0), 0)
    return {"total": len(out), "count": min(lim, max(len(out) - off, 0)),
            "offset": off, "rows": out[off:off + lim]}


def stats(rows):
    return {"rows": len(rows), "columns": columns(rows),
            "generated_at": dt.datetime.now().isoformat(timespec="seconds")}


def make_key(buyer, quota, cfg=None):
    cfg = cfg or conf()
    p = {"b": buyer, "q": int(quota), "exp": int(time.time()) + 365 * 86400, "n": secrets.token_hex(5)}
    body = base64.urlsafe_b64encode(json.dumps(p, separators=(",", ":")).encode()).decode().rstrip("=")
    sig = hmac.new(cfg["secret"].encode(), body.encode(), hashlib.sha256).hexdigest()[:20]
    return "SM-" + body + "." + sig


def verify_key(code, cfg=None):
    cfg = cfg or conf()
    try:
        body, sig = code[3:].split(".", 1)
        expect = hmac.new(cfg["secret"].encode(), body.encode(), hashlib.sha256).hexdigest()[:20]
        if not hmac.compare_digest(sig, expect):
            return None, "签名不对"
        p = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if p["exp"] < time.time():
            return None, "授权码已过期"
        return p, ""
    except Exception as e:
        return None, "格式错: %s" % e


def keys():
    return json.load(open(KEYS, encoding="utf-8")) if os.path.isfile(KEYS) else {}


def add_key(code, p):
    d = keys()
    d[code] = p
    tmp = KEYS + ".tmp"
    open(tmp, "w", encoding="utf-8").write(json.dumps(d, ensure_ascii=False, indent=1))
    os.replace(tmp, KEYS)


def append_order(rec):
    with open(ORDERS, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def limit_for(key, cfg=None):
    cfg = cfg or conf()
    if key:
        p, err = verify_key(key, cfg)
        if not err and key in keys():
            return 10 ** 9
    return int(cfg.get("free_limit", FREE_LIMIT))


# ---------------- MCP stdio ----------------
TOOLS = [
    {"name": "search_rows", "description": "Search rows by keyword with pagination.",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string"}, "limit": {"type": "integer"}, "offset": {"type": "integer"}}}},
    {"name": "list_columns", "description": "List column names and row count.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "row_detail", "description": "Get one row by 0-based index.",
     "inputSchema": {"type": "object", "properties": {"index": {"type": "integer"}}, "required": ["index"]}},
    {"name": "dataset_stats", "description": "Get dataset stats.",
     "inputSchema": {"type": "object", "properties": {}}},
]


def mcp_handle(msg, cfg=None):
    cfg = cfg or conf()
    rid = msg.get("id")
    if rid is None:
        return None
    method = msg.get("method")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "sheet-mcp-" + cfg["name"], "version": "1.0.0"}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        p = msg.get("params") or {}
        name, args = p.get("name"), p.get("arguments") or {}
        rows = load_rows(cfg)
        lim = limit_for(args.get("license_key"), cfg)
        if name == "search_rows":
            r = search(rows, q=args.get("query", ""), limit=min(int(args.get("limit", 20) or 20), lim),
                       offset=int(args.get("offset", 0) or 0))
            text = "Found %d rows (showing %d, cap %d):\n" % (r["total"], r["count"], lim) + json.dumps(r, ensure_ascii=False)
        elif name == "list_columns":
            text = json.dumps({"columns": columns(rows), "rows": len(rows)}, ensure_ascii=False)
        elif name == "row_detail":
            i = int(args.get("index", -1))
            text = json.dumps(rows[i], ensure_ascii=False) if 0 <= i < len(rows) else "index out of range"
        elif name == "dataset_stats":
            text = json.dumps(stats(rows), ensure_ascii=False)
        else:
            return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True,
                    "content": [{"type": "text", "text": "unknown tool: " + str(name)}]}}
        return {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": text}]}}
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}}


def serve(port, cfg=None):
    cfg = cfg or conf()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, code, obj):
            b = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            key = (q.get("key") or [""])[0]
            lim = limit_for(key, cfg)
            rows = load_rows(cfg)
            if u.path == "/v1/health":
                return self._json(200, {"ok": True, "name": cfg["name"], "rows": len(rows), "free_limit": lim})
            if u.path == "/v1/schema":
                return self._json(200, {"name": cfg["name"], "columns": columns(rows), "rows": len(rows)})
            if u.path == "/v1/rows":
                r = search(rows, q=(q.get("q") or [""])[0],
                           limit=min(int((q.get("limit") or ["20"])[0]), lim),
                           offset=int((q.get("offset") or ["0"])[0]))
                return self._json(200, r)
            return self._json(404, {"error": "not found"})

    print("SheetMCP HTTP http://127.0.0.1:%d (数据 %d 行)" % (port, len(load_rows(cfg))))
    HTTPServer(("127.0.0.1", port), H).serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["init", "mcp", "serve", "genkey", "verify", "info"])
    ap.add_argument("--file", default="")
    ap.add_argument("--name", default="dataset")
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--buyer", default="buyer")
    ap.add_argument("--quota", type=int, default=100000)
    ap.add_argument("--code", default="")
    a = ap.parse_args()
    cfg = conf()
    if a.cmd == "init":
        if not a.file or not os.path.isfile(a.file):
            raise SystemExit("文件不存在: " + a.file)
        os.makedirs(DATA, exist_ok=True)
        cfg.update({"file": os.path.abspath(a.file), "name": a.name})
        tmp = CONF + ".tmp"
        open(tmp, "w", encoding="utf-8").write(json.dumps(cfg, ensure_ascii=False, indent=1))
        os.replace(tmp, CONF)
        rows = load_rows(cfg)
        print(json.dumps({"name": cfg["name"], "rows": len(rows), "columns": columns(rows)}, ensure_ascii=False, indent=2))
    elif a.cmd == "info":
        rows = load_rows(cfg)
        print(json.dumps({"name": cfg["name"], "file": cfg["file"], "rows": len(rows),
                          "columns": columns(rows)}, ensure_ascii=False, indent=2))
    elif a.cmd == "mcp":
        for line in sys.stdin:
            try:
                msg = json.loads(line)
            except Exception:
                continue
            resp = mcp_handle(msg, cfg)
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
    elif a.cmd == "serve":
        serve(a.port, cfg)
    elif a.cmd == "genkey":
        os.makedirs(DATA, exist_ok=True)
        code = make_key(a.buyer, a.quota, cfg)
        p, err = verify_key(code, cfg)
        add_key(code, p)
        rec = {"buyer": a.buyer, "quota": a.quota, "code": code,
               "at": dt.datetime.now().isoformat(timespec="seconds")}
        append_order(rec)
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    elif a.cmd == "verify":
        p, err = verify_key(a.code, cfg)
        print(json.dumps({"payload": p, "error": err, "activated": a.code in keys()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
