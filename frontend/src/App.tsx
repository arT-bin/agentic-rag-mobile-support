import { useMemo, useState } from "react";
import { Button, ConfigProvider, Descriptions, Input, Layout, List, Segmented, Space, Tag, Timeline, Typography } from "antd";
import { Send, Wrench, Search, Database } from "lucide-react";

const { Header, Content, Sider } = Layout;

type Source = {
  doc_id: string;
  chunk_id: string;
  title: string;
  snippet: string;
  score: number;
  source_url?: string;
};

type Message = {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  trace?: Record<string, unknown>;
  low_relevance_warning?: boolean;
  need_followup?: boolean;
  followup_question?: string;
};

type TraceEvent = {
  event_id: string;
  step: string;
  node: string;
  status: string;
  input_summary?: string;
  output_summary?: string;
  tool_name?: string;
  tool_args?: Record<string, unknown>;
  tool_result?: Record<string, unknown>;
  latency_ms?: number;
  created_at?: string;
};

const examples = ["手机发热怎么办？", "北京附近服务中心在哪里？", "手机充电很慢怎么办？"];

export function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState(examples[0]);
  const [loading, setLoading] = useState(false);
  const [view, setView] = useState("chat");

  const lastTrace = useMemo(() => [...messages].reverse().find((item) => item.trace)?.trace, [messages]);
  const traceEvents = useMemo(() => ((lastTrace?.events as TraceEvent[] | undefined) ?? []), [lastTrace]);

  async function send() {
    const text = question.trim();
    if (!text || loading) return;
    setMessages((items) => [...items, { role: "user", content: text }]);
    setQuestion("");
    setLoading(true);
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json", "x-user-id": "frontend-demo" },
        body: JSON.stringify({ question: text, top_k: 5, session_id: "frontend-demo" })
      });
      const data = await response.json();
      setMessages((items) => [
        ...items,
        {
          role: "assistant",
          content: data.answer,
          sources: data.sources,
          trace: data.trace,
          low_relevance_warning: data.low_relevance_warning,
          need_followup: data.need_followup,
          followup_question: data.followup_question
        }
      ]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <ConfigProvider theme={{ token: { colorPrimary: "#1677ff", borderRadius: 6 } }}>
      <Layout className="shell">
        <Header className="topbar">
          <Space>
            <Wrench size={20} />
            <Typography.Title level={4}>手机售后智能工单 Agent</Typography.Title>
          </Space>
          <Segmented
            value={view}
            onChange={(value) => setView(String(value))}
            options={[
              { label: "对话", value: "chat" },
              { label: "检索链路", value: "trace" },
              { label: "知识库", value: "knowledge" }
            ]}
          />
        </Header>
        <Layout>
          <Sider width={280} className="side">
            <Typography.Text type="secondary">示例问题</Typography.Text>
            <List
              dataSource={examples}
              renderItem={(item) => (
                <List.Item>
                  <Button block onClick={() => setQuestion(item)}>
                    {item}
                  </Button>
                </List.Item>
              )}
            />
          </Sider>
          <Content className="content">
            {view === "chat" && (
              <main className="chat">
                <div className="messages">
                  {messages.map((message, index) => (
                    <section key={index} className={`message ${message.role}`}>
                      {message.low_relevance_warning ? (
                        <div className="warning-banner">提示：检索结果相关性较低，建议提供更多细节信息</div>
                      ) : null}
                      <Typography.Paragraph>{message.content}</Typography.Paragraph>
                      {message.need_followup && message.followup_question ? (
                        <div className="followup-question">
                          <strong>追问：</strong>
                          {message.followup_question}
                        </div>
                      ) : null}
                      {message.sources?.length ? (
                        <Space wrap>
                          {message.sources.map((source) => (
                            <Tag key={source.chunk_id} icon={<Database size={12} />}>
                              {source.title}
                            </Tag>
                          ))}
                        </Space>
                      ) : null}
                    </section>
                  ))}
                </div>
                <div className="composer">
                  <Input.TextArea
                    value={question}
                    onChange={(event) => setQuestion(event.target.value)}
                    autoSize={{ minRows: 2, maxRows: 5 }}
                    onPressEnter={(event) => {
                      if (!event.shiftKey) {
                        event.preventDefault();
                        void send();
                      }
                    }}
                  />
                  <Button type="primary" icon={<Send size={16} />} loading={loading} onClick={send}>
                    发送
                  </Button>
                </div>
              </main>
            )}
            {view === "trace" && (
              <main className="panel">
                <Typography.Title level={4}>Trace 时间线</Typography.Title>
                <Descriptions size="small" column={2} className="trace-meta">
                  <Descriptions.Item label="trace_id">{String(lastTrace?.trace_id ?? "-")}</Descriptions.Item>
                  <Descriptions.Item label="route">{String(lastTrace?.route ?? "-")}</Descriptions.Item>
                  <Descriptions.Item label="intent">{JSON.stringify(lastTrace?.intent ?? {})}</Descriptions.Item>
                  <Descriptions.Item label="latency_ms">{String(lastTrace?.latency_ms ?? "-")}</Descriptions.Item>
                </Descriptions>
                <Timeline
                  items={traceEvents.map((event) => ({
                    dot: event.step === "tool_call" ? <Wrench size={14} /> : <Search size={14} />,
                    color: event.status === "error" ? "red" : event.status === "start" ? "blue" : "green",
                    children: (
                      <section className="trace-event">
                        <Space wrap>
                          <Tag>{event.step}</Tag>
                          <Tag color={event.status === "error" ? "red" : "green"}>{event.status}</Tag>
                          <Typography.Text strong>{event.node}</Typography.Text>
                          {event.latency_ms ? <Typography.Text type="secondary">{event.latency_ms} ms</Typography.Text> : null}
                        </Space>
                        {event.output_summary ? <Typography.Paragraph>{event.output_summary}</Typography.Paragraph> : null}
                        {event.tool_name ? (
                          <pre>{JSON.stringify({ args: event.tool_args, result: event.tool_result }, null, 2)}</pre>
                        ) : null}
                      </section>
                    )
                  }))}
                />
              </main>
            )}
            {view === "knowledge" && (
              <main className="panel">
                <Typography.Title level={4}>知识库状态</Typography.Title>
                <Typography.Paragraph>
                  当前后端已导入荣耀官网文档与售后 FAQ，可通过 Qdrant Dashboard 查看向量集合。
                </Typography.Paragraph>
              </main>
            )}
          </Content>
        </Layout>
      </Layout>
    </ConfigProvider>
  );
}
