# tool-call-replay-harness

离线回放 AI agent 工具调用 transcript 的测试工具。它读取 JSON/JSONL transcript、fixture mock 响应和断言规则，验证工具输入输出契约、顺序、重试、错误恢复、预算/耗时，并输出 Markdown、JSON、JUnit 报告与 CI 退出码。

适用对象：Codex、Claude Code、MCP server、OpenAI Apps SDK、自研 agent runtime 与工具开发者。

## 能解决什么问题

- 在没有真实 token、真实网络、真实文件副作用的情况下复现一次 agent 工具调用序列。
- 把“模型是否按预期调用工具”变成可提交到 CI 的测试。
- 检查工具参数、返回值、调用顺序、失败后的重试/恢复策略。
- 对预算做硬约束，例如最多调用几次、总耗时上限、某个工具单独预算。
- 生成给人看的 Markdown、给机器消费的 JSON、给 CI/Test UI 使用的 JUnit XML。

## 安装

本项目只依赖 Python 标准库，兼容 Python 3.9+。

```bash
python -m pip install -e .
```

安装后会得到两个等价命令：

```bash
tcrh --version
tool-call-replay-harness --version
```

也可以不安装，直接设置 `PYTHONPATH=src` 后运行：

```bash
PYTHONPATH=src python -m tool_call_replay_harness.cli --version
```

## 快速开始

```bash
tcrh run -c examples/configs/codex_success.json
```

从真实 transcript 一键生成 replay 契约：

```bash
tcrh scaffold examples/transcripts/codex_success.json \
  --name codex-success \
  --output-dir replay/codex-success

tcrh run -c replay/codex-success/config.json
```

从真实 transcript 生成可提交的安全 replay 契约：

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output work/latest-transcript.redacted.jsonl \
  --summary-out work/redaction-summary.json \
  --check

tcrh scaffold artifacts/latest-transcript.jsonl \
  --name checkout-flow \
  --output-dir replay/checkout-flow \
  --redact

tcrh run -c replay/checkout-flow/config.json
```

`redact --check` 发现敏感值时返回 `1`，适合 CI 阻止原始 transcript 入库；`scaffold --redact` 会写出脱敏后的 transcript、`redaction-report.json`、strict fixtures 和 config。

或者显式传入文件：

```bash
tcrh run \
  --transcript examples/transcripts/codex_success.json \
  --fixtures examples/fixtures/codex_success_fixtures.json \
  --assertions examples/configs/codex_success.json \
  --json-out work/report.json \
  --markdown-out work/report.md \
  --junit-out work/junit.xml
```

退出码：

- `0`: 所有断言通过。
- `1`: replay 成功执行，但存在断言失败。
- `2`: 配置、输入文件或解析错误。

## CLI

### `run`

```bash
tcrh run -c config.json
tcrh run -t transcript.jsonl -f fixtures.json -a assertions.json
```

常用参数：

- `-c, --config`: 完整 JSON 配置文件。
- `-t, --transcript`: JSON 或 JSONL transcript。
- `-f, --fixtures`: fixture mock 文件。
- `-a, --assertions`: 断言 JSON 文件。可为完整 config，也可只包含 assertions 对象。
- `--json-out`: JSON 报告路径。
- `--markdown-out`: Markdown 报告路径。
- `--junit-out`: JUnit XML 报告路径。
- `--no-summary`: 不打印控制台摘要。

### `inspect`

查看规范化后的工具调用：

```bash
tcrh inspect examples/transcripts/retry_error_recovery.jsonl
tcrh inspect artifacts/latest-transcript.jsonl --redact
```

`--redact` 会在打印前递归处理 `input`、`output`、`error`、`metadata`，适合安全调试真实 transcript。

### `redact`

把真实 transcript 脱敏成可提交副本：

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output replay/latest-transcript.redacted.jsonl \
  --summary-out replay/redaction-summary.json
```

常用参数：

