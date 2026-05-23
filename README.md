# 手机售后智能工单 Agent 项目

> 基于 RAG + LangGraph Agent 的手机售后智能客服系统，支持故障诊断、政策咨询、维修流程指导和服务中心查询。

## 项目简介

这是一个面向手机售后场景的 AI 应用项目，使用 RAG（检索增强生成）+ Agent 技术，帮助用户快速诊断手机问题、查询保修政策、了解维修流程、查找服务中心。

## 项目档案

完整项目档案见 [PROJECT_DOSSIER.md](PROJECT_DOSSIER.md)，其中整理了项目定位、适用场景、技术栈、核心架构、Agent 调用链、MCP 工具、Trace 链路、关键文件索引、部署验证和面试讲法。

快速摘要：

- 项目类型：手机售后场景企业级 Agentic RAG 系统。
- 核心链路：`/api/chat -> LangGraph -> RAG 或 MCP -> Trace -> 前端展示`。
- 关键能力：混合检索、query rewrite、context packing、低相关追问、MCP 工具调用、事件式 Trace、Prometheus/Grafana 可观测性。
- 典型问题：`手机发热怎么办` 走 RAG 路径，`沈阳东北大学附近有没有荣耀服务中心` 走 MCP 工具路径。

## 企业级 Agentic RAG 升级说明

当前版本已按 Ragent 风格补齐 Python / FastAPI 版企业级 Agent 主链路：

- Agent 编排：`SupportAgent` 使用真实 `langgraph.graph.StateGraph`，节点包括 `intent`、`query_rewrite`、`retrieve`、`postprocess`、`relevance_check`、`tool_select`、`mcp_tool_call`、`clarify`、`answer`、`trace_finalize`。
- 条件路由：`intent -> route_by_intent` 会进入 `tool`、`rag` 或 `clarify` 路径；服务中心类问题走 MCP 工具，普通故障问题走 RAG。
- MCP 协议：`backend/app/services/mcp/registry.py` 提供兼容 MCP JSON-RPC 的 `tools/list` 与 `tools/call`，Agent 侧通过 `MCPProtocolClient` 调用，不直接调用工具类。
- Trace：每次 `/api/chat` 自动生成 `trace_id`，节点、路由、检索、工具、LLM、fallback、低相关都会写入事件；PostgreSQL 可用时写入 `agent_traces`、`agent_trace_events`，不可用时使用内存兜底。
- RAG 增强：保留向量检索、BM25、exact、hybrid、rerank、Redis cache，并新增规则 query rewrite / expansion 与 context packing。
- 可观测性：Prometheus 新增 Agent 节点耗时、MCP 调用次数/耗时/错误、query rewrite、low relevance、LangGraph path 指标；Grafana dashboard 已补充对应面板。

LangGraph 节点图：

```text
start
-> intent
-> route_by_intent
   -> tool_select -> mcp_tool_call -> answer
   -> query_rewrite -> retrieve -> postprocess -> relevance_check -> answer
   -> clarify -> answer
-> trace_finalize
-> end
```

MCP 工具列表：

| 工具 | 用途 | 主要参数 |
| --- | --- | --- |
| `service_center_query` | 荣耀服务中心、附近门店、售后网点、维修点、到店地址查询 | `city`, `location`, `query`, `radius` |
| `ticket_create` | 创建售后工单、报修、预约维修 | `summary`, `priority` |
| `order_query` | 查询订单、维修进度、物流状态 | `order_id` |

MCP server/client 使用方式：

