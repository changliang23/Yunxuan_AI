import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Row, Col, Card, Table, Tag, Progress, Typography, Spin, Empty } from 'antd'
import {
  RocketOutlined,
  RobotOutlined,
  ToolOutlined,
  SafetyOutlined,
  ThunderboltOutlined,
  ClockCircleOutlined,
  ArrowUpOutlined,
  ArrowDownOutlined,
} from '@ant-design/icons'
import ReactECharts from 'echarts-for-react'
import { getMetrics as getObservabilityMetrics } from '@/api/observability'
import { listWorkflows } from '@/api/workflow'
import { listAgents } from '@/api/agents'
import { listTools } from '@/api/tools'
import { getSecurityEventSummary } from '@/api/security'
import { getContextStats } from '@/api/context'

const { Title } = Typography

export default function Dashboard() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(true)
  const [metrics, setMetrics] = useState<any>({})
  const [workflows, setWorkflows] = useState<any[]>([])
  const [workflowTotal, setWorkflowTotal] = useState(0)
  const [agentCount, setAgentCount] = useState(0)
  const [toolCount, setToolCount] = useState(0)
  const [securitySummary, setSecuritySummary] = useState<any>({})
  const [contextStats, setContextStats] = useState<any>({})

  useEffect(() => {
    loadData()
  }, [])

  const loadData = async () => {
    try {
      setLoading(true)
      const [m, wf, ag, tl, sec, ctx]: any[] = await Promise.allSettled([
        getObservabilityMetrics(),
        listWorkflows(1, 5),
        listAgents(),
        listTools(),
        getSecurityEventSummary(),
        getContextStats(),
      ]).then((results) =>
        results.map((r) => (r.status === 'fulfilled' ? r.value : {}))
      )
      setMetrics(m)
      setWorkflows(wf.workflows || [])
      setWorkflowTotal(wf.total || 0)
      setAgentCount(ag.total || ag.agents?.length || 7)
      setToolCount(tl.total || tl.tools?.length || 0)
      setSecuritySummary(sec)
      setContextStats(ctx)
    } catch (e) {
      console.error('加载 Dashboard 数据失败', e)
    } finally {
      setLoading(false)
    }
  }

  const statCards = [
    {
      title: '工作流总数',
      value: workflowTotal || 0,
      icon: <RocketOutlined style={{ fontSize: 28, color: '#13c2c2' }} />,
      color: '#13c2c2',
    },
    {
      title: 'Agent 调用次数',
      value: metrics.total_requests?.toLocaleString() || '-',
      icon: <RobotOutlined style={{ fontSize: 28, color: '#722ed1' }} />,
      color: '#722ed1',
    },
    {
      title: '工具数量',
      value: toolCount || 0,
      icon: <ToolOutlined style={{ fontSize: 28, color: '#fa8c16' }} />,
      color: '#fa8c16',
    },
    {
      title: '安全事件',
      value: securitySummary.total_events || 0,
      icon: <SafetyOutlined style={{ fontSize: 28, color: '#52c41a' }} />,
      color: '#52c41a',
    },
  ]

  const miniStats = [
    {
      title: '平均延迟',
      value: metrics.avg_latency_ms ? `${metrics.avg_latency_ms}ms` : '-',
      icon: <ClockCircleOutlined style={{ color: '#1890ff' }} />,
    },
    {
      title: 'Token 消耗',
      value: metrics.total_tokens?.toLocaleString() || '-',
      icon: <ThunderboltOutlined style={{ color: '#faad14' }} />,
    },
    {
      title: '工具执行',
      value: metrics.tool_execution_count?.toLocaleString() || '-',
      icon: <ToolOutlined style={{ color: '#13c2c2' }} />,
    },
    {
      title: '知识库文档',
      value: contextStats.total_documents || 0,
      icon: <SafetyOutlined style={{ color: '#722ed1' }} />,
    },
  ]

  const workflowChartOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['工作流数', '成功率'] },
    xAxis: {
      type: 'category',
      data: ['周一', '周二', '周三', '周四', '周五', '周六', '周日'],
    },
    yAxis: [
      { type: 'value', name: '数量' },
      { type: 'value', name: '成功率 %', min: 0, max: 100 },
    ],
    series: [
      {
        name: '工作流数',
        type: 'bar',
        data: [12, 18, 15, 22, 19, 8, 6],
        itemStyle: { color: '#13c2c2' },
      },
      {
        name: '成功率',
        type: 'line',
        yAxisIndex: 1,
        data: [92, 95, 88, 94, 96, 90, 85],
        itemStyle: { color: '#52c41a' },
        smooth: true,
      },
    ],
  }

  const agentChartOption = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0, type: 'scroll' },
    series: [
      {
        type: 'pie',
        radius: ['40%', '70%'],
        avoidLabelOverlap: false,
        label: { show: false },
        data: [
          { value: 320, name: 'Supervisor' },
          { value: 280, name: '需求分析师' },
          { value: 180, name: '架构设计师' },
          { value: 220, name: '测试工程师' },
          { value: 150, name: '质量评估师' },
          { value: 100, name: '安全审查官' },
        ],
      },
    ],
  }

  const columns = [
    { title: '任务 ID', dataIndex: 'task_id', key: 'task_id', width: 200 },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => {
        const colorMap: Record<string, string> = {
          completed: 'green',
          running: 'blue',
          pending: 'gold',
          failed: 'red',
          cancelled: 'default',
        }
        const labelMap: Record<string, string> = {
          completed: '已完成',
          running: '运行中',
          pending: '等待中',
          failed: '失败',
          cancelled: '已取消',
        }
        return <Tag color={colorMap[s] || 'default'}>{labelMap[s] || s}</Tag>
      },
    },
    {
      title: '当前阶段',
      dataIndex: 'current_stage',
      key: 'current_stage',
      width: 120,
      render: (s: string) => s || '-',
    },
    {
      title: '进度',
      key: 'progress',
      render: (_: any, record: any) => {
        const stages = record.stages_completed?.length || 0
        const total = 6
        const percent = Math.round((stages / total) * 100)
        return <Progress percent={percent} size="small" />
      },
    },
    {
      title: '总耗时',
      dataIndex: 'total_time_ms',
      key: 'time',
      width: 100,
      render: (t: number) => (t ? `${(t / 1000).toFixed(1)}s` : '-'),
    },
  ]

  if (loading) {
    return (
      <div style={{ textAlign: 'center', padding: '100px 0' }}>
        <Spin size="large" tip="加载中..." />
      </div>
    )
  }

  return (
    <div>
      <div className="page-header">
        <div className="page-title">总览 Dashboard</div>
        <div className="page-desc">云萱 AI 原生工程平台运行概览</div>
      </div>

      {/* 核心指标卡片 */}
      <Row gutter={[16, 16]}>
        {statCards.map((card) => (
          <Col xs={12} md={6} key={card.title}>
            <Card className="stat-card">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                <div style={{ textAlign: 'left' }}>
                  <div style={{ color: '#888', fontSize: 14, marginBottom: 8 }}>{card.title}</div>
                  <div style={{ fontSize: 28, fontWeight: 700 }}>{card.value}</div>
                </div>
                {card.icon}
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      {/* 次级指标 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        {miniStats.map((item) => (
          <Col xs={12} md={6} key={item.title}>
            <Card size="small">
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                {item.icon}
                <div>
                  <div style={{ fontSize: 12, color: '#888' }}>{item.title}</div>
                  <div style={{ fontSize: 18, fontWeight: 600 }}>{item.value}</div>
                </div>
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      {/* 图表区 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} lg={16}>
          <Card title="工作流趋势 (近 7 天)">
            <ReactECharts option={workflowChartOption} style={{ height: 300 }} />
          </Card>
        </Col>
        <Col xs={24} lg={8}>
          <Card title="Agent 调用分布">
            <ReactECharts option={agentChartOption} style={{ height: 300 }} />
          </Card>
        </Col>
      </Row>

      {/* 最近工作流 */}
      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col span={24}>
          <Card
            title="最近工作流"
            extra={<a onClick={() => navigate('/workflow')}>查看全部</a>}
          >
            {workflows.length === 0 ? (
              <Empty description="暂无工作流，去启动一个吧" />
            ) : (
              <Table
                dataSource={workflows}
                columns={columns}
                rowKey="task_id"
                pagination={false}
                size="small"
              />
            )}
          </Card>
        </Col>
      </Row>
    </div>
  )
}
