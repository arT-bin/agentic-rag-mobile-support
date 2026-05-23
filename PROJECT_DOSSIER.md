# 项目档案：手机售后智能工单 Agent

## 1. 项目定位

本项目是一个面向手机售后场景的企业级 Agentic RAG 应用。系统通过多路检索、LangGraph Agent 编排、MCP 工具调用和全链路 Trace，帮助用户完成故障诊断、政策咨询、维修流程查询、荣耀服务中心查询和工单相关操作。

项目目标不是做一个单轮问答 Demo，而是把售后知识库、业务工具、模型容错、可观测性和会话记忆整合成一条可运行、可追踪、可扩展的工程链路。

## 2. 适用场景

- 用户咨询手机发热、充电慢、黑屏、卡顿、信号异常等故障处理方案。
- 用户查询保修、三包、寄修、到店维修等售后政策和流程。
- 用户查询附近荣耀授权服务中心、门店地址、维修点。
- 客服或售后系统需要创建工单、查询订单或维修进度。
- 面试、答辩或项目交付时展示 RAG 工程化、Agent 编排和可观测性能力。

## 3. 技术栈

| 层级 | 技术 |
| --- | --- |
| 后端 API | FastAPI |
| Agent 编排 | LangGraph `StateGraph` |
| RAG 检索 | Qdrant 向量检索、BM25、精确匹配、Hybrid RRF、Rerank |
| 模型 | DashScope 百炼，支持本地 fallback |
| 工具协议 | 兼容 MCP JSON-RPC，支持 `tools/list`、`tools/call` |
| 缓存与限流 | Redis |
| 数据库 | PostgreSQL |
| 监控 | Prometheus + Grafana |
| 前端 | React + TypeScript + Ant Design + Lucide |
| 部署 | Docker Compose |

## 4. 核心架构

```text
React Frontend
   |
   | /api/chat, /api/traces, /api/mcp
   v
FastAPI Backend
   |
   +-- LangGraph Agent
   |     +-- intent
   |     +-- query_rewrite
   |     +-- retrieve
   |     +-- postprocess
   |     +-- relevance_check
   |     +-- tool_select
   |     +-- mcp_tool_call
   |     +-- clarify
   |     +-- answer
   |     +-- trace_finalize
   |
   +-- RAG Service
   |     +-- Qdrant vector search
   |     +-- BM25 keyword search
   |     +-- exact match
   |     +-- rerank
   |     +-- context packing
   |
   +-- MCP Server / Client
   |     +-- service_center_query
   |     +-- ticket_create
   |     +-- order_query
   |
   +-- Trace Recorder
         +-- agent_traces
         +-- agent_trace_events
```

## 5. Agent 调用链

### 服务中心工具路径

```text
用户问题
-> /api/chat
-> intent: 工具调用 / 服务中心查询
-> route_by_intent: tool
-> tool_select: service_center_query
-> mcp_tool_call: MCP tools/call
-> service_center_query: 高德 Web Service 或本地兜底
-> answer
-> trace_finalize
```

代表问题：

```text
沈阳东北大学附近有没有荣耀服务中心
```

### 普通知识库 RAG 路径

```text
用户问题
-> /api/chat
-> intent: 知识库查询 / 故障诊断
-> route_by_intent: rag
-> query_rewrite
-> retrieve: vector + BM25 + exact + hybrid
-> postprocess: dedup + rerank + top_k
-> relevance_check
-> context packing
-> answer: DashScope 或本地 fallback
-> trace_finalize
```

代表问题：

```text
手机发热怎么办
```

### 澄清路径

```text
用户问题
-> intent: 澄清 / 信息不足
-> route_by_intent: clarify
-> clarify
-> answer
-> trace_finalize
```

## 6. MCP 工具档案

| 工具 | 描述 | 输入 | 输出 |
| --- | --- | --- | --- |
| `service_center_query` | 查询荣耀服务中心、附近门店、售后网点、维修点、到店地址 | `city`, `location`, `query`, `radius` | 城市、位置、服务中心列表、来源、提示 |
| `ticket_create` | 创建售后工单、报修或预约维修 | `summary`, `priority` | 工单 ID、优先级、摘要 |
| `order_query` | 查询订单、维修进度或物流状态 | `order_id` | 订单号、状态 |

MCP endpoint：

- `POST /api/mcp`
- `GET /api/mcp/tools`