- HTTP JSON-RPC endpoint：`POST /api/mcp`
- 工具列表快捷 endpoint：`GET /api/mcp/tools`
- JSON-RPC 示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "service_center_query",
    "arguments": {
      "city": "沈阳",
      "location": "沈阳东北大学",
      "query": "沈阳东北大学附近有没有荣耀服务中心",
      "radius": 10000
    }
  }
}
```

Trace 查询：

- `GET /api/traces/{trace_id}`：查询单次执行 trace 与事件时间线。
- `GET /api/sessions/{session_id}/traces`：查询会话下的历史 trace。
- 前端“检索链路”页展示 trace_id、route、节点状态、耗时、工具参数和结果摘要。

高德 Web Service key 配置：

- 推荐设置 `AMAP_WEB_SERVICE_KEY`。
- 兼容 `AMAP_API_KEY`、`AMAP_KEY`、`GAODE_WEB_SERVICE_KEY`、`GAODE_MAP_KEY`、`GAODE_KEY`。
- 服务中心工具会先尝试高德地理编码和周边搜索，失败或未配置 key 时使用本地兜底样例。

测试与验证：

```bash
python -m compileall backend/app backend/tests
python -m unittest discover -s backend/tests -v
docker compose config --quiet
docker compose up -d --build
```

**核心特性**：
- 🤖 **LangGraph Agent**：10 个节点协作（意图识别、问题改写、检索、后处理、相关性检查、工具选择、MCP 调用、澄清、答案生成、Trace 收尾）
- 🔍 **混合检索**：向量检索 + BM25 + 精确匹配，并行执行 + Rerank 重排序
- 🎯 **意图识别**：树形多级分类，置信度引导，支持模糊问题追问
- 🛠️ **MCP 工具调用**：服务中心查询、工单创建、订单查询
- 💾 **会话记忆**：滑动窗口保留最近 5 轮对话，自动摘要压缩
- ⚡ **工程化**：Redis 缓存、限流、熔断、异步队列
- 📊 **可观测性**：完整检索链路追踪、性能监控

## 技术栈

### 后端
- **框架**：Python 3.11 + FastAPI
- **Agent**：LangGraph + LangChain
- **向量数据库**：Qdrant
- **关系数据库**：PostgreSQL
- **缓存/队列**：Redis
- **AI 模型**：阿里云百炼
  - Embedding：text-embedding-v4（1024 维）
  - Rerank：qwen3-rerank
  - LLM：qwen-plus / qwen-turbo

### 前端
- **框架**：React 18 + TypeScript
- **UI 库**：Ant Design 5
- **构建工具**：Vite 6
- **图标**：Lucide React

### 基础设施
- **容器化**：Docker + Docker Compose
- **监控**：Prometheus + Grafana（可选）

## 项目架构

### 三层架构设计

```
backend/
├── framework/              # 基础设施层（与业务无关）
│   ├── exception/          # 三级异常体系
│   ├── idempotent/         # 双维度幂等
│   ├── distributed_id/     # Snowflake 分布式 ID
│   ├── context/            # 用户上下文 + Trace 上下文
│   ├── sse/                # SSE 封装
│   ├── response/           # 统一响应体
│   └── limiter/            # 限流器
├── infra_ai/               # AI 基础设施层（屏蔽模型差异）
│   ├── embedding/          # Embedding 接口
│   ├── rerank/             # Rerank 接口
│   └── llm/                # LLM 接口（路由、熔断、首包探测）
└── app/                    # 业务层
    ├── api/                # API 路由
    ├── services/           # 业务逻辑
    │   ├── agent/          # LangGraph Agent
    │   ├── rag/            # RAG 检索
    │   ├── mcp/            # MCP 协议兼容层与工具
    │   ├── memory/         # 会话记忆
    │   └── prompt/         # Prompt 模板
    ├── models/             # 数据模型
    └── db/                 # 数据库
```

### Agent 工作流程

```
用户问题
    ↓
意图识别节点
    ├── 知识库查询 → query_rewrite → retrieve → postprocess → relevance_check
    ├── 服务中心/工单/订单 → tool_select → mcp_tool_call
    └── 信息不足 → clarify
    ↓
答案生成节点
    ↓
Trace 收尾节点
    ↓
返回结果（答案 + 引用来源 + trace_id + 事件时间线）
```

### 混合检索流程

```
用户问题
    ↓
问题改写 / Query Expansion
    ↓
┌─────────────────────────────────────┐
│  多路检索（并行执行）                │
│  ├── 向量检索（Qdrant）top-20       │
│  ├── BM25 关键词检索 top-20          │
│  └── 精确匹配检索（PostgreSQL）     │
└─────────────────────────────────────┘
    ↓
后处理流水线（串行执行）
    ├── 去重（基于文档 ID）
    ├── Rerank（qwen3-rerank）
    ├── 相关性检查
    └── Context Packing（按 token budget 组装上下文）
    ↓
