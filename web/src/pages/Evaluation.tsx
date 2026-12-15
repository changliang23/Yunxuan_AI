import { useEffect, useState } from 'react'
import {
  Row, Col, Card, Table, Tag, Tabs, Progress, Button, Space,
  Typography, Statistic, Spin, Empty, Modal, message, Radio, Popconfirm, Select,
} from 'antd'
import {
  BarChartOutlined,
  BookOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  PlusOutlined,
  TrophyOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
  UploadOutlined,
} from '@ant-design/icons'
import ReactECharts from 'echarts-for-react'
import {
  getHierarchicalEvaluation,
  listMetrics,
  getEvaluationHistory,
  getGoldenDataset,
  getLLMJudgeConfig,
  runEvaluation,
  runLLMJudge,
  getLLMJudgeHistory,
  addGoldenCase,
  deleteGoldenCase,
  importGoldenFromFile,
  importGoldenFromContext,
  importGoldenBatch,
  listEvaluationWorkflows,
  type GoldenCase,
  type LLMJudgeRecord,
  type EvaluationWorkflow,
} from '@/api/evaluation'

const { Title, Text } = Typography

export default function EvaluationPage() {
  const [loading, setLoading] = useState(false)
  const [hierarchical, setHierarchical] = useState<any>({})
  const [metrics, setMetrics] = useState<any>({})
  const [history, setHistory] = useState<any[]>([])
  const [historyTotal, setHistoryTotal] = useState(0)
  const [goldenDataset, setGoldenDataset] = useState<any[]>([])
  const [llmJudge, setLlmJudge] = useState<any>(null)
  const [activeTab, setActiveTab] = useState('overview')
  const [evalModalOpen, setEvalModalOpen] = useState(false)
  const [selectedLevel, setSelectedLevel] = useState('L2')
  const [running, setRunning] = useState(false)
  // 按工作流评估
  const [workflowId, setWorkflowId] = useState('')
  const [workflows, setWorkflows] = useState<EvaluationWorkflow[]>([])
  // LLM 裁判
  const [llmJudgeModalOpen, setLlmJudgeModalOpen] = useState(false)
  const [llmJudgeTarget, setLlmJudgeTarget] = useState('')
  const [llmJudgeCriterion, setLlmJudgeCriterion] = useState('')
  const [llmJudgeRunning, setLlmJudgeRunning] = useState(false)
  const [llmJudgeResult, setLlmJudgeResult] = useState<LLMJudgeRecord | null>(null)
  const [llmJudgeHistory, setLlmJudgeHistory] = useState<LLMJudgeRecord[]>([])
  // 黄金数据集
  const [goldenTotal, setGoldenTotal] = useState(0)
  const [goldenCategories, setGoldenCategories] = useState<Record<string, number>>({})
  const [goldenAddModalOpen, setGoldenAddModalOpen] = useState(false)
  const [goldenAddForm, setGoldenAddForm] = useState({ input: '', expected_output: '', category: 'RAG' })
  const [goldenAddLoading, setGoldenAddLoading] = useState(false)
  const [goldenPage, setGoldenPage] = useState(1)
  const [importMenuOpen, setImportMenuOpen] = useState(false)

  useEffect(() => {
    loadAllData()
  }, [])

  const handleRunEvaluation = async () => {
    try {
      setRunning(true)
      const result = await runEvaluation({ level: selectedLevel, target: 'platform', workflow_id: workflowId })
      message.success(`评估完成: ${result.overall_score.toFixed?.(3) ?? result.overall_score} 分`)
      setEvalModalOpen(false)
      loadAllData()
    } catch (e: any) {
      message.error(`评估失败: ${e?.message || '未知错误'}`)
    } finally {
      setRunning(false)
    }
  }

  const loadAllData = async (wfId = workflowId) => {
    try {
      setLoading(true)
      const [h, m, his, gd, lj, ljh, wfs] = await Promise.allSettled([
        getHierarchicalEvaluation('default', wfId),
        listMetrics(),
        getEvaluationHistory(1, 10),
        getGoldenDataset(),
        getLLMJudgeConfig(),
        getLLMJudgeHistory(1, 10),
        listEvaluationWorkflows(),
      ]).then((results) => results.map((r) => (r.status === 'fulfilled' ? r.value : null)))

      if (h) setHierarchical(h)
      if (m) setMetrics(m)
      if (his) {
        setHistory((his as any).evaluations || [])
        setHistoryTotal((his as any).total || 0)
      }
      if (gd) {
        const gdData = gd as any
        const items = Array.isArray(gdData) ? gdData : (gdData.items || [])
        setGoldenDataset(items)
        setGoldenTotal(gdData.total || items.length)
        setGoldenCategories(gdData.categories || {})
      }
      if (lj) setLlmJudge(lj)
      if (ljh) setLlmJudgeHistory((ljh as any).records || [])
      if (wfs) setWorkflows((wfs as any).workflows || [])
    } catch (e) {
      console.error('加载评估数据失败', e)
    } finally {
      setLoading(false)
    }
  }

  const loadGoldenData = async () => {
    try {
      const gd = await getGoldenDataset(goldenPage, 10)
      setGoldenDataset(gd.items)
      setGoldenTotal(gd.total)
      setGoldenCategories(gd.categories)
    } catch (e) {
      console.error('加载黄金数据集失败', e)
    }
  }

  const handleAddGolden = async () => {
    if (!goldenAddForm.input.trim() || !goldenAddForm.expected_output.trim()) {
      message.warning('请输入问题和期望答案')
      return
    }
    try {
      setGoldenAddLoading(true)
      await addGoldenCase(goldenAddForm)
      message.success('添加成功')
      setGoldenAddModalOpen(false)
      setGoldenAddForm({ input: '', expected_output: '', category: 'RAG' })
      loadGoldenData()
    } catch (e: any) {
      message.error(`添加失败: ${e?.message || '未知错误'}`)
    } finally {
      setGoldenAddLoading(false)
    }
  }

  const handleDeleteGolden = async (id: string) => {
    try {
      await deleteGoldenCase(id)
      message.success('已删除')
      loadGoldenData()
    } catch (e: any) {
      message.error(`删除失败: ${e?.message || '未知错误'}`)
    }
  }

  const handleImportFile = async (file: File) => {
    try {
      const result = await importGoldenFromFile(file)
      message.success(`文件导入成功，新增 ${result.added} 条`)
      loadGoldenData()
    } catch (e: any) {
      message.error(`文件导入失败: ${e?.message || '未知错误'}`)
    }
  }

  const handleImportFromContext = async () => {
    try {
      const result = await importGoldenFromContext(20)
      message.success(`从知识库导入 ${result.added} 条`)
      loadGoldenData()
    } catch (e: any) {
      message.error(`导入失败: ${e?.message || '未知错误'}`)
    }
  }

  const handleImportSample = async () => {
    const samples = [
      { input: '什么是 RAG？', expected_output: 'RAG (Retrieval-Augmented Generation) 是检索增强生成，通过检索外部知识库来增强大模型的回答质量。', category: '概念' },
      { input: '如何评估 LLM 输出质量？', expected_output: '可以从准确性、忠实度、相关性、完整性等维度，结合确定性测试和 LLM-as-a-Judge 进行评估。', category: '评估' },
      { input: 'Qdrant 是什么？', expected_output: 'Qdrant 是一个开源的向量数据库，用于存储和检索高维向量，支持相似度搜索。', category: '工具' },
    ]
    try {
      const result = await importGoldenBatch(samples, 'sample')
      message.success(`示例数据导入成功，新增 ${result.added} 条`)
      loadGoldenData()
    } catch (e: any) {
      message.error(`导入失败: ${e?.message || '未知错误'}`)
    }
  }

  const handleRunLLMJudge = async () => {
    if (!llmJudgeTarget.trim()) {
      message.warning('请输入被评估对象描述')
      return
    }
    try {
      setLlmJudgeRunning(true)
      const result = await runLLMJudge({
        target_description: llmJudgeTarget,
        criterion: llmJudgeCriterion.trim() || undefined,
      })
      setLlmJudgeResult(result)
      message.success(`LLM 裁判完成: ${(result.avg_score * 100).toFixed(1)} 分`)
      loadAllData()
    } catch (e: any) {
      message.error(`LLM 裁判失败: ${e?.message || '未知错误'}`)
    } finally {
      setLlmJudgeRunning(false)
    }
  }

  const levels = ['L1', 'L2', 'L3']
  const levelNames: Record<string, string> = {
    L1: '冒烟测试',
    L2: '质量评测',
    L3: '深度评估',
  }
  const levelColors: Record<string, string> = {
    L1: '#13c2c2',
    L2: '#1890ff',
    L3: '#722ed1',
  }

  // 雷达图数据
  const getRadarOption = () => {
    const l2Metrics = hierarchical?.L2?.metrics || {}
    const indicator = Object.keys(l2Metrics).map((key) => ({
      name: key,
      max: 100,
    }))
    const values = Object.values(l2Metrics).map((v: any) => Math.round(Number(v) * 100))

    return {
      tooltip: {},
      radar: { indicator },
      series: [
        {
          type: 'radar',
          data: [
            {
              value: values,
              name: 'L2 质量评测',
              areaStyle: { opacity: 0.2 },
              itemStyle: { color: '#13c2c2' },
            },
          ],
        },
      ],
    }
  }

  const overviewTab = (
    <div>
      {/* 分级指标卡片 */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        {levels.map((level) => {
          const data = hierarchical?.[level]
          const score = data?.overall_score ?? data?.metrics ? Object.values(data.metrics).reduce((a: number, b: any) => a + Number(b), 0) / Object.keys(data.metrics).length : 0
          return (
            <Col xs={24} md={8} key={level}>
              <Card>
                <div style={{ textAlign: 'center' }}>
                  <div style={{ fontSize: 16, fontWeight: 600, color: levelColors[level], marginBottom: 12 }}>
                    {level} - {levelNames[level]}
                  </div>
                  <Progress
                    type="dashboard"
                    percent={Math.round(Number(score) * 100)}
                    strokeColor={levelColors[level]}
                    size={120}
                  />
                  <div style={{ marginTop: 8, color: '#888', fontSize: 12 }}>
                    {data?.description || '-'}
                  </div>
                  {data?.duration_sec && (
                    <div style={{ marginTop: 4, color: '#666', fontSize: 12 }}>
                      <ClockCircleOutlined /> 耗时 {data.duration_sec}s
                    </div>
                  )}
                </div>
              </Card>
            </Col>
          )
        })}
      </Row>

      {/* 按工作流筛选 */}
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space>
          <Text strong>评估范围：</Text>
          <Select
            style={{ width: 360 }}
            placeholder="全平台（默认）"
            value={workflowId || undefined}
            allowClear
            onChange={(v) => {
              const id = v || ''
              setWorkflowId(id)
              loadAllData(id)
            }}
            options={[
              { label: '全平台聚合', value: '' },
              ...workflows.map((w) => ({
                label: `${w.title} (${w.workflow_id})`,
                value: w.workflow_id,
              })),
            ]}
          />
          {workflowId && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              仅评估该工作流的产出
            </Text>
          )}
        </Space>
      </Card>

      {/* 雷达图 + 指标网格 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={12}>
          <Card title="L2 质量评测雷达图">
            {hierarchical?.L2?.metrics ? (
              <ReactECharts option={getRadarOption()} style={{ height: 320 }} />
            ) : (
              <Empty description="暂无数据" style={{ padding: '60px 0' }} />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title="核心指标（L2）">
            {hierarchical?.L2?.metrics && Object.keys(hierarchical.L2.metrics).length > 0 ? (
              <Row gutter={[8, 8]}>
                {Object.entries(hierarchical.L2.metrics).slice(0, 8).map(([name, val]: [string, any]) => {
                  const numVal = typeof val === 'number' ? val : Number(val) || 0
                  return (
                    <Col xs={12} key={name}>
                      <Card size="small" style={{ background: '#fafafa' }}>
                        <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>
                          {name}
                        </div>
                        <div style={{ fontSize: 20, fontWeight: 700, color: numVal >= 0.7 ? '#52c41a' : numVal >= 0.4 ? '#faad14' : '#ff4d4f' }}>
                          {(numVal * 100).toFixed(1)}%
                        </div>
                      </Card>
                    </Col>
                  )
                })}
              </Row>
            ) : (
              <Empty description="暂无数据" image={null} />
            )}
          </Card>
        </Col>
      </Row>

      {/* L3 综合评估指标（安全 + 黄金用例） */}
      {hierarchical?.L3?.metrics && Object.keys(hierarchical.L3.metrics).length > 0 && (
        <Card title="L3 综合深度评估（安全 + 黄金用例）" style={{ marginTop: 16 }}>
          <Row gutter={[8, 8]}>
            {Object.entries(hierarchical.L3.metrics).map(([name, val]: [string, any]) => {
              const numVal = typeof val === 'number' ? val : Number(val) || 0
              const isL2Only = name.startsWith('functional.') || name.startsWith('quality.')
              return (
                <Col xs={12} md={8} lg={6} key={name}>
                  <Card size="small" style={{ background: isL2Only ? '#fafafa' : '#fff7e6' }}>
                    <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>
                      {name}
                    </div>
                    <div style={{ fontSize: 18, fontWeight: 700, color: numVal >= 0.7 ? '#52c41a' : numVal >= 0.4 ? '#faad14' : '#ff4d4f' }}>
                      {(numVal * 100).toFixed(1)}%
                    </div>
                  </Card>
                </Col>
              )
            })}
          </Row>
        </Card>
      )}
    </div>
  )

  const historyColumns = [
    { title: '评估 ID', dataIndex: 'eval_id', key: 'eval_id', width: 180 },
    {
      title: '级别',
      dataIndex: 'level',
      key: 'level',
      width: 80,
      render: (l: string) => (
        <Tag color={levelColors[l]}>
          {l}
        </Tag>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => (
        <Tag color={s === 'completed' ? 'green' : s === 'running' ? 'blue' : 'red'}>
          {s}
        </Tag>
      ),
    },
    {
      title: '总分',
      dataIndex: 'overall_score',
      key: 'score',
      width: 100,
      render: (s: number) => (s ? `${(s * 100).toFixed(1)}%` : '-'),
    },
    { title: '目标', dataIndex: 'target', key: 'target' },
    { title: '创建时间', dataIndex: 'created_at', key: 'time', width: 160 },
  ]

  const tabItems = [
    {
      key: 'overview',
      label: '分级总览',
      children: overviewTab,
    },
    {
      key: 'history',
      label: '历史记录',
      children: (
        <Table
          loading={loading}
          dataSource={history}
          columns={historyColumns}
          rowKey="eval_id"
          pagination={{ pageSize: 10, total: historyTotal }}
          size="small"
        />
      ),
    },
    {
      key: 'golden',
      label: '黄金数据集',
      children: (
        <div>
          {/* 统计 + 操作栏 */}
          <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="用例总数" value={goldenTotal} suffix="条" />
              </Card>
            </Col>
            <Col xs={12} md={6}>
              <Card size="small">
                <Statistic title="分类数" value={Object.keys(goldenCategories).length} suffix="个" />
              </Card>
            </Col>
            <Col xs={24} md={12} style={{ display: 'flex', alignItems: 'center', justifyContent: 'flex-end', gap: 8 }}>
              <Button icon={<PlusOutlined />} type="primary" onClick={() => setGoldenAddModalOpen(true)}>
                添加用例
              </Button>
              <input
                type="file"
                accept=".json,.csv"
                style={{ display: 'none' }}
                id="golden-file-input"
                onChange={(e) => {
                  const f = e.target.files?.[0]
                  if (f) handleImportFile(f)
                  e.target.value = ''
                }}
              />
              <Button icon={<UploadOutlined />} onClick={() => document.getElementById('golden-file-input')?.click()}>
                文件导入
              </Button>
              <Button icon={<BookOutlined />} onClick={handleImportFromContext}>
                从知识库导入
              </Button>
              <Button icon={<ThunderboltOutlined />} onClick={handleImportSample}>
                示例数据
              </Button>
            </Col>
          </Row>

          {/* 分类标签 */}
          {Object.keys(goldenCategories).length > 0 && (
            <Card size="small" style={{ marginBottom: 16 }}>
              <Text strong style={{ marginRight: 8 }}>分类：</Text>
              {Object.entries(goldenCategories).map(([cat, count]) => (
                <Tag key={cat} color="blue" style={{ cursor: 'pointer' }}>
                  {cat} ({count})
                </Tag>
              ))}
            </Card>
          )}

          {/* 数据表格 */}
          <Table
            dataSource={goldenDataset}
            columns={[
              { title: 'ID', dataIndex: 'id', key: 'id', width: 120 },
              { title: '输入', dataIndex: 'input', key: 'input', ellipsis: true },
              { title: '期望输出', dataIndex: 'expected_output', key: 'expected', ellipsis: true },
              {
                title: '分类',
                dataIndex: 'category',
                key: 'category',
                width: 100,
                render: (c: string) => <Tag>{c}</Tag>,
              },
              {
                title: '来源',
                dataIndex: 'source',
                key: 'source',
                width: 100,
                render: (s: string) => s || '-',
              },
              {
                title: '操作',
                key: 'action',
                width: 80,
                render: (_: any, record: GoldenCase) => (
                  <Popconfirm
                    title="确认删除该黄金用例？"
                    onConfirm={() => handleDeleteGolden(record.id)}
                    okText="确认删除"
                    okButtonProps={{ danger: true }}
                  >
                    <Button type="link" danger size="small">删除</Button>
                  </Popconfirm>
                ),
              },
            ]}
            rowKey="id"
            pagination={{
              pageSize: 10,
              total: goldenTotal,
              current: goldenPage,
              onChange: (p) => {
                setGoldenPage(p)
                loadGoldenData()
              },
            }}
            size="small"
            locale={{ emptyText: <Empty description="暂无黄金用例" image={null} /> }}
          />
        </div>
      ),
    },
    {
      key: 'llm-judge',
      label: 'LLM 裁判',
      children: llmJudge ? (
        <div>
          <Card style={{ marginBottom: 16 }}>
            <Row gutter={[16, 16]}>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="启用状态" value={llmJudge.enabled ? '已启用' : '未启用'} />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="评判模型" value={llmJudge.judge_model || llmJudge.model || '-'} />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="评判维度" value={llmJudge.dimensions?.length || 0} suffix="个" />
                </Card>
              </Col>
              <Col xs={12} md={6}>
                <Card size="small">
                  <Statistic title="已评判" value={llmJudge.total_judged || 0} suffix="次" />
                </Card>
              </Col>
            </Row>
            <div style={{ marginTop: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <div>
                <Text strong>评判维度：</Text>
                <span style={{ marginLeft: 8, display: 'inline-flex', flexWrap: 'wrap', gap: 6 }}>
                  {llmJudge.dimensions?.map((d: string) => (
                    <Tag key={d} color="blue">{d}</Tag>
                  ))}
                </span>
              </div>
              <Button type="primary" icon={<ThunderboltOutlined />} onClick={() => setLlmJudgeModalOpen(true)}>
                手动裁判
              </Button>
            </div>
          </Card>

          {/* 最近一次裁判结果 */}
          {llmJudgeResult && (
            <Card
              title={`裁判结果 - ${llmJudgeResult.judge_id}`}
              style={{ marginBottom: 16 }}
              extra={<Tag color={llmJudgeResult.passed ? 'green' : 'red'}>{llmJudgeResult.passed ? '通过' : '未通过'}</Tag>}
            >
              <div style={{ marginBottom: 12 }}>
                <Text type="secondary">平均分：</Text>
                <Text strong style={{ fontSize: 18, color: llmJudgeResult.passed ? '#52c41a' : '#ff4d4f' }}>
                  {(llmJudgeResult.avg_score * 100).toFixed(1)}%
                </Text>
              </div>
              <Row gutter={[12, 12]}>
                {llmJudgeResult.results.map((r) => (
                  <Col xs={24} md={8} key={r.name}>
                    <Card size="small">
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                        <Text strong>{r.name}</Text>
                        <Tag color={r.passed ? 'green' : 'red'}>{r.passed ? '通过' : '未通过'}</Tag>
                      </div>
                      <Progress percent={Math.round(r.score * 100)} size="small" strokeColor={r.passed ? '#52c41a' : '#ff4d4f'} />
                      <div style={{ marginTop: 8, fontSize: 12, color: '#888', minHeight: 36 }}>
                        {r.reasoning}
                      </div>
                    </Card>
                  </Col>
                ))}
              </Row>
            </Card>
          )}

          {/* 历史记录 */}
          <Card title="裁判历史">
            {llmJudgeHistory.length > 0 ? (
              <Table
                dataSource={llmJudgeHistory}
                rowKey="judge_id"
                size="small"
                pagination={{ pageSize: 10 }}
                columns={[
                  { title: '裁判 ID', dataIndex: 'judge_id', key: 'judge_id', width: 160 },
                  {
                    title: '评估对象',
                    dataIndex: 'target_description',
                    key: 'target',
                    ellipsis: true,
                  },
                  {
                    title: '平均分',
                    dataIndex: 'avg_score',
                    key: 'score',
                    width: 100,
                    render: (s: number) => `${(s * 100).toFixed(1)}%`,
                  },
                  {
                    title: '结果',
                    dataIndex: 'passed',
                    key: 'passed',
                    width: 80,
                    render: (p: boolean) => <Tag color={p ? 'green' : 'red'}>{p ? '通过' : '未通过'}</Tag>,
                  },
                  { title: '时间', dataIndex: 'created_at', key: 'time', width: 180 },
                ]}
              />
            ) : (
              <Empty description="暂无裁判记录" image={null} style={{ padding: '40px 0' }} />
            )}
          </Card>
        </div>
      ) : (
        <Empty description="加载中..." />
      ),
    },
  ]

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">质量评估中心</div>
          <div className="page-desc">L1/L2/L3 三级评测体系，确保 AI 输出质量</div>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => loadAllData()}>
            刷新
          </Button>
          <Button type="primary" icon={<ThunderboltOutlined />} onClick={() => setEvalModalOpen(true)}>
            发起评估
          </Button>
        </Space>
      </div>

      <Card>
        <Tabs items={tabItems} activeKey={activeTab} onChange={setActiveTab} />
      </Card>

      <Modal
        title="发起质量评估"
        open={evalModalOpen}
        onOk={handleRunEvaluation}
        onCancel={() => setEvalModalOpen(false)}
        confirmLoading={running}
        okText="开始评估"
        cancelText="取消"
        width={480}
      >
        <div style={{ marginBottom: 16 }}>
          <Text strong>选择评估级别：</Text>
        </div>
        <Radio.Group
          value={selectedLevel}
          onChange={(e) => setSelectedLevel(e.target.value)}
          style={{ width: '100%' }}
        >
          <Radio value="L1" style={{ display: 'block', marginBottom: 12 }}>
            <div>
              <Text strong>L1 冒烟测试</Text>
              <div style={{ color: '#999', fontSize: 12, marginTop: 2 }}>
                快速功能检查 — 测试通过率、覆盖率，约 5 秒
              </div>
            </div>
          </Radio>
          <Radio value="L2" style={{ display: 'block', marginBottom: 12 }}>
            <div>
              <Text strong>L2 质量评测</Text>
              <div style={{ color: '#999', fontSize: 12, marginTop: 2 }}>
                功能 + 代码质量 — 设计文档、结构完整性，约 15 秒
              </div>
            </div>
          </Radio>
          <Radio value="L3" style={{ display: 'block', marginBottom: 12 }}>
            <div>
              <Text strong>L3 综合深度评估</Text>
              <div style={{ color: '#999', fontSize: 12, marginTop: 2 }}>
                全维度评估 — 功能/质量/安全/黄金用例回归，约 30 秒
              </div>
            </div>
          </Radio>
        </Radio.Group>

        <div style={{ marginTop: 20, marginBottom: 8 }}>
          <Text strong>评估范围：</Text>
        </div>
        <Select
          style={{ width: '100%' }}
          placeholder="全平台聚合"
          value={workflowId || undefined}
          allowClear
          onChange={(v) => setWorkflowId(v || '')}
          options={[
            { label: '全平台聚合', value: '' },
            ...workflows.map((w) => ({
              label: `${w.title} (${w.workflow_id})`,
              value: w.workflow_id,
            })),
          ]}
        />
      </Modal>

      {/* 添加黄金用例弹窗 */}
      <Modal
        title="添加黄金用例"
        open={goldenAddModalOpen}
        onOk={handleAddGolden}
        onCancel={() => setGoldenAddModalOpen(false)}
        confirmLoading={goldenAddLoading}
        okText="添加"
        cancelText="取消"
        width={560}
      >
        <div style={{ marginBottom: 16 }}>
          <div style={{ marginBottom: 6 }}>
            <Text strong>输入 / 问题 <span style={{ color: '#ff4d4f' }}>*</span></Text>
          </div>
          <textarea
            value={goldenAddForm.input}
            onChange={(e) => setGoldenAddForm({ ...goldenAddForm, input: e.target.value })}
            placeholder="请输入测试问题或输入提示..."
            style={{ width: '100%', height: 80, padding: 8, border: '1px solid #d9d9d9', borderRadius: 6, resize: 'vertical', fontFamily: 'inherit' }}
          />
        </div>
        <div style={{ marginBottom: 16 }}>
          <div style={{ marginBottom: 6 }}>
            <Text strong>期望输出 <span style={{ color: '#ff4d4f' }}>*</span></Text>
          </div>
          <textarea
            value={goldenAddForm.expected_output}
            onChange={(e) => setGoldenAddForm({ ...goldenAddForm, expected_output: e.target.value })}
            placeholder="请输入期望的标准答案..."
            style={{ width: '100%', height: 100, padding: 8, border: '1px solid #d9d9d9', borderRadius: 6, resize: 'vertical', fontFamily: 'inherit' }}
          />
        </div>
        <div>
          <div style={{ marginBottom: 6 }}>
            <Text strong>分类</Text>
          </div>
          <input
            value={goldenAddForm.category}
            onChange={(e) => setGoldenAddForm({ ...goldenAddForm, category: e.target.value })}
            placeholder="例如：RAG、工作流、评估..."
            style={{ width: '100%', padding: '6px 8px', border: '1px solid #d9d9d9', borderRadius: 6 }}
          />
        </div>
      </Modal>

      {/* LLM 裁判手动触发弹窗 */}
      <Modal
        title="LLM 手动裁判"
        open={llmJudgeModalOpen}
        onOk={handleRunLLMJudge}
        onCancel={() => setLlmJudgeModalOpen(false)}
        confirmLoading={llmJudgeRunning}
        okText="开始裁判"
        cancelText="取消"
        width={560}
      >
        <div style={{ marginBottom: 16 }}>
          <div style={{ marginBottom: 6 }}>
            <Text strong>被评估对象描述 <span style={{ color: '#ff4d4f' }}>*</span></Text>
          </div>
          <textarea
            value={llmJudgeTarget}
            onChange={(e) => setLlmJudgeTarget(e.target.value)}
            placeholder="请输入被评估的代码/文档/输出内容描述，例如：一个包含 10 个文件的 FastAPI 项目，有用户认证和知识库功能..."
            style={{ width: '100%', height: 100, padding: 8, border: '1px solid #d9d9d9', borderRadius: 6, resize: 'vertical', fontFamily: 'inherit' }}
          />
        </div>
        <div style={{ marginBottom: 8 }}>
          <div style={{ marginBottom: 6 }}>
            <Text strong>评判标准（可选）</Text>
          </div>
          <textarea
            value={llmJudgeCriterion}
            onChange={(e) => setLlmJudgeCriterion(e.target.value)}
            placeholder="留空则使用默认 3 个质量维度（可读性/设计合理性/命名规范性）"
            style={{ width: '100%', height: 72, padding: 8, border: '1px solid #d9d9d9', borderRadius: 6, resize: 'vertical', fontFamily: 'inherit' }}
          />
        </div>
        <div style={{ color: '#999', fontSize: 12 }}>
          <BarChartOutlined /> LLM 裁判仅用于主观语义质量评估，确定性评估（功能/安全/测试）不依赖 LLM 判断
        </div>
      </Modal>
    </div>
  )
}
