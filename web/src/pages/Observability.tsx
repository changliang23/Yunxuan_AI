import { useEffect, useState } from 'react'
import {
  Row, Col, Card, Table, Tabs, Button, Space, Input, Select, Tag,
  Typography, Statistic, Spin, Empty, Alert,
} from 'antd'
import {
  LineChartOutlined,
  ThunderboltOutlined,
  WarningOutlined,
  ClockCircleOutlined,
  SearchOutlined,
  ApiOutlined,
  RobotOutlined,
  ReloadOutlined,
  LinkOutlined,
} from '@ant-design/icons'
import ReactECharts from 'echarts-for-react'
import {
  getMetrics,
  getLatencyTrend,
  getTokenTrend,
  searchTraces,
  getLogs,
  getTrajectory,
  getTracingBackends,
  getLangfuseSummary,
  type MetricsResponse,
  type LangfuseSummary,
  type LatencyBucket,
  type TokenBucket,
} from '@/api/observability'

const { Title } = Typography

export default function ObservabilityPage() {
  const [activeTab, setActiveTab] = useState('metrics')
  const [loading, setLoading] = useState(false)
  const [metrics, setMetrics] = useState<any>(null)
  const [latencyBuckets, setLatencyBuckets] = useState<LatencyBucket[]>([])
  const [tokenBuckets, setTokenBuckets] = useState<TokenBucket[]>([])
  const [traces, setTraces] = useState<any[]>([])
  const [tracesTotal, setTracesTotal] = useState(0)
  const [logs, setLogs] = useState<any[]>([])
  const [backends, setBackends] = useState<any[]>([])
  const [trajectoryData, setTrajectoryData] = useState<any>(null)
  const [workflowId, setWorkflowId] = useState('')
  const [loadingTrajectory, setLoadingTrajectory] = useState(false)
  const [lfSummary, setLfSummary] = useState<LangfuseSummary | null>(null)
  const [lfDays, setLfDays] = useState(7)
  const [lfLoading, setLfLoading] = useState(false)

  useEffect(() => {
    loadMetrics()
    loadBackends()
  }, [])

  const loadMetrics = async () => {
    try {
      setLoading(true)
      const [m, latency, token] = await Promise.allSettled([
        getMetrics(),
        getLatencyTrend(),
        getTokenTrend(),
      ]).then((rs) => rs.map((r) => (r.status === 'fulfilled' ? r.value : null)))
      if (m) setMetrics(m)
      if (latency) setLatencyBuckets((latency as any).buckets || [])
      if (token) setTokenBuckets((token as any).buckets || [])
    } catch (e) {
      console.error('加载指标失败', e)
    } finally {
      setLoading(false)
    }
  }

  const loadTraces = async (params?: Record<string, any>) => {
    try {
      setLoading(true)
      const res: any = await searchTraces(params || { limit: 10, page: 1 })
      setTraces(res.traces || [])
      setTracesTotal(res.total || 0)
    } catch (e) {
      console.error('加载链路失败', e)
    } finally {
      setLoading(false)
    }
  }

  const loadLogs = async (params?: Record<string, any>) => {
    try {
      setLoading(true)
      const res: any = await getLogs(params || { limit: 20, page: 1 })
      setLogs(res.logs || [])
    } catch (e) {
      console.error('加载日志失败', e)
    } finally {
      setLoading(false)
    }
  }

  const loadBackends = async () => {
    try {
      const res: any = await getTracingBackends()
      setBackends(res.available_backends || res.backends || [])
    } catch (e) {
      console.error('加载后端列表失败', e)
    }
  }

  const loadLangfuse = async (days = lfDays) => {
    try {
      setLfLoading(true)
      const res = await getLangfuseSummary(days)
      setLfSummary(res)
    } catch (e) {
      console.error('加载 Langfuse 用量失败', e)
      setLfSummary(null)
    } finally {
      setLfLoading(false)
    }
  }

  const handleTrajectory = async () => {
    if (!workflowId.trim()) return
    try {
      setLoadingTrajectory(true)
      const res = await getTrajectory(workflowId)
      setTrajectoryData(res)
    } catch (e) {
      // 没有轨迹就显示空状态
      setTrajectoryData(null)
    } finally {
      setLoadingTrajectory(false)
    }
  }

  useEffect(() => {
    if (activeTab === 'traces' && traces.length === 0) {
      loadTraces()
    }
    if (activeTab === 'logs' && logs.length === 0) {
      loadLogs()
    }
    if (activeTab === 'tokens' && !lfSummary) {
      loadLangfuse(lfDays)
    }
  }, [activeTab])

  // 图表数据
  const latencyChart = metrics
    ? {
        tooltip: { trigger: 'axis' },
        xAxis: {
          type: 'category',
          data: latencyBuckets.length ? latencyBuckets.map((b) => b.hour) : Array.from({ length: 24 }, (_, i) => `${i}:00`),
        },
        yAxis: { type: 'value', name: 'ms' },
        series: [
          {
            name: '平均延迟',
            data: latencyBuckets.length
              ? latencyBuckets.map((b) => b.avg_latency_ms)
              : [Math.round(metrics.avg_latency_ms || 0)],
            type: 'line',
            smooth: true,
            areaStyle: { opacity: 0.2 },
            itemStyle: { color: '#13c2c2' },
          },
        ],
      }
    : {}

  const tokenChart = metrics
    ? {
        tooltip: { trigger: 'axis' },
        legend: { data: ['输入', '输出'] },
        xAxis: {
          type: 'category',
          data: tokenBuckets.length ? tokenBuckets.map((b) => b.day) : ['暂无数据'],
        },
        yAxis: { type: 'value', name: 'Token' },
        series: [
          {
            name: '输入',
            type: 'bar',
            stack: 'total',
            data: tokenBuckets.length ? tokenBuckets.map((b) => b.prompt_tokens) : [0],
            itemStyle: { color: '#13c2c2' },
          },
          {
            name: '输出',
            type: 'bar',
            stack: 'total',
            data: tokenBuckets.length ? tokenBuckets.map((b) => b.completion_tokens) : [0],
            itemStyle: { color: '#722ed1' },
          },
        ],
      }
    : {}

  const traceColumns = [
    {
      title: 'Trace ID',
      dataIndex: 'trace_id',
      key: 'trace_id',
      width: 180,
      render: (t: string) => <code style={{ fontSize: 12 }}>{t}</code>,
    },
    {
      title: '类型',
      dataIndex: 'type',
      key: 'type',
      width: 120,
      render: (t: string) => <Tag>{t}</Tag>,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => (
        <Tag color={s === 'success' ? 'green' : 'red'}>{s}</Tag>
      ),
    },
    {
      title: '耗时',
      dataIndex: 'duration_ms',
      key: 'duration',
      width: 100,
      render: (d: number) => `${d}ms`,
    },
    { title: 'Token', dataIndex: 'tokens', key: 'tokens', width: 100 },
    { title: '时间', dataIndex: 'time', key: 'time' },
  ]

  const logColumns = [
    { title: '时间', dataIndex: 'timestamp', key: 'time', width: 180 },
    {
      title: '级别',
      dataIndex: 'level',
      key: 'level',
      width: 80,
      render: (l: string) => (
        <Tag
          color={l === 'ERROR' ? 'red' : l === 'WARN' ? 'orange' : 'blue'}
          style={{ fontSize: 12 }}
        >
          {l}
        </Tag>
      ),
    },
    { title: 'Logger', dataIndex: 'logger', key: 'logger', width: 200 },
    { title: '消息', dataIndex: 'message', key: 'message' },
  ]

  const tabItems = [
    {
      key: 'metrics',
      label: '指标',
      children: loading ? (
        <div style={{ textAlign: 'center', padding: 60 }}>
          <Spin />
        </div>
      ) : metrics ? (
        <div>
          <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="总请求数"
                  value={metrics.total_requests}
                  prefix={<ApiOutlined />}
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="Token 消耗"
                  value={metrics.total_tokens}
                  prefix={<RobotOutlined />}
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="平均延迟"
                  value={metrics.avg_latency_ms}
                  suffix="ms"
                  prefix={<ClockCircleOutlined />}
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="错误率"
                  value={(metrics.error_rate * 100).toFixed(1)}
                  suffix="%"
                  prefix={<WarningOutlined />}
                  valueStyle={{ color: '#faad14' }}
                />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]}>
            <Col xs={24} lg={12}>
              <Card title="延迟趋势">
                <ReactECharts option={latencyChart} style={{ height: 300 }} />
              </Card>
            </Col>
            <Col xs={24} lg={12}>
              <Card title="Token 消耗">
                <ReactECharts option={tokenChart} style={{ height: 300 }} />
              </Card>
            </Col>
          </Row>

          <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="工具执行次数"
                  value={metrics.tool_execution_count}
                  prefix={<ThunderboltOutlined />}
                />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card>
                <Statistic
                  title="工作流成功率"
                  value={(metrics.workflow_success_rate * 100).toFixed(1)}
                  suffix="%"
                  prefix={<LineChartOutlined />}
                  valueStyle={{ color: '#52c41a' }}
                />
              </Card>
            </Col>
          </Row>
        </div>
      ) : (
        <Empty description="暂无指标数据" />
      ),
    },
    {
      key: 'tokens',
      label: 'Token 监控',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }} wrap>
            <Select
              value={lfDays}
              style={{ width: 130 }}
              onChange={(v) => {
                setLfDays(v)
                loadLangfuse(v)
              }}
            >
              <Select.Option value={7}>近 7 天</Select.Option>
              <Select.Option value={30}>近 30 天</Select.Option>
              <Select.Option value={90}>近 90 天</Select.Option>
            </Select>
            <Button icon={<ReloadOutlined />} onClick={() => loadLangfuse(lfDays)}>
              刷新
            </Button>
            {lfSummary?.dashboard_url && (
              <Button
                type="primary"
                ghost
                href={lfSummary.dashboard_url}
                target="_blank"
                icon={<LinkOutlined />}
              >
                打开 Langfuse 控制台
              </Button>
            )}
          </Space>

          {lfLoading ? (
            <div style={{ textAlign: 'center', padding: 60 }}>
              <Spin />
            </div>
          ) : !lfSummary ? (
            <Empty description="暂无 Token 用量数据" />
          ) : !lfSummary.configured ? (
            <Alert
              type="warning"
              showIcon
              message="Langfuse 未配置"
              description="请在 config.yaml 的 observability.langfuse 段配置 public_key / secret_key / host。"
            />
          ) : !lfSummary.reachable ? (
            <Alert
              type="error"
              showIcon
              message="无法连接 Langfuse"
              description={lfSummary.detail || '请检查网络或凭证是否正确。'}
            />
          ) : lfSummary.total_tokens === 0 ? (
            <Empty description="暂无 Token 用量数据 —— 运行一次 LLM 调用后，用量将出现在 Langfuse 并汇总到这里" />
          ) : (
            <div>
              <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
                <Col xs={12} md={6}>
                  <Card>
                    <Statistic
                      title="总 Token"
                      value={lfSummary.total_tokens}
                      prefix={<RobotOutlined />}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card>
                    <Statistic title="输入 Token" value={lfSummary.total_prompt_tokens} />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card>
                    <Statistic title="输出 Token" value={lfSummary.total_completion_tokens} />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card>
                    <Statistic
                      title="总成本 (USD)"
                      value={lfSummary.total_cost}
                      precision={6}
                      prefix={<WarningOutlined />}
                    />
                  </Card>
                </Col>
              </Row>

              <Row gutter={[16, 16]}>
                <Col xs={24} lg={12}>
                  <Card title="各模型 Token 消耗">
                    <ReactECharts
                      option={{
                        tooltip: { trigger: 'axis' },
                        xAxis: {
                          type: 'category',
                          data: lfSummary.models.map((m) => m.model),
                          axisLabel: { rotate: 30 },
                        },
                        yAxis: { type: 'value' },
                        series: [
                          { name: '输入', type: 'bar', stack: 'total', data: lfSummary.models.map((m) => m.prompt_tokens), itemStyle: { color: '#13c2c2' } },
                          { name: '输出', type: 'bar', stack: 'total', data: lfSummary.models.map((m) => m.completion_tokens), itemStyle: { color: '#722ed1' } },
                        ],
                      }}
                      style={{ height: 300 }}
                    />
                  </Card>
                </Col>
                <Col xs={24} lg={12}>
                  <Card title="模型用量明细">
                    <Table
                      dataSource={lfSummary.models}
                      rowKey="model"
                      size="small"
                      pagination={false}
                      columns={[
                        { title: '模型', dataIndex: 'model', key: 'model' },
                        { title: '输入', dataIndex: 'prompt_tokens', key: 'in' },
                        { title: '输出', dataIndex: 'completion_tokens', key: 'out' },
                        { title: '合计', dataIndex: 'total_tokens', key: 'total' },
                        {
                          title: '成本(USD)',
                          dataIndex: 'cost',
                          key: 'cost',
                          render: (c: number) => c.toFixed(6),
                        },
                      ]}
                    />
                  </Card>
                </Col>
              </Row>
            </div>
          )}
        </div>
      ),
    },
    {
      key: 'traces',
      label: '链路追踪',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }} wrap>
            <Input
              prefix={<SearchOutlined />}
              placeholder="Trace ID"
              style={{ width: 240 }}
              allowClear
            />
            <Select placeholder="类型" allowClear style={{ width: 150 }}>
              <Select.Option value="llm_call">LLM 调用</Select.Option>
              <Select.Option value="tool_call">工具调用</Select.Option>
              <Select.Option value="agent_step">Agent 步骤</Select.Option>
            </Select>
            <Select placeholder="状态" allowClear style={{ width: 120 }}>
              <Select.Option value="success">成功</Select.Option>
              <Select.Option value="failed">失败</Select.Option>
            </Select>
            <Button type="primary" icon={<SearchOutlined />} onClick={() => loadTraces()}>
              查询
            </Button>
            <Button icon={<ReloadOutlined />} onClick={loadMetrics}>
              刷新指标
            </Button>
          </Space>
          <Table
            loading={loading}
            dataSource={traces}
            columns={traceColumns}
            rowKey="trace_id"
            pagination={{ pageSize: 10, total: tracesTotal }}
            size="small"
          />
        </div>
      ),
    },
    {
      key: 'logs',
      label: '日志',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }} wrap>
            <Select defaultValue="INFO" style={{ width: 120 }}>
              <Select.Option value="DEBUG">DEBUG</Select.Option>
              <Select.Option value="INFO">INFO</Select.Option>
              <Select.Option value="WARNING">WARNING</Select.Option>
              <Select.Option value="ERROR">ERROR</Select.Option>
            </Select>
            <Input placeholder="关键词搜索" style={{ width: 240 }} />
            <Input placeholder="Trace ID" style={{ width: 200 }} />
            <Button type="primary" icon={<SearchOutlined />} onClick={() => loadLogs()}>
              查询
            </Button>
          </Space>
          {logs.length > 0 ? (
            <div
              style={{
                background: '#1e1e1e',
                borderRadius: 8,
                padding: 16,
                maxHeight: 500,
                overflow: 'auto',
              }}
            >
              <Table
                dataSource={logs}
                columns={logColumns}
                pagination={false}
                size="small"
                style={{ color: '#d4d4d4' }}
              />
            </div>
          ) : (
            <Empty description="暂无日志数据" style={{ padding: '40px 0' }} />
          )}
        </div>
      ),
    },
    {
      key: 'trajectory',
      label: 'Agent 轨迹',
      children: (
        <Card>
          <Space style={{ marginBottom: 16 }}>
            <Input
              placeholder="输入 Workflow ID 查看轨迹"
              value={workflowId}
              onChange={(e) => setWorkflowId(e.target.value)}
              style={{ width: 320 }}
            />
            <Button
              type="primary"
              onClick={handleTrajectory}
              loading={loadingTrajectory}
            >
              查看轨迹
            </Button>
          </Space>
          {trajectoryData ? (
            <div
              style={{
                background: '#fafafa',
                padding: 20,
                borderRadius: 8,
                fontFamily: 'monospace',
                fontSize: 12,
              }}
            >
              <pre style={{ margin: 0, whiteSpace: 'pre-wrap' }}>
                {typeof trajectoryData === 'string'
                  ? trajectoryData
                  : JSON.stringify(trajectoryData, null, 2)}
              </pre>
            </div>
          ) : (
            <Empty
              description={workflowId ? '暂无轨迹数据' : '输入 Workflow ID 查看 Agent 交互轨迹'}
              style={{ padding: '40px 0' }}
            />
          )}
        </Card>
      ),
    },
    {
      key: 'backends',
      label: '追踪后端',
      children: (
        <Card title="可用追踪后端">
          {backends.length > 0 ? (
            <Row gutter={[16, 16]}>
              {backends.map((b: any) => (
                <Col xs={24} md={12} lg={8} key={b.name || b}>
                  <Card
                    size="small"
                    extra={
                      <Tag color={b.enabled ? 'green' : 'default'}>
                        {b.enabled ? '已启用' : '未启用'}
                      </Tag>
                    }
                    title={b.name || b}
                  >
                    <p style={{ color: '#888', fontSize: 12, margin: 0 }}>
                      {b.description || `追踪后端: ${b.name || b}`}
                    </p>
                  </Card>
                </Col>
              ))}
            </Row>
          ) : (
            <Empty description="暂无追踪后端配置" />
          )}
        </Card>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">可观测性中心</div>
          <div className="page-desc">Trace + Metrics + Logging 三位一体，4 ID 关联追踪</div>
        </div>
        <Button icon={<ReloadOutlined />} onClick={loadMetrics}>
          刷新
        </Button>
      </div>

      <Card>
        <Tabs items={tabItems} activeKey={activeTab} onChange={setActiveTab} />
      </Card>
    </div>
  )
}