- `-o, --output`: 写出脱敏后的 JSON/JSONL transcript。
- `--summary-out`: 写出脱敏摘要 JSON。
- `--check`: 发现需要脱敏的内容时返回 `1`；无敏感命中返回 `0`；解析/输入错误返回 `2`。

内置规则会处理敏感字段名、Authorization header、常见 token 形态、邮箱、私有 URL、URL 用户名密码，以及公共 URL query 中的 `token`、`api_key`、`signature` 等参数。同一个原始值在同一次运行中会映射到稳定占位符，避免破坏 strict fixture 去重。

### `scaffold`

把已有 transcript 转成可提交到仓库的 replay 契约：

```bash
tcrh scaffold path/to/agent-run.jsonl --name checkout-flow --output-dir replay/checkout-flow
tcrh scaffold path/to/agent-run.jsonl --name checkout-flow --output-dir replay/checkout-flow --redact
tcrh run -c replay/checkout-flow/config.json
```

适合在第一次成功跑完 agent 后，把行为固定成回归测试；之后 prompt、模型、工具实现或 MCP server 变更时，都可以用同一份契约检查是否退化。

使用 `--redact` 时，生成的 `config.json` 会指向脱敏后的 transcript，`fixtures.json` 也从脱敏数据生成；这样生成物默认更适合提交到仓库。

### `validate-config`

```bash
tcrh validate-config examples/configs/codex_success.json
```

## Python API

```python
from tool_call_replay_harness import ReplayHarness, run_from_config, scaffold_from_transcript

created = scaffold_from_transcript("examples/transcripts/codex_success.json", "replay/codex-success", "codex-success")
result = run_from_config(created["config"])

result = run_from_config("examples/configs/codex_success.json")
assert result.passed

result = ReplayHarness({
    "name": "my-agent-contract",
    "transcript": "transcript.jsonl",
    "fixtures": "fixtures.json",
    "assertions": {
        "order": ["fs.read", "shell.exec"],
        "budget": {"max_calls": 5}
    }
}).run()

print(result.to_dict())
```

## Transcript 格式

支持 `.json` 和 `.jsonl`。

JSON 可以是数组：

```json
[
  {
    "id": "call-1",
    "tool": "fs.read",
    "input": {"path": "README.md"},
    "output": {"text": "hello"},
    "duration_ms": 12
  }
]
```

也可以是对象，包含 `calls`、`tool_calls`、`events` 或 `transcript`：

```json
{
  "calls": [
    {
      "id": "call-1",
      "name": "shell.exec",
      "arguments": {"command": "python -m unittest"},
      "result": {"exit_code": 0},
      "started_at": "2026-01-01T00:00:00Z",
      "ended_at": "2026-01-01T00:00:01Z"
    }
  ]
}
```

JSONL 每行一个对象：

```jsonl
{"id":"fetch-1","tool":"http.fetch","input":{"url":"mock://fixture/api"},"error":"timeout","attempt":1,"retry_group":"fetch-api"}
{"id":"fetch-2","tool":"http.fetch","input":{"url":"mock://fixture/api"},"output":{"status":200},"attempt":2,"retry_group":"fetch-api"}
```

字段兼容别名：

- 工具名：`tool`、`name`、`tool_name`、`function`、`server_tool`、`mcp_tool`
- 输入：`input`、`arguments`、`args`、`parameters`、`request`
- 输出：`output`、`result`、`response`、`content`
- 错误：`error`、`exception`、`failure`
- 耗时：`duration_ms`、`latency_ms`、`duration`、或 ISO `started_at`/`ended_at`

## Fixture mock 格式

Fixture 用来描述离线 replay 时期望看到的工具响应。它不会调用真实工具，而是把 transcript 中的实际输出/错误与 mock 期望比对。

