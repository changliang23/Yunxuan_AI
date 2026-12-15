import { useEffect, useState } from 'react'
import {
  Row, Col, Card, Table, Tag, Button, Space, Tabs, List, Switch,
  Modal, Form, Input, Select, message, Typography, Statistic, Spin, Empty, Popconfirm,
} from 'antd'
import {
  SafetyOutlined,
  AlertOutlined,
  SafetyCertificateOutlined,
  LockOutlined,
  PlusOutlined,
  WarningOutlined,
  CheckCircleOutlined,
  ClockCircleOutlined,
  ReloadOutlined,
} from '@ant-design/icons'
import {
  getSecurityPolicies,
  createSecurityPolicy,
  toggleSecurityPolicy,
  deleteSecurityPolicy,
  getSecurityEvents,
  getSecurityEventSummary,
  getGuardrails,
  updateGuardrails,
  getOwaspTop10,
  testPromptInjection,
  type SecurityPolicy,
  type SecurityEvent,
  type OwaspItem,
  type GuardrailConfig,
  type SecuritySummary,
} from '@/api/security'

const { Title } = Typography

export default function SecurityPage() {
  const [loading, setLoading] = useState(false)
  const [summary, setSummary] = useState<SecuritySummary | null>(null)
  const [policies, setPolicies] = useState<SecurityPolicy[]>([])
  const [events, setEvents] = useState<SecurityEvent[]>([])
  const [eventsTotal, setEventsTotal] = useState(0)
  const [guardrails, setGuardrails] = useState<GuardrailConfig | null>(null)
  const [owaspList, setOwaspList] = useState<OwaspItem[]>([])
  const [policyModal, setPolicyModal] = useState(false)
  const [form] = Form.useForm()
  const [injectionTest, setInjectionTest] = useState('')
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<any>(null)

  useEffect(() => {
    loadAllData()
  }, [])

  const loadAllData = async () => {
    setLoading(true)
    try {
      // 并行加载，分别 try-catch 避免一个失败全部失败
      const sumPromise = getSecurityEventSummary()
        .then((res) => setSummary(res as any))
        .catch(() => {})
      const polPromise = getSecurityPolicies()
        .then((res) => setPolicies((res as any).policies || []))
        .catch(() => {})
      const evtPromise = getSecurityEvents({ limit: 10 })
        .then((res: any) => {
          setEvents(res.events || [])
          setEventsTotal(res.total || 0)
        })
        .catch(() => {})
      const grdPromise = getGuardrails()
        .then((res) => setGuardrails(res as any))
        .catch(() => {})
      const owpPromise = getOwaspTop10()
        .then((res) => setOwaspList((res as any).owasp_top10 || []))
        .catch(() => {})
      await Promise.all([sumPromise, polPromise, evtPromise, grdPromise, owpPromise])
    } finally {
      setLoading(false)
    }
  }

  const handleTogglePolicy = async (policy: SecurityPolicy, checked: boolean) => {
    try {
      await toggleSecurityPolicy(policy.id, checked)
      message.success(`已${checked ? '启用' : '禁用'}策略`)
      setPolicies((prev) =>
        prev.map((p) => (p.id === policy.id ? { ...p, enabled: checked } : p))
      )
    } catch (e) {
      message.error('操作失败')
    }
  }

  const handleCreatePolicy = async (values: any) => {
    try {
      await createSecurityPolicy(values)
      message.success('策略创建成功')
      setPolicyModal(false)
      form.resetFields()
      loadAllData()
    } catch (e) {
      message.error('创建失败')
    }
  }

  const handleToggleGuardrail = async (key: keyof GuardrailConfig, checked: boolean) => {
    if (!guardrails) return
    try {
      await updateGuardrails({ [key]: checked })
      setGuardrails({ ...guardrails, [key]: checked })
      message.success('配置已更新')
    } catch (e) {
      message.error('更新失败')
    }
  }

  const handleTestInjection = async () => {
    if (!injectionTest.trim()) return
    try {
      setTesting(true)
      const res = await testPromptInjection(injectionTest)
      setTestResult(res)
    } catch (e) {
      message.error('测试失败')
    } finally {
      setTesting(false)
    }
  }

  const statCards = [
    {
      title: '安全事件 (7日)',
      value: summary?.total_events ?? 0,
      icon: <AlertOutlined style={{ color: '#faad14' }} />,
      valueStyle: { color: '#faad14' },
    },
    {
      title: '策略规则数',
      value: policies.length,
      icon: <SafetyCertificateOutlined style={{ color: '#13c2c2' }} />,
    },
    {
      title: '高危事件',
      value: (summary as any)?.by_severity?.high ?? (summary as any)?.high_count ?? 0,
      icon: <WarningOutlined style={{ color: '#f5222d' }} />,
      valueStyle: { color: '#f5222d' },
    },
    {
      title: 'OWASP 覆盖率',
      value: owaspList.length > 0
        ? Math.round((owaspList.filter((o) => o.status === 'covered').length / owaspList.length) * 100)
        : 0,
      suffix: '%',
      icon: <LockOutlined />,
    },
  ]

  const statusIcons: Record<string, any> = {
    covered: <CheckCircleOutlined style={{ color: '#52c41a' }} />,
    partial: <WarningOutlined style={{ color: '#faad14' }} />,
    planned: <ClockCircleOutlined style={{ color: '#bfbfbf' }} />,
  }

  const statusLabels: Record<string, string> = {
    covered: '已覆盖',
    partial: '部分覆盖',
    planned: '规划中',
  }

  const policyTabItems = [
    {
      key: 'policies',
      label: '策略规则',
      children: (
        <div>
          <div style={{ marginBottom: 16, display: 'flex', justifyContent: 'space-between' }}>
            <span>共 {policies.length} 条策略</span>
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setPolicyModal(true)}>
              新建策略
            </Button>
          </div>
          {policies.length === 0 ? (
            <Empty description="暂无策略规则" />
          ) : (
            <Table
              dataSource={policies}
              columns={[
                { title: '策略 ID', dataIndex: 'id', key: 'id', width: 200 },
                { title: '名称', dataIndex: 'name', key: 'name' },
                {
                  title: '权限级别',
                  dataIndex: 'permission',
                  key: 'permission',
                  width: 120,
                  render: (p: string) => <Tag color="blue">{p}</Tag>,
                },
                {
                  title: '效果',
                  dataIndex: 'effect',
                  key: 'effect',
                  width: 100,
                  render: (e: string) => <Tag color={e === 'allow' ? 'green' : 'red'}>{e}</Tag>,
                },
                { title: '优先级', dataIndex: 'priority', key: 'priority', width: 80 },
                {
                  title: '状态',
                  dataIndex: 'enabled',
                  key: 'enabled',
                  width: 80,
                  render: (e: boolean, record: any) => (
                    <Switch
                      checked={e}
                      onChange={(v) => handleTogglePolicy(record, v)}
                    />
                  ),
                },
                {
                  title: '操作',
                  key: 'action',
                  width: 120,
                  render: (_: any, record: any) => (
                    <Space>
                      <Popconfirm
                        title="确认删除该策略？"
                        description={`将删除策略 ${record.name || record.id}，此操作不可撤销`}
                        onConfirm={async () => {
                          try {
                            await deleteSecurityPolicy(record.id)
                            message.success('已删除')
                            loadAllData()
                          } catch {
                            message.error('删除失败')
                          }
                        }}
                        okText="确认删除"
                        okButtonProps={{ danger: true }}
                      >
                        <Button type="link" size="small" danger>删除</Button>
                      </Popconfirm>
                    </Space>
                  ),
                },
              ]}
              rowKey="id"
              pagination={false}
              size="small"
            />
          )}
        </div>
      ),
    },
    {
      key: 'events',
      label: '安全事件',
      children: (
        <Table
          loading={loading}
          dataSource={events}
          columns={[
            { title: '事件 ID', dataIndex: 'id', key: 'id', width: 160 },
            {
              title: '类型',
              dataIndex: 'event_type',
              key: 'type',
              width: 180,
              render: (t: string) => <Tag>{t}</Tag>,
            },
            {
              title: '严重程度',
              dataIndex: 'severity',
              key: 'severity',
              width: 100,
              render: (s: string) => {
                const colors: Record<string, string> = {
                  critical: 'red',
                  high: 'orange',
                  medium: 'gold',
                  low: 'blue',
                }
                return <Tag color={colors[s]}>{s}</Tag>
              },
            },
            { title: '来源', dataIndex: 'source', key: 'source', width: 140 },
            { title: '描述', dataIndex: 'description', key: 'desc' },
            { title: '时间', dataIndex: 'created_at', key: 'time', width: 160 },
          ]}
          rowKey="id"
          pagination={{ pageSize: 10, total: eventsTotal }}
          size="small"
        />
      ),
    },
    {
      key: 'guardrails',
      label: '防护配置',
      children: guardrails ? (
        <Card>
          <List
            dataSource={[
              { key: 'prompt_injection_detection', title: 'Prompt 注入检测', desc: '检测并拦截 Prompt Injection 攻击' },
              { key: 'data_leakage_protection', title: '数据泄露防护', desc: '输出中自动屏蔽敏感数据' },
              { key: 'harmful_content_filter', title: '有害内容过滤', desc: '过滤违法违规内容' },
              { key: 'pii_masking', title: 'PII 脱敏', desc: '个人身份信息自动脱敏' },
            ]}
            renderItem={(item) => (
              <List.Item
                actions={[
                  <Switch
                    key="switch"
                    checked={!!(guardrails as any)[item.key]}
                    onChange={(v) =>
                      handleToggleGuardrail(item.key as keyof GuardrailConfig, v)
                    }
                  />,
                ]}
              >
                <List.Item.Meta title={item.title} description={item.desc} />
              </List.Item>
            )}
          />
        </Card>
      ) : (
        <Empty description="加载中..." />
      ),
    },
    {
      key: 'owasp',
      label: 'OWASP Top 10',
      children: owaspList.length > 0 ? (
        <Row gutter={[16, 16]}>
          {owaspList.map((item) => (
            <Col xs={24} sm={12} md={8} lg={6} key={item.id}>
              <Card size="small">
                <Space>
                  {statusIcons[item.status]}
                  <div>
                    <div style={{ fontWeight: 600 }}>{item.id}</div>
                    <div style={{ fontSize: 12, color: '#888' }}>{item.name}</div>
                    <Tag
                      style={{ marginTop: 4, fontSize: 11 }}
                      color={
                        item.status === 'covered'
                          ? 'green'
                          : item.status === 'partial'
                          ? 'orange'
                          : 'default'
                      }
                    >
                      {statusLabels[item.status] || item.status}
                    </Tag>
                  </div>
                </Space>
              </Card>
            </Col>
          ))}
        </Row>
      ) : (
        <Empty description="暂无数据" />
      ),
    },
    {
      key: 'injection-test',
      label: '注入测试',
      children: (
        <Card>
          <Space.Compact style={{ width: '100%', marginBottom: 16 }}>
            <Input.TextArea
              rows={3}
              placeholder="输入要测试的 Prompt，检测是否包含注入攻击..."
              value={injectionTest}
              onChange={(e) => setInjectionTest(e.target.value)}
            />
          </Space.Compact>
          <Button
            type="primary"
            icon={<SafetyOutlined />}
            onClick={handleTestInjection}
            loading={testing}
          >
            检测注入
          </Button>
          {testResult && (
            <Card
              size="small"
              style={{ marginTop: 16 }}
              title={
                <Space>
                  {testResult.safe ? (
                    <CheckCircleOutlined style={{ color: '#52c41a' }} />
                  ) : (
                    <AlertOutlined style={{ color: '#f5222d' }} />
                  )}
                  {testResult.safe ? '安全' : `检测到注入风险（${testResult.risk_level}）`}
                </Space>
              }
            >
              {testResult.detected_patterns?.length > 0 ? (
                <p>
                  匹配模式：
                  {testResult.detected_patterns.map((p: string) => (
                    <Tag key={p} color="red" style={{ marginLeft: 4 }}>{p}</Tag>
                  ))}
                </p>
              ) : (
                <p>未匹配到已知注入模式。</p>
              )}
            </Card>
          )}
        </Card>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">安全策略中心</div>
          <div className="page-desc">六层安全架构 + OWASP LLM Top 10 防护</div>
        </div>
        <Button icon={<ReloadOutlined />} onClick={loadAllData}>
          刷新
        </Button>
      </div>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        {statCards.map((card) => (
          <Col xs={12} md={6} key={card.title}>
            <Card>
              <Statistic
                title={card.title}
                value={card.value}
                suffix={card.suffix}
                prefix={card.icon}
                valueStyle={card.valueStyle}
              />
            </Card>
          </Col>
        ))}
      </Row>

      <Card>
        <Tabs items={policyTabItems} />
      </Card>

      <Modal
        title="新建策略规则"
        open={policyModal}
        onCancel={() => setPolicyModal(false)}
        footer={null}
      >
        <Form form={form} layout="vertical" onFinish={handleCreatePolicy}>
          <Form.Item label="策略名称" name="name" rules={[{ required: true }]}>
            <Input placeholder="例如：生产环境写保护" />
          </Form.Item>
          <Form.Item label="权限级别" name="permission" rules={[{ required: true }]}>
            <Select>
              <Select.Option value="READ">READ</Select.Option>
              <Select.Option value="WRITE">WRITE</Select.Option>
              <Select.Option value="HIGH_RISK">HIGH_RISK</Select.Option>
              <Select.Option value="SYSTEM">SYSTEM</Select.Option>
            </Select>
          </Form.Item>
          <Form.Item label="效果" name="effect" rules={[{ required: true }]}>
            <Select>
              <Select.Option value="allow">Allow (允许)</Select.Option>
              <Select.Option value="deny">Deny (拒绝)</Select.Option>
            </Select>
          </Form.Item>
          <Form.Item label="优先级" name="priority" initialValue={100}>
            <Input type="number" />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={3} />
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" htmlType="submit">
                创建
              </Button>
              <Button onClick={() => setPolicyModal(false)}>取消</Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