示例：

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/list",
  "params": {}
}
```

## 7. Trace 与可观测性

每次 `/api/chat` 都会生成 `trace_id`，并记录事件式 Trace：

- 节点开始 / 结束事件
- 条件路由事件
- MCP 工具调用事件
- 检索与后处理摘要
- LLM 调用摘要
- fallback、低相关、错误事件

查询接口：

- `GET /api/traces/{trace_id}`
- `GET /api/sessions/{session_id}/traces`

Prometheus 新增关键指标：

- `rag_agent_node_latency_seconds`
- `rag_mcp_tool_call_total`
- `rag_mcp_tool_latency_seconds`
- `rag_mcp_tool_error_total`
- `rag_query_rewrite_total`
- `rag_low_relevance_total`
- `rag_langgraph_path_total`

## 8. 关键文件索引

| 文件 | 作用 |
| --- | --- |
| `backend/app/services/agent/graph.py` | LangGraph Agent 图和条件路由 |
| `backend/app/services/agent/nodes.py` | Agent 节点实现、意图识别、query rewrite、context packing |
| `backend/app/services/mcp/registry.py` | MCP JSON-RPC server/client 兼容层 |
| `backend/app/services/mcp/factory.py` | MCP server/client 装配 |
| `backend/app/services/mcp/service_center.py` | 高德服务中心查询工具和本地兜底 |
| `backend/app/services/trace.py` | Trace 事件记录、持久化、查询 |
| `backend/app/api/routes.py` | Chat、MCP、Trace、知识库任务 API |
| `backend/app/db/init_db.sql` | 文档、会话、Trace 表结构 |
| `frontend/src/App.tsx` | 对话页、Trace 时间线、知识库状态 UI |
| `grafana/dashboards/rag-dashboard.json` | Grafana 可观测性面板 |

## 9. 部署与访问

启动：

```bash
docker compose up -d --build
```

服务地址：

| 服务 | 地址 |
| --- | --- |
| 后端 API | http://localhost:8000 |
| API 文档 | http://localhost:8000/docs |
| Qdrant | http://localhost:6333 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3001 |

前端开发：

```bash
cd frontend
npm install
npm run dev
```

## 10. 环境变量

| 变量 | 说明 |
| --- | --- |
| `DASHSCOPE_API_KEY` | 百炼模型 API Key，未配置时走本地 fallback |
| `AMAP_WEB_SERVICE_KEY` | 高德 Web Service Key，服务中心查询优先使用 |
| `QDRANT_URL` | Qdrant 地址 |
| `REDIS_URL` | Redis 地址 |
| `DATABASE_URL` | PostgreSQL 连接串 |

安全约束：

- 不在 README、Trace、日志中打印真实 API Key。
- Trace 只记录可审计摘要，不记录模型隐藏推理链。

## 11. 测试与验证

```bash
python -m compileall backend/app backend/tests
python -m unittest discover -s backend/tests -v
docker compose config --quiet
docker compose up -d --build
```

接口验证：

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d "{\"question\":\"手机发热怎么办\",\"session_id\":\"demo\"}"

curl http://localhost:8000/api/mcp/tools
curl -L http://localhost:8000/metrics/
```

## 12. 当前完成度

已完成：

- 真实 LangGraph 多节点 Agent 编排。
- MCP `tools/list`、`tools/call` 兼容协议层。
- 服务中心、工单、订单三个 MCP 工具。
- 混合检索、rerank、query rewrite、context packing。
- Trace 事件化和 PostgreSQL 持久化。
- Prometheus / Grafana 新增 Agent 与 MCP 指标。
- 前端 Trace 时间线展示。

仍可增强：

- MCP 可以进一步升级为官方 SDK stdio / SSE 独立服务部署。
- 模型路由可以扩展为多模型策略引擎。
- token 与成本统计可接入更精确的模型账单和用量审计。
- 服务中心本地兜底样例可扩展为正式门店数据表。

## 13. 面试讲法

一句话介绍：

> 这是一个手机售后场景的企业级 Agentic RAG 系统，我用 LangGraph 做多节点编排，用混合检索和 rerank 提升知识召回，用 MCP 协议接入服务中心等业务工具，并用事件式 Trace、Prometheus 和 Grafana 做全链路可观测。

重点展开：

- 技术深度：LangGraph 条件图、Hybrid RAG、MCP、Trace 持久化。
- 工程能力：FastAPI、Redis、PostgreSQL、Qdrant、Docker Compose、监控面板。
- 业务价值：故障诊断、服务中心查询、追问兜底、引用来源、客服提效。
- 生产意识：限流、熔断、fallback、敏感信息不入日志。