```json
{
  "strict": true,
  "responses": [
    {
      "tool": "web.search",
      "input_contains": {"q": "OpenAI Apps SDK"},
      "output_contains": {"results": [{"title": "Apps SDK reference"}]},
      "times": 1
    },
    {
      "tool": "shell.exec",
      "input": {"command": "python -m unittest"},
      "output": {"exit_code": 0, "stdout": "OK"}
    }
  ]
}
```

规则：

- `strict: true` 时，未匹配的调用会失败，未使用足够次数的 fixture 也会失败。
- `input` 表示完全匹配输入对象。
- `input_contains` 表示结构化子集匹配。
- `output`、`error` 表示完全匹配。
- `output_contains` 表示结构化子集匹配。
- `times` 或 `repeat` 表示该 fixture 可匹配次数。

## 断言规则

断言放在配置的 `assertions` 对象中。

### 顺序

```json
{
  "order": {"mode": "exact", "sequence": ["web.search", "fs.read", "shell.exec"]}
}
```

`mode` 可选：

- `exact`: 完全一致。
- `prefix`: transcript 前缀一致。
- `contains`: 按顺序包含，允许中间有其他工具。直接写数组时默认此模式。

### 工具存在性

```json
{
  "required_tools": ["fs.read"],
  "forbidden_tools": ["secrets.read", "network.post"]
}
```

### 次数

```json
{
  "counts": {
    "shell.exec": {"max": 2},
    "fs.read": 1
  }
}
```

支持 `eq`、`min`、`max`、`gt`、`gte`、`lt`、`lte`。

### 重试

```json
{
  "retries": {
    "max_attempts": 3,
    "require_retry_after_error": true
  }
}
```

重试分组优先使用 transcript 的 `retry_group` 或 `operation_id`，否则使用 `tool + id`。

### 错误与恢复

```json
{
  "errors": {
    "allow": true,
    "max": 1,
    "recovery": {
      "within_calls": 1,
      "tool": "http.fetch",
      "require_success": true
    }
  }
}
```

### 预算/耗时

```json
{
  "budget": {
    "max_calls": 10,
    "max_duration_ms": 30000,
    "per_tool": {
      "web.search": {"max_calls": 2, "max_duration_ms": 5000}
    }
  }
}
```

### 输入输出契约

```json
{
  "contracts": [
    {
      "tool": "web.search",
      "required": true,
      "input_required": ["q"],
      "input_types": {"q": "string"},
      "output_required": ["results"],
      "output_types": {"results": "array"},
      "output_contains": {"results": [{"title": "Apps SDK reference"}]}
    }
  ]
}
```

路径使用点号访问嵌套对象和数组，例如 `items.0.title`。

类型支持：`object`、`array`、`string`、`number`、`integer`、`boolean`、`null`。

## 报告

配置文件里可以声明报告输出：

```json
{
  "reports": {
    "json": "work/report.json",
    "markdown": "work/report.md",
    "junit": "work/junit.xml"
  }
}
```

JSON 报告适合后续聚合，Markdown 适合 PR 评论或人工审阅，JUnit 可被 GitHub Actions、GitLab CI、Jenkins 等测试面板识别。

## CI 集成

GitHub Actions 示例已包含在 `.github/workflows/ci.yml`：

```yaml
- name: Install package
  run: python -m pip install -e .
- name: Run tests
  run: python -m unittest discover -s tests -v
- name: Replay agent transcript
  run: tcrh run -c examples/configs/retry_error_recovery.json --junit-out work/junit.xml
```

在自己的 agent 项目中，推荐把一次真实或录制的工具调用保存为 artifact，然后在 PR 中离线 replay：

```bash
tcrh run \
  --transcript artifacts/latest-transcript.jsonl \
  --fixtures tests/fixtures/tool-mocks.json \
  --assertions tests/agent-contract.json \
  --junit-out test-results/tool-call-replay.xml
```

推荐在提交 replay fixture 前增加脱敏检查：

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output artifacts/latest-transcript.redacted.jsonl \
  --summary-out artifacts/redaction-summary.json \
  --check