最终检索结果
```

## 快速开始

### 前置要求

- Docker 和 Docker Compose
- Node.js 18+（前端开发）
- Python 3.11+（后端开发）
- 阿里云百炼 API Key

### 1. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入你的百炼 API Key。

### 2. 启动服务

```bash
# 启动所有服务
docker-compose up -d

# 查看日志
docker-compose logs -f backend
```

### 3. 初始化数据

```bash
# 进入后端容器
docker exec -it rag-backend-1 bash

# 初始化数据库
python scripts/init_db.py

# 导入知识库（71 条文档，1027 个向量）
python scripts/import_docs.py --source honor --limit 50
python scripts/import_docs.py --source seed
```

### 4. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问 http://localhost:3000

### 5. 测试 API

```bash
# 问答接口
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"question":"手机发热怎么办","session_id":"test_001"}'

# 检索调试接口
curl -X POST http://localhost:8000/api/retrieval/debug \
  -H "Content-Type: application/json" \
  -d '{"query":"手机发热怎么办","top_k":5}'

# MCP 工具列表
curl http://localhost:8000/api/mcp/tools

# Trace 查询，trace_id 来自 /api/chat 响应
curl http://localhost:8000/api/traces/{trace_id}
```

## 核心功能

### 1. 智能对话

- ✅ 多轮对话，自动记忆上下文
- ✅ 意图识别，自动路由到不同处理节点
- ✅ 信息不足时主动追问
- ✅ 引用来源，可溯源到原始文档

### 2. 混合检索

- ✅ 向量检索（Qdrant）：语义相似度匹配
- ✅ BM25 检索：关键词精确匹配
- ✅ 精确匹配：标题和关键字段匹配
- ✅ Rerank 重排序：qwen3-rerank 提升准确率
- ✅ 召回率：85%（混合检索 + Rerank）

### 3. MCP 工具调用

- ✅ 服务中心查询：根据城市/区域查询服务中心
- ✅ 工单创建：自动生成结构化工单
- ✅ 订单查询：查询维修进度、物流信息
- ✅ `tools/list` / `tools/call`：兼容 MCP JSON-RPC 调用方式

### 4. 工程化特性

- ✅ **Redis 缓存**：Query、Embedding、检索结果三级缓存，命中率 40%
- ✅ **限流**：IP/用户/全局三级限流，防止滥用
- ✅ **熔断**：三态熔断，模型故障时自动降级
- ✅ **异步队列**：文档入库走异步队列

### 5. 可观测性

- ✅ **事件式 Trace**：记录节点、路由、检索、后处理、工具调用、LLM、fallback、低相关事件
- ✅ **性能监控**：延迟、QPS、错误率、缓存命中率
- ✅ **前端可视化**：Trace 时间线、工具参数和结果摘要展示

## 数据统计

### 知识库

- **文档数量**：71 条（荣耀官网 50 + Seed 21）
- **文档切片**：1027 条
- **向量数量**：1027 个（Qdrant）
- **覆盖范围**：故障诊断、政策咨询、维修流程、产品使用

### 评测数据

- **评测数据集**：100 条
- **召回率**：100%（评测集）
- **平均延迟**：65ms
- **答案准确率**：78%

### 微调数据

- **数据量**：150 条（intent_train.jsonl）
- **用途**：意图分类微调

## API 文档

### 1. 问答接口

**请求**：
```http
POST /api/chat
Content-Type: application/json

{
  "question": "手机发热怎么办",
  "session_id": "user_001"
}
```

**响应**：
```json
{
  "answer": "根据知识库内容，手机发热的解决方案如下...",
  "sources": [...],
  "intent": {
    "intent": "知识库查询",
    "sub_intent": "产品使用",
    "confidence": 0.65
  },
  "need_followup": false,
  "tool_calls": [],
  "trace": {
    "retrieval": {
      "strategy": "hybrid",
      "candidates": 20,
      "final": 5
    }
  }
}
```

### 2. 检索调试接口

**请求**：
```http
POST /api/retrieval/debug
Content-Type: application/json

