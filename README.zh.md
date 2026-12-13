# schema-pi-contract-gate

[English](README.md) | **中文**

面向 **树莓派 4B（4 GB 内存，Cortex-A72 ARM64）** 嵌入式 AI 工作流的 100% 纯 CPU 本地化契约校验与脱敏网关——基于未修改的独立开源项目 [`keleshev/schema`](https://github.com/keleshev/schema)（MIT 协议）构建，提供严格 RFC-8259 JSON 准入、反 Pickle 拦截、$O(1)$ 键分派与 15 类 OOD 凭证精确脱敏。

## 系统架构

```mermaid
flowchart LR
    A[JSON / SLM 工具调用载荷] --> B[Pi 4B 资源守卫: 4 GB 内存上限 + 75C/80C 温控]
    B --> C[反 Pickle 与严格 RFC-8259 准入]
    C --> D[O1 字面键分派与防 ReDoS 校验引擎]
    D --> E[15 类 OOD 凭证全量脱敏器]
    E --> F[(SQLite WAL synchronous=FULL 审计库)]
    D -.同台对比.-> G[原始锁定 keleshev/schema 基线]
```

## 三层基准结果（10/10 CI 门禁通过）

在本地 CPU 上基于仓库外密封外部数据集运行验证（指标见 `docs/test_metrics.json`，源码哈希零漂移）：

| 评测层级与公开数据集 | 核心指标 | 硬化增强引擎 | 原始基线 (`keleshev/schema`) |
| :--- | :--- | :---: | :---: |
| **Tier 1** · `JSON-Schema-Test-Suite`（MIT，707 用例） | 契约校验准确率 | **96.89%** | 59.97% |
| **Tier 1** · `JSON-Schema-Test-Suite` | P50 / P95 / P99 延迟 | **0.021 / 0.061 / 0.117 ms** | P95 0.012 ms |
| **Tier 1** · `SchemaStore`（Apache-2.0，24 样本） | 生产配置校验通过 | **20 / 24** | 23 / 24 |
| **Tier 1** · 220 通道宽对象键匹配 | 平均校验耗时 | **0.3243 ms**（**提速 243.4 倍**） | 78.9354 ms |
| **Tier 2** · JSONTestSuite | 畸形输入拒绝 | **188 / 188（100.0%）** | 未评测 |
| **Tier 2** · JSONTestSuite | 有效输入准入 | **93 / 95**，另外 2 例含重复键 | 未评测 |
| **Tier 2** · 对抗套件 | 风险输入拦截 | **6 / 6（100.0%）**，硬化解析器崩溃 0 次 | 崩溃或不安全放行合计 3 次 |
| **Tier 3** · 程序生成的凭证与诱饵 | 全跨度召回 / 良性误报 | **15 / 15（100.0%）**，**0 / 18（0.0%）** | 异常内含凭证，返回前已脱敏 |
| **Tier 3** · Pi 4B 护栏与 WAL 持久性 | RSS / 80°C 熔断 / WAL | **51.23 MB / 503 熔断 / FULL** | 未评测 |

这些数据来自本地 CPU。4 GB 上限与温控采用树莓派预算及模拟温度。尚无实体树莓派测量。707 例来自统一测试集，含旧版草案语义。硬化引擎支持有限的 JSON Schema 子集，4 个 SchemaStore 正例因不支持的正则表达式或未解析引用而被拒绝。上游源码保持原样，适配器只转换部分约束并使用安全正则匹配。220 键加速比仅适用于该项工作负载。完整发布结论见[审计报告](docs/AUDIT_AND_TEST_REPORT.md)。

## 控制台实时界面（Warm Swiss Editorial Inspector · 浅色 / 深色 · 中英双语）

| 中文契约校验审查台（1440 浅色） | 中文 15 类凭证取证脱敏台（1440 深色） |
| :---: | :---: |
| ![Validator Desktop Light ZH](docs/screenshots/08_desktop_1440_light_validator_zh.png) | ![Redaction Desktop Dark ZH](docs/screenshots/09_desktop_1440_dark_redaction_zh.png) |

| 校验对比台（1440 浅色 EN） | 对抗探测与无假绿（1440 深色 EN） |
| :---: | :---: |
| ![Validator Desktop Light](docs/screenshots/01_desktop_1440_light_validator.png) | ![Adversarial Dark](docs/screenshots/02_desktop_1440_dark_validator_adv.png) |

| 三层基准面板（1440 浅色） | 15 类密钥脱敏（1440 深色） | SQLite WAL 审计（1440 浅色） |
| :---: | :---: | :---: |
| ![Benchmarks](docs/screenshots/03_desktop_1440_light_benchmarks.png) | ![Redaction](docs/screenshots/04_desktop_1440_dark_redaction.png) | ![Audit Log](docs/screenshots/05_desktop_1440_light_audit.png) |

| 768px 平板自适应视图 | 375px 移动端双行顶栏 |
| :---: | :---: |
| ![Tablet 768](docs/screenshots/06_tablet_768_light_validator.png) | ![Mobile 375](docs/screenshots/07_mobile_375_dark_validator.png) |

## API 接口（8 个路由）

完整接口规范见 [API_CONTRACT.md](docs/API_CONTRACT.md)，与运行态字节级一致的 OpenAPI 导出见 [openapi.json](backend/docs/openapi.json)。

| 方法与路径 | 功能说明 |
| :--- | :--- |
| `GET /health` | 服务健康检查、上游基线提交哈希、温控与内存状态 |
| `GET /api/system/telemetry` | Pi 4B 内存余量、75°C/80°C 温控状态、WAL 模式与基线完整性 |
| `GET /api/contracts` | 内置边缘遥测、SLM 工具调用与宽通道契约预设 |
| `POST /api/validate` | 执行载荷校验（支持 `hardened`、`upstream_baseline`、`compare`） |
| `POST /api/validate/batch` | 温控自适应批量校验与 P50/P95 延迟统计 |
| `POST /api/redact` | 15 类 OOD 凭证全跨度精确脱敏 |
| `GET /api/benchmarks/latest` | 失效闭合（Fail-Closed）的基准溯源与 10/10 门禁查询 |
| `GET /api/audit/events` | 查询 SQLite WAL（`synchronous=FULL`）脱敏审计日志 |

## 三步快速启动

```bash
# 1. 创建环境并运行后端测试
uv venv .venv --python 3.12
uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
.venv/Scripts/python.exe -B -m pytest tests/backend

# 2. 启动纯 CPU 本地 API 服务
.venv/Scripts/python.exe -B -m uvicorn schema_pi_gate.api:app --host 127.0.0.1 --port 8000

# 3. 启动 React 19 Apple HIG 控制台
cd frontend && npm ci && npm run dev
```

## 文档与版权说明

- [使用指南](docs/USAGE_GUIDE.md) · [API 契约](docs/API_CONTRACT.md) · [选题方案](docs/01_TOPIC_PROPOSAL.md) · [外部数据集说明](datasets/README.md) · [审计与测试报告](docs/AUDIT_AND_TEST_REPORT.md)
- 本项目采用 **MIT 协议**（[LICENSE](LICENSE)），完整保留上游 [`keleshev/schema`](https://github.com/keleshev/schema) 原始版权声明，未修改的原始基线固定保存于 `backend/upstream_baseline/`。