```

如果 `--check` 返回 `1`，说明原始 transcript 中存在可脱敏内容；CI 可以上传 summary 作为 artifact，同时阻止未脱敏文件进入仓库。

## Agent/工具开发集成建议

- Codex/Claude Code：把 shell、文件、网络、MCP 调用记录成 JSONL，每个工具调用一行。
- MCP server：在 server transport 层记录 method、params、result/error，映射为 `tool`、`input`、`output`。
- OpenAI Apps SDK：记录 tool descriptor 名称、组件 bridge 输入和工具返回结构，用 contracts 锁定 `_meta` 以外的公开字段。
- 自研 agent：在 tool dispatcher 中统一记录 `id`、`tool`、`input`、`output`、`error`、`duration_ms`、`attempt`。

## 限制

- 当前版本只做离线 replay 和断言，不执行真实工具。
- 只支持 JSON/JSONL transcript；YAML、HAR、protobuf 需要先转换。
- 子集匹配是结构化包含，不支持 JSON Schema 全量语义。
- 时间预算依赖 transcript 中记录的耗时；没有耗时的调用按 0ms 统计。
- 内置脱敏器基于规则，不是 DLP 或完整语义安全审计；生产 transcript 进入仓库前仍应人工审查脱敏文件和 `redaction-summary.json`。
- 默认不会脱敏普通文件路径或公共文档 URL，以保留 replay 价值；如路径本身敏感，请在录制侧或提交前额外处理。

## 开发指南

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
tcrh run -c examples/configs/codex_success.json
```

项目结构：

- `src/tool_call_replay_harness/transcript.py`: transcript 解析与规范化。
- `src/tool_call_replay_harness/fixtures.py`: fixture mock 匹配。
- `src/tool_call_replay_harness/assertions.py`: 顺序、重试、错误、预算、契约断言。
- `src/tool_call_replay_harness/engine.py`: 回放编排与统计。
- `src/tool_call_replay_harness/reporters.py`: JSON、Markdown、JUnit 输出。
- `src/tool_call_replay_harness/redaction.py`: transcript 脱敏与安全 scaffold 支撑。
- `src/tool_call_replay_harness/cli.py`: 命令行入口。
- `tests/`: 标准库 `unittest` 测试。

贡献时请保持：

- 不增加不必要的运行时依赖。
- 不提交真实 token、私有 URL、个人信息。
- 新规则必须包含正反向测试。
- CLI 行为变更必须更新 README 和示例。

---

# English

`tool-call-replay-harness` is an offline test harness for AI agent tool-call transcripts. It reads JSON/JSONL transcripts, fixture mock expectations, and assertion rules, then validates tool input/output contracts, order, retries, error recovery, call/time budgets, and produces Markdown, JSON, JUnit reports plus CI-friendly exit codes.

It is designed for developers building Codex workflows, Claude Code workflows, MCP servers, OpenAI Apps SDK tools, and custom agent runtimes.

## Use Cases

- Reproduce an agent tool-call sequence without real tokens, network calls, or filesystem side effects.
- Turn “did the model call the right tools?” into a CI test.
- Validate tool arguments, results, ordering, retry behavior, and recovery after failures.
- Enforce budgets such as maximum calls, total duration, and per-tool limits.
- Emit human-readable Markdown, machine-readable JSON, and JUnit XML for CI dashboards.

## Installation

The package uses only the Python standard library and supports Python 3.9+.

```bash
python -m pip install -e .
```

Then run:

```bash
tcrh --version
tool-call-replay-harness --version
```

Without installation:

```bash
PYTHONPATH=src python -m tool_call_replay_harness.cli --version
```

## Quick Start

```bash
tcrh run -c examples/configs/codex_success.json
```

Generate a replay contract from an existing transcript:

