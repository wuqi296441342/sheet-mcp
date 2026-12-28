# SheetMCP

**把任意 CSV / JSON / JSONL 表格，零代码变成 4 个 MCP 工具 + HTTP API。零依赖单文件，数据 100% 留在本机。**

Turn any CSV / JSON / JSONL file into 4 MCP tools + a local HTTP API. One zero-dependency Python file, no upload, no account, no server.

---

## 为什么做这个 / Why

把表格喂给 Claude / WorkBuddy / Cursor 这类 MCP 客户端，通常要写服务、装依赖、配数据库。SheetMCP 只用一个标准库 Python 文件：指向你的表格，立刻得到 4 个可调用工具和 3 个 HTTP 接口。

Feeding a spreadsheet to an MCP client usually means scaffolding a server and installing packages. SheetMCP is a single stdlib-only file: point it at your table and get 4 working tools plus HTTP endpoints immediately.

## 功能 / Features

- **4 个 MCP 工具**：`search_rows`（关键词 + 分页）、`list_columns`（列名与类型）、`row_detail`（按行号取详情）、`dataset_stats`（行数/列数/分布统计）
- **3 个 HTTP 接口**：`/v1/health`、`/v1/schema`、`/v1/rows`
- **零第三方依赖**：只用 Python 3 标准库，单文件约 11 KB
- **纯本地**：不联网、不注册、不上传任何数据
- **支持 CSV / JSON / JSONL**，自动识别列名与编码
- **免费版**：每次最多返回 100 行（足够试用和中小型表格）
- **Pro 授权码**：HMAC-SHA256 签名，解锁无限行，一次买断永久有效

## 30 秒上手 / Quick start

```bash
# 1. 指向你自己的表格（CSV / JSON / JSONL 都行）
python sheet_mcp.py init --file examples/jobs_sample.csv --name mydata

# 2. 看一眼识别结果
python sheet_mcp.py info

# 3. 挂到 MCP 客户端（stdio）
python sheet_mcp.py mcp

# 4. 或者起本地 HTTP API
python sheet_mcp.py serve --port 8766
# GET http://127.0.0.1:8766/v1/health
# GET http://127.0.0.1:8766/v1/schema
# GET http://127.0.0.1:8766/v1/rows?q=engineer&limit=50
```

MCP 客户端配置示例：

```json
{
  "mcpServers": {
    "sheet-mcp": {
      "command": "python",
      "args": ["/绝对路径/sheet_mcp.py", "mcp"]
    }
  }
}
```

带 Pro 码调用：`GET http://127.0.0.1:8766/v1/rows?q=engineer&limit=500&key=SM-...`

## 自带真实样例 / Included sample

`examples/jobs_sample.csv` 是真实 1,520 行 / 17 列的岗位数据集，可直接跑 `init` → `info` → `mcp` 验收。`test_sheet_mcp.py` 含 18 项端到端测试（列识别、搜索、统计、免费 100 行上限、Pro 码签发/校验/伪造拒收、MCP initialize + 4 工具调用、HTTP 接口），全部通过。

## 授权 / License

源码可自由查看、学习与用于免费版（每次最多返回 100 行）。移除限额校验或用于超过 100 行的生产场景需购买 Pro 授权码：

- **Pro 买断 ¥99**：无限行授权码 + 后续小版本免费 → [爱发电购买](https://afdian.com/a/local-ai-tools?plan_id=d0f9ad30017111f2963b525400c8052f)
- **定制 ¥499**：接入自有数据源与部署

签发/校验授权码（购买后自动发码，也可自用生成）：

```bash
python sheet_mcp.py genkey --buyer 客户A --quota 100000
python sheet_mcp.py verify --code <码>
```

## 相关 / Related

- 在线演示页：https://wuqi296441342.github.io/sheetmcp-demo/
- 本地 AI 工具合集：https://wuqi296441342.github.io/local-ai-tools/
- 同系列工具（Prompt Pack / Launch Kit / Redact Local 等）：https://github.com/wuqi296441342/local-ai-tools

## 测试 / Tests

```bash
python test_sheet_mcp.py
```