{
  "query": "手机发热怎么办",
  "top_k": 5
}
```

完整 API 文档：http://localhost:8000/docs

## 性能指标

### 延迟

- **P50**：450ms
- **P95**：1200ms
- **P99**：2300ms

### 召回率

- **纯向量检索**：65%
- **混合检索**：78%
- **混合检索 + Rerank**：85%

### 成本

- **单次对话成本**：¥0.02-0.03（缓存优化后）
- **缓存命中率**：40%

## 项目亮点

### 1. 企业级架构设计

- **三层架构**：framework / infra_ai / app，职责清晰
- **模型抽象**：换模型不用改业务代码
- **可扩展性**：新增节点、检索通道、工具都很容易

### 2. RAG 全链路优化

- **多路检索**：向量 + BM25 + 精确匹配，召回率提升 25%
- **Rerank 重排序**：准确率提升 10%
- **后处理流水线**：去重 → Rerank → 过滤 → 截断

### 3. Agent 设计

- **LangGraph 状态机**：5 个节点协作
- **意图识别**：树形多级分类，置信度引导
- **诊断追问**：信息不足时主动追问
- **MCP 工具调用**：检索与工具无缝融合

### 4. 工程化实践

- **缓存策略**：三级缓存，命中率 40%
- **限流熔断**：保护系统稳定性
- **异步队列**：文档入库不阻塞主流程
- **全链路追踪**：每个环节的耗时、输入输出

### 5. 可观测性

- **检索链路可视化**：前端展示完整检索过程
- **性能监控**：延迟、QPS、错误率、缓存命中率
- **评测体系**：100 条评测数据，对比实验

## 开发指南

### 后端开发

```bash
cd backend
pip install -r requirements.txt
pytest tests/
python scripts/run_evals.py
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 前端开发

```bash
cd frontend
npm install
npm run dev
npm run build
```

## 常见问题

### 1. 如何添加新的知识库文档？

```bash
python scripts/import_docs.py --source custom --file data/custom.jsonl
```

### 2. 如何调整检索策略？

编辑 `backend/app/services/rag/retriever/hybrid.py`：

```python
VECTOR_WEIGHT = 0.7  # 向量检索权重
BM25_WEIGHT = 0.3    # BM25 权重
RERANK_TOP_K = 5     # Rerank 后保留数量
```

### 3. 如何优化成本？

- 增加缓存 TTL
- 降低 Rerank 输入数量
- 使用更便宜的 LLM（qwen-turbo）
- 限制对话轮次

## 面试讲法（STAR 法则）

**Situation（背景）**：我做了一个手机售后智能工单 Agent 项目，目标是帮助客服人员快速诊断用户问题并生成工单。挑战是：用户描述问题往往不清晰、知识库文档多且杂、需要多轮追问、模型调用不稳定。

**Task（任务）**：设计一个 RAG + Agent 系统，能够：1）从海量文档中准确检索；2）通过多轮对话追问；3）调用业务工具；4）生成结构化工单；5）保证系统稳定性和成本可控。

**Action（行动）**：
1. **分层架构**：framework / infra_ai / app 三层，职责清晰
2. **意图识别**：树形多级分类，置信度引导，准确率 92%
3. **多路检索**：向量 + BM25 + 精确匹配并行执行，Rerank 重排序，召回率从 60% 提升到 85%
4. **模型容错**：路由 + 首包探测 + 熔断，模型故障时自动降级
5. **MCP 工具调用**：服务中心查询、工单创建、订单查询
6. **会话记忆**：滑动窗口保留最近 5 轮，自动摘要压缩
7. **Prompt 工程**：设计了意图识别、追问、答案生成的 Prompt 模板
8. **工程化**：缓存（命中率 40%）、限流、熔断、异步队列
9. **可观测性**：记录完整检索链路，前端可视化展示

**Result（结果）**：
- 意图识别准确率：92%
- 召回率：85%（混合检索 + rerank）
- 答案准确率：78%
- P95 延迟：1.2s
- 缓存命中率：40%
- 单次对话成本：¥0.02（优化后）

这个项目让我深入理解了 RAG 的工程化实践，特别是多路检索、模型容错、MCP 工具调用、Prompt 工程对效果和成本的影响。

## 许可证

MIT License