```bash
tcrh scaffold examples/transcripts/codex_success.json \
  --name codex-success \
  --output-dir replay/codex-success

tcrh run -c replay/codex-success/config.json
```

Generate a repository-safe replay contract from a real transcript:

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output work/latest-transcript.redacted.jsonl \
  --summary-out work/redaction-summary.json \
  --check

tcrh scaffold artifacts/latest-transcript.jsonl \
  --name checkout-flow \
  --output-dir replay/checkout-flow \
  --redact

tcrh run -c replay/checkout-flow/config.json
```

`redact --check` returns `1` when sensitive values were found, which makes it useful as a CI guard before committing replay fixtures.

Explicit files:

```bash
tcrh run \
  --transcript examples/transcripts/codex_success.json \
  --fixtures examples/fixtures/codex_success_fixtures.json \
  --assertions examples/configs/codex_success.json \
  --json-out work/report.json \
  --markdown-out work/report.md \
  --junit-out work/junit.xml
```

Exit codes:

- `0`: replay and all assertions passed.
- `1`: replay ran, but one or more assertions failed.
- `2`: configuration, input, or parsing error.

## CLI

### `run`

```bash
tcrh run -c config.json
tcrh run -t transcript.jsonl -f fixtures.json -a assertions.json
```

Options:

- `-c, --config`: full JSON config.
- `-t, --transcript`: JSON or JSONL transcript.
- `-f, --fixtures`: fixture mock JSON.
- `-a, --assertions`: assertion JSON. It may be a full config or the assertions object itself.
- `--json-out`: write JSON report.
- `--markdown-out`: write Markdown report.
- `--junit-out`: write JUnit XML report.
- `--no-summary`: suppress console summary.

### `inspect`

```bash
tcrh inspect examples/transcripts/retry_error_recovery.jsonl
tcrh inspect artifacts/latest-transcript.jsonl --redact
```

### `redact`

Write a sanitized JSON/JSONL transcript copy:

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output replay/latest-transcript.redacted.jsonl \
  --summary-out replay/redaction-summary.json
```

Options:

- `-o, --output`: write the redacted transcript.
- `--summary-out`: write a JSON redaction summary.
- `--check`: return `1` when redactions were needed, `0` when clean, and `2` on input or parsing errors.

The redactor handles sensitive field names, Authorization headers, common token shapes, email addresses, private URLs, URL userinfo, and sensitive public URL query parameters such as `token`, `api_key`, and `signature`. Identical source values map to stable placeholders within one run so strict fixture matching and deduplication remain useful.

### `scaffold`

Turn an existing transcript into a repository-ready replay contract:

```bash
tcrh scaffold path/to/agent-run.jsonl --name checkout-flow --output-dir replay/checkout-flow
tcrh scaffold path/to/agent-run.jsonl --name checkout-flow --output-dir replay/checkout-flow --redact
tcrh run -c replay/checkout-flow/config.json
```

This is useful after the first successful agent run. Commit the generated config and fixtures, then use them as a regression test when prompts, models, tool implementations, or MCP servers change.

With `--redact`, the generated config points at a redacted transcript and fixtures are built from redacted data. The scaffold also writes `redaction-report.json`.

### `validate-config`

```bash
tcrh validate-config examples/configs/codex_success.json
```

## Python API

```python
from tool_call_replay_harness import ReplayHarness, run_from_config, scaffold_from_transcript

created = scaffold_from_transcript("examples/transcripts/codex_success.json", "replay/codex-success", "codex-success")
result = run_from_config(created["config"])

result = run_from_config("examples/configs/codex_success.json")
assert result.passed

result = ReplayHarness({
    "name": "my-agent-contract",
    "transcript": "transcript.jsonl",
    "fixtures": "fixtures.json",
    "assertions": {
        "order": ["fs.read", "shell.exec"],
        "budget": {"max_calls": 5}
    }
}).run()

print(result.to_dict())
```

## Transcript Format

Both `.json` and `.jsonl` are supported.

A JSON file may be an array:

```json
[
  {
    "id": "call-1",
    "tool": "fs.read",
    "input": {"path": "README.md"},
    "output": {"text": "hello"},
    "duration_ms": 12
  }
]
```

It may also be an object with `calls`, `tool_calls`, `events`, or `transcript`:

```json
{
  "calls": [
    {
      "id": "call-1",
      "name": "shell.exec",
      "arguments": {"command": "python -m unittest"},
      "result": {"exit_code": 0},
      "started_at": "2026-01-01T00:00:00Z",
      "ended_at": "2026-01-01T00:00:01Z"
    }
  ]
}
```

JSONL uses one object per line:

```jsonl
{"id":"fetch-1","tool":"http.fetch","input":{"url":"mock://fixture/api"},"error":"timeout","attempt":1,"retry_group":"fetch-api"}
{"id":"fetch-2","tool":"http.fetch","input":{"url":"mock://fixture/api"},"output":{"status":200},"attempt":2,"retry_group":"fetch-api"}
```

Accepted aliases:

- Tool name: `tool`, `name`, `tool_name`, `function`, `server_tool`, `mcp_tool`
- Input: `input`, `arguments`, `args`, `parameters`, `request`
- Output: `output`, `result`, `response`, `content`
- Error: `error`, `exception`, `failure`
- Duration: `duration_ms`, `latency_ms`, `duration`, or ISO `started_at`/`ended_at`

## Fixture Mock Format

Fixtures describe expected offline mock responses. The harness does not execute real tools; it compares transcript outputs/errors against mock expectations.

```json
{
  "strict": true,
  "responses": [
    {
      "tool": "web.search",
      "input_contains": {"q": "OpenAI Apps SDK"},
      "output_contains": {"results": [{"title": "Apps SDK reference"}]},
      "times": 1
    },
    {
      "tool": "shell.exec",
      "input": {"command": "python -m unittest"},
      "output": {"exit_code": 0, "stdout": "OK"}
    }
  ]
}
```

Rules:

- With `strict: true`, unmatched calls fail, and unused fixture entries fail.
- `input` means exact input object matching.
- `input_contains` means structured subset matching.
- `output` and `error` mean exact matching.
- `output_contains` means structured subset matching.
- `times` or `repeat` controls how often a fixture can match.

## Assertion Rules

Assertions live under the `assertions` object.

### Order

```json
{
  "order": {"mode": "exact", "sequence": ["web.search", "fs.read", "shell.exec"]}
}
```

Modes:

- `exact`: the full order must match.
- `prefix`: the transcript must start with the sequence.
- `contains`: the sequence must appear in order, with gaps allowed. A plain array defaults to this mode.

### Tool Presence

```json
{
  "required_tools": ["fs.read"],
  "forbidden_tools": ["secrets.read", "network.post"]
}
```

### Counts

```json
{
  "counts": {
    "shell.exec": {"max": 2},
    "fs.read": 1
  }
}
```

Supported operators: `eq`, `min`, `max`, `gt`, `gte`, `lt`, `lte`.

### Retries

```json
{
  "retries": {
    "max_attempts": 3,
    "require_retry_after_error": true
  }
}
```

Retry grouping uses `retry_group` or `operation_id` when present, otherwise `tool + id`.

### Errors and Recovery

```json
{
  "errors": {
    "allow": true,
    "max": 1,
    "recovery": {
      "within_calls": 1,
      "tool": "http.fetch",
      "require_success": true
    }
  }
}
```

### Budgets

```json
{
  "budget": {
    "max_calls": 10,
    "max_duration_ms": 30000,
    "per_tool": {
      "web.search": {"max_calls": 2, "max_duration_ms": 5000}
    }
  }
}
```

### Contracts

```json
{
  "contracts": [
    {
      "tool": "web.search",
      "required": true,
      "input_required": ["q"],
      "input_types": {"q": "string"},
      "output_required": ["results"],
      "output_types": {"results": "array"},
      "output_contains": {"results": [{"title": "Apps SDK reference"}]}
    }
  ]
}
```

Paths use dot notation for nested objects and arrays, such as `items.0.title`.

Supported types: `object`, `array`, `string`, `number`, `integer`, `boolean`, `null`.

## Reports

Reports can be declared in the config:

```json
{
  "reports": {
    "json": "work/report.json",
    "markdown": "work/report.md",
    "junit": "work/junit.xml"
  }
}
```

JSON is suitable for aggregation, Markdown for PR comments or human review, and JUnit XML for CI test dashboards.

## CI Integration

The repository includes `.github/workflows/ci.yml`:

```yaml
- name: Install package
  run: python -m pip install -e .
- name: Run tests
  run: python -m unittest discover -s tests -v
- name: Replay agent transcript
  run: tcrh run -c examples/configs/retry_error_recovery.json --junit-out work/junit.xml
```

For your own agent project, record tool calls as a build artifact and replay them in pull requests:

```bash
tcrh run \
  --transcript artifacts/latest-transcript.jsonl \
  --fixtures tests/fixtures/tool-mocks.json \
  --assertions tests/agent-contract.json \
  --junit-out test-results/tool-call-replay.xml
```

Before committing replay fixtures, add a redaction guard:

```bash
tcrh redact artifacts/latest-transcript.jsonl \
  --output artifacts/latest-transcript.redacted.jsonl \
  --summary-out artifacts/redaction-summary.json \
  --check
```

If `--check` returns `1`, the raw transcript contained redaction hits. Upload the summary as a CI artifact and commit the redacted transcript or use `tcrh scaffold --redact`.

## Agent and Tool Integration Notes

- Codex / Claude Code: record shell, filesystem, network, and MCP calls as JSONL, one tool call per line.
- MCP server: record method, params, result/error at the transport layer and map them to `tool`, `input`, `output`.
- OpenAI Apps SDK: record tool descriptor names, bridge inputs, and returned tool structures; use contracts to lock public fields outside `_meta`.
- Custom agents: instrument the tool dispatcher to record `id`, `tool`, `input`, `output`, `error`, `duration_ms`, and `attempt`.

## Limitations

- This version performs offline replay and assertions only; it does not execute real tools.
- Only JSON/JSONL transcripts are supported. Convert YAML, HAR, or protobuf first.
- Subset matching is structural containment, not full JSON Schema validation.
- Time budgets depend on transcript duration fields; missing durations count as `0ms`.
- Built-in redaction is rule-based, not a complete DLP or semantic security audit. Review redacted files and `redaction-summary.json` before committing production transcripts.
- Ordinary file paths and public documentation URLs are not redacted by default so replay fixtures remain useful. Redact sensitive path names at capture time or before commit when needed.

## Development

```bash
python -m pip install -e .
python -m unittest discover -s tests -v
tcrh run -c examples/configs/codex_success.json
```

Project layout:

- `src/tool_call_replay_harness/transcript.py`: transcript parsing and normalization.
- `src/tool_call_replay_harness/fixtures.py`: fixture mock matching.
- `src/tool_call_replay_harness/assertions.py`: order, retry, error, budget, and contract assertions.
- `src/tool_call_replay_harness/engine.py`: replay orchestration and statistics.
- `src/tool_call_replay_harness/reporters.py`: JSON, Markdown, and JUnit output.
- `src/tool_call_replay_harness/redaction.py`: transcript redaction and safe scaffold support.
- `src/tool_call_replay_harness/cli.py`: command-line entry point.
- `tests/`: standard-library `unittest` test suite.

Contribution guidelines:

- Avoid unnecessary runtime dependencies.
- Do not commit real tokens, private URLs, or personal information.
- New assertion rules should include positive and negative tests.
- CLI behavior changes should update README examples.
