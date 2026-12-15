import { useEffect, useState } from 'react'
import {
  Card, Tabs, Form, Input, Select, InputNumber, Switch,
  Button, Space, Divider, Typography, Row, Col, Tag, message, Spin,
  Modal, Drawer,
} from 'antd'
import {
  SettingOutlined,
  RobotOutlined,
  DatabaseOutlined,
  SafetyOutlined,
  ApiOutlined,
  PlayCircleOutlined,
  EditOutlined,
  CheckCircleOutlined,
  CloseCircleOutlined,
} from '@ant-design/icons'
import {
  getSystemConfig,
  getSystemInfo,
  type SystemConfig,
} from '@/api/system'
import {
  getSandboxConfig,
  updateSandboxConfig,
  getSandboxStatus,
  testSandbox,
  type SandboxConfig,
} from '@/api/sandbox'
import {
  getIntegrationsOverview,
  testIntegration,
  getJiraConfig,
  updateJiraConfig,
  getConfluenceConfig,
  updateConfluenceConfig,
  getZentaoConfig,
  updateZentaoConfig,
  getGitConfig,
  updateGitConfig,
  getCiCdConfig,
  updateCiCdConfig,
  getTestManagementConfig,
  updateTestManagementConfig,
  type IntegrationOverview,
  type JiraConfig,
  type ConfluenceConfig,
  type ZentaoConfig,
  type GitConfig,
  type CiCdConfig,
  type TestManagementConfig,
} from '@/api/integrations'
import { getGuardrails, updateGuardrails, type GuardrailConfig } from '@/api/security'
import {
  getContextConfig,
  updateQdrantConfig,
  testQdrantConnection,
  migrateQdrantData,
  getLLMConfig,
  updateLLMConfig,
  type RagConfig,
} from '@/api/context'

const { Title, Text } = Typography

type IntegrationKey = 'jira' | 'confluence' | 'zentao' | 'git' | 'ci_cd' | 'test_management'

export default function SettingsPage() {
  const [loading, setLoading] = useState(false)
  const [systemConfig, setSystemConfig] = useState<SystemConfig | null>(null)
  const [sandboxConfig, setSandboxConfig] = useState<SandboxConfig | null>(null)
  const [sandboxStatus, setSandboxStatus] = useState<any>(null)
  const [integrations, setIntegrations] = useState<IntegrationOverview | null>(null)
  const [guardrails, setGuardrails] = useState<GuardrailConfig | null>(null)
  const [ragConfig, setRagConfig] = useState<RagConfig | null>(null)
  const [llmForm] = Form.useForm()
  const [dbForm] = Form.useForm()
  const [sandboxForm] = Form.useForm()
  const [securityForm] = Form.useForm()
  const [workflowForm] = Form.useForm()
  const [testingSandbox, setTestingSandbox] = useState(false)
  // Qdrant 配置
  const [qdrantForm] = Form.useForm()
  const [testingQdrant, setTestingQdrant] = useState(false)
  const [qdrantTestResult, setQdrantTestResult] = useState<{
    connected: boolean
    message: string
  } | null>(null)
  const [migrating, setMigrating] = useState(false)
  const [migrateModalOpen, setMigrateModalOpen] = useState(false)
  const [migrateResult, setMigrateResult] = useState<any>(null)

  // 集成配置抽屉
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [activeIntegration, setActiveIntegration] = useState<IntegrationKey | null>(null)
  const [drawerLoading, setDrawerLoading] = useState(false)
  const [drawerSaving, setDrawerSaving] = useState(false)
  const [jiraForm] = Form.useForm()
  const [confluenceForm] = Form.useForm()
  const [zentaoForm] = Form.useForm()
  const [gitForm] = Form.useForm()
  const [ciCdForm] = Form.useForm()
  const [testMgmtForm] = Form.useForm()

  useEffect(() => {
    loadAllConfig()
  }, [])

  const loadAllConfig = async () => {
    setLoading(true)
    try {
      const sysPromise = getSystemConfig()
        .then((res) => setSystemConfig(res))
        .catch(() => {})
      const sbConfPromise = getSandboxConfig()
        .then((res) => {
          setSandboxConfig(res)
          sandboxForm.setFieldsValue(res)
        })
        .catch(() => {})
      const sbStatusPromise = getSandboxStatus()
        .then((res) => setSandboxStatus(res))
        .catch(() => {})
      const intPromise = getIntegrationsOverview()
        .then((res) => setIntegrations(res))
        .catch(() => {})
      const grdPromise = getGuardrails()
        .then((res) => {
          setGuardrails(res)
          securityForm.setFieldsValue(res as any)
        })
        .catch(() => {})
      const ragPromise = getContextConfig()
        .then((res) => {
          setRagConfig(res)
          qdrantForm.setFieldsValue({
            mode: res.qdrant_mode,
            url: res.qdrant_url,
            api_key: res.qdrant_api_key || '',
            collection: res.qdrant_collection,
            path: res.qdrant_path,
            distance: res.qdrant_distance,
          })
        })
        .catch(() => {})
      const llmPromise = getLLMConfig()
        .then((res) => {
          llmForm.setFieldsValue({
            provider: res.provider,
            base_url: res.base_url,
            api_key: res.api_key || '',
            model: res.model,
            temperature: res.temperature,
            max_tokens: res.max_tokens,
          })
        })
        .catch(() => {})
      await Promise.all([
        sysPromise,
        sbConfPromise,
        sbStatusPromise,
        intPromise,
        grdPromise,
        ragPromise,
        llmPromise,
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleSaveSandbox = async () => {
    try {
      const values = await sandboxForm.validateFields()
      await updateSandboxConfig(values)
      message.success('沙箱配置已保存')
      setSandboxConfig(values)
    } catch (e) {
      message.error('保存失败')
    }
  }

  // ---- Qdrant ----

  const handleTestQdrant = async () => {
    try {
      setTestingQdrant(true)
      setQdrantTestResult(null)
      const values = await qdrantForm.validateFields()
      const res: any = await testQdrantConnection(values)
      if (res.connected) {
        setQdrantTestResult({
          connected: true,
          message: `连接成功！已发现 ${res.collections?.length || 0} 个集合${res.collection_exists ? `，集合 "${values.collection}" 已存在` : ''}`,
        })
      } else {
        setQdrantTestResult({ connected: false, message: res.error || '连接失败' })
      }
    } catch (e: any) {
      setQdrantTestResult({ connected: false, message: e.message || '测试失败' })
    } finally {
      setTestingQdrant(false)
    }
  }

  const handleSaveQdrant = async () => {
    try {
      const values = await qdrantForm.validateFields()
      await updateQdrantConfig(values)
      message.success('Qdrant 配置已保存')
      // 重新加载配置
      const newConfig = await getContextConfig()
      setRagConfig(newConfig)
    } catch (e) {
      message.error('保存失败')
    }
  }

  const handleMigrate = async (overwrite: boolean) => {
    try {
      setMigrating(true)
      setMigrateResult(null)
      const values = await qdrantForm.validateFields()
      if (values.mode !== 'remote' || !values.url) {
        message.error('请先配置远程 Qdrant 并保存')
        return
      }
      const res: any = await migrateQdrantData({
        source_mode: 'local',
        target_url: values.url,
        target_api_key: values.api_key === '***' ? '' : values.api_key,
        target_collection: values.collection,
        overwrite,
      })
      setMigrateResult(res)
      if (res.success) {
        message.success(`迁移成功！已迁移 ${res.migrated} 条向量`)
      } else {
        message.error(res.error || '迁移失败')
      }
    } catch (e: any) {
      message.error(e.message || '迁移失败')
    } finally {
      setMigrating(false)
    }
  }

  const handleTestSandbox = async () => {
    try {
      setTestingSandbox(true)
      const res = await testSandbox()
      if ((res as any).success) {
        message.success(`沙箱测试通过，耗时 ${(res as any).duration_ms}ms`)
      } else {
        message.error((res as any).error || '沙箱测试失败')
      }
    } catch (e) {
      message.error('测试失败')
    } finally {
      setTestingSandbox(false)
    }
  }

  const handleTestIntegration = async (name: string) => {
    try {
      const res = await testIntegration(name)
      if ((res as any).success) {
        message.success(`${name} 连接成功`)
      } else {
        message.error(`${name} 连接失败: ${(res as any).message}`)
      }
    } catch (e) {
      message.error('测试失败')
    }
  }

  const handleSaveSecurity = async () => {
    try {
      const values = await securityForm.validateFields()
      await updateGuardrails(values)
      message.success('安全配置已保存')
      setGuardrails(values)
    } catch (e) {
      message.error('保存失败')
    }
  }

  const integrationCards: { key: IntegrationKey; name: string; desc: string; color: string }[] = [
    { key: 'jira', name: 'Jira', desc: '任务管理 / Bug 跟踪 / 用户故事', color: 'blue' },
    { key: 'confluence', name: 'Confluence', desc: '文档管理 / 需求 / 测试报告同步', color: 'green' },
    { key: 'zentao', name: '禅道 (ZenTao)', desc: '国产项目管理 / 测试 / 文档', color: 'default' },
    { key: 'git', name: 'Git', desc: '代码仓库 / 分支管理', color: 'orange' },
    { key: 'ci_cd', name: 'CI/CD', desc: '持续集成 / 自动部署', color: 'purple' },
    { key: 'test_management', name: '测试管理', desc: 'Kiwi TCMS / TestRail / Zephyr', color: 'cyan' },
  ]

  const getIntegrationStatus = (key: IntegrationKey): { connected: boolean; enabled: boolean } => {
    if (!integrations) return { connected: false, enabled: false }
    const item = (integrations as any)[key]
    return {
      connected: !!item?.connected,
      enabled: item?.enabled ?? item?.connected ?? false,
    }
  }

  const handleOpenConfig = async (key: IntegrationKey) => {
    setActiveIntegration(key)
    setDrawerOpen(true)
    setDrawerLoading(true)
    try {
      let data: any
      switch (key) {
        case 'jira':
          data = await getJiraConfig()
          jiraForm.setFieldsValue(data)
          break
        case 'confluence':
          data = await getConfluenceConfig()
          confluenceForm.setFieldsValue(data)
          break
        case 'zentao':
          data = await getZentaoConfig()
          zentaoForm.setFieldsValue(data)
          break
        case 'git':
          data = await getGitConfig()
          gitForm.setFieldsValue(data)
          break
        case 'ci_cd':
          data = await getCiCdConfig()
          ciCdForm.setFieldsValue(data)
          break
        case 'test_management':
          data = await getTestManagementConfig()
          testMgmtForm.setFieldsValue(data)
          break
      }
    } catch (e) {
      message.error('加载配置失败')
    } finally {
      setDrawerLoading(false)
    }
  }

  const handleSaveConfig = async () => {
    if (!activeIntegration) return
    setDrawerSaving(true)
    try {
      let form: any
      let updateFn: any
      switch (activeIntegration) {
        case 'jira':
          form = jiraForm; updateFn = updateJiraConfig; break
        case 'confluence':
          form = confluenceForm; updateFn = updateConfluenceConfig; break
        case 'zentao':
          form = zentaoForm; updateFn = updateZentaoConfig; break
        case 'git':
          form = gitForm; updateFn = updateGitConfig; break
        case 'ci_cd':
          form = ciCdForm; updateFn = updateCiCdConfig; break
        case 'test_management':
          form = testMgmtForm; updateFn = updateTestManagementConfig; break
      }
      const values = await form.validateFields()
      await updateFn(values)
      message.success('配置已保存')
      loadAllConfig()
    } catch (e: any) {
      if (e?.errorFields) return // 表单校验失败
      message.error('保存失败')
    } finally {
      setDrawerSaving(false)
    }
  }

  const handleTestConnection = async (key: IntegrationKey) => {
    try {
      const res: any = await testIntegration(key)
      if (res.connected) {
        message.success('连接成功')
      } else {
        message.error('连接失败，请检查配置')
      }
    } catch (e) {
      message.error('测试失败')
    }
  }

  const drawerTitleMap: Record<IntegrationKey, string> = {
    jira: 'Jira 配置',
    confluence: 'Confluence 配置',
    zentao: '禅道配置',
    git: 'Git 配置',
    ci_cd: 'CI/CD 配置',
    test_management: '测试管理配置',
  }

  const tabItems = [
    {
      key: 'llm',
      label: (
        <Space>
          <RobotOutlined /> LLM 配置
        </Space>
      ),
      children: (
        <Card>
          <Form
            form={llmForm}
            layout="vertical"
            onFinish={async (values) => {
              try {
                await updateLLMConfig(values)
                message.success('LLM 配置已保存')
              } catch (e: any) {
                message.error(e?.message || '保存失败')
              }
            }}
          >
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item label="LLM 提供商" name="provider">
                  <Select
                    options={[
                      { value: 'openai_compatible', label: 'OpenAI 兼容' },
                      { value: 'anthropic', label: 'Anthropic' },
                      { value: 'deepseek', label: 'DeepSeek' },
                      { value: 'qwen', label: '通义千问' },
                    ]}
                  />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item label="模型名称" name="model">
                  <Input placeholder="gpt-4o-mini" />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item label="Base URL" name="base_url">
              <Input placeholder="https://api.openai.com/v1" />
            </Form.Item>
            <Form.Item label="API Key" name="api_key">
              <Input.Password placeholder="sk-...（留 *** 表示不修改）" />
            </Form.Item>
            <Row gutter={24}>
              <Col xs={12} md={6}>
                <Form.Item label="Temperature" name="temperature">
                  <InputNumber step={0.1} min={0} max={2} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item label="Max Tokens" name="max_tokens">
                  <InputNumber min={1} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item>
              <Button type="primary" htmlType="submit">
                保存配置
              </Button>
            </Form.Item>
          </Form>

          <Divider />

          <Title level={5}>Embedding 配置</Title>
          {ragConfig && (
            <Form layout="vertical">
              <Row gutter={24}>
                <Col xs={24} md={8}>
                  <Form.Item label="Embedding 模型">
                    <Input value={ragConfig.embedding_model} readOnly />
                  </Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item label="向量数据库">
                    <Input value={ragConfig.vector_db} readOnly />
                  </Form.Item>
                </Col>
              </Row>
            </Form>
          )}
        </Card>
      ),
    },
    {
      key: 'database',
      label: (
        <Space>
          <DatabaseOutlined /> 数据库 & 向量库
        </Space>
      ),
      children: (
        <Card>
          <Form form={dbForm} layout="vertical">
            <Title level={5}>关系数据库</Title>
            <Form.Item label="数据库 URL">
              <Input placeholder="sqlite:///./data/yunxuan_ai.db" />
            </Form.Item>

            <Divider />
            <Title level={5}>Qdrant 向量数据库</Title>
            <Form form={qdrantForm} layout="vertical">
              <Row gutter={24}>
                <Col xs={24} md={12}>
                  <Form.Item
                    label="运行模式"
                    name="mode"
                    rules={[{ required: true, message: '请选择模式' }]}
                  >
                    <Select>
                      <Select.Option value="local">本地模式（文件存储）</Select.Option>
                      <Select.Option value="remote">远程模式（Qdrant 服务器）</Select.Option>
                    </Select>
                  </Form.Item>
                </Col>
                <Col xs={24} md={12}>
                  <Form.Item label="集合名称" name="collection">
                    <Input placeholder="context_store" />
                  </Form.Item>
                </Col>
              </Row>

              <Form.Item
                noStyle
                shouldUpdate={(prev: any, cur: any) => prev.mode !== cur.mode}
              >
                {({ getFieldValue }) => {
                  const mode = getFieldValue('mode')
                  return mode === 'remote' ? (
                    <Row gutter={24}>
                      <Col xs={24} md={16}>
                        <Form.Item
                          label="Qdrant 服务地址"
                          name="url"
                          rules={[{ required: true, message: '请输入 Qdrant URL' }]}
                        >
                          <Input placeholder="http://localhost:6333" />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={8}>
                        <Form.Item label="API Key" name="api_key">
                          <Input.Password placeholder="可选" />
                        </Form.Item>
                      </Col>
                    </Row>
                  ) : (
                    <Row gutter={24}>
                      <Col xs={24} md={24}>
                        <Form.Item label="本地存储路径" name="path">
                          <Input placeholder="./data/qdrant" />
                        </Form.Item>
                      </Col>
                    </Row>
                  )
                }}
              </Form.Item>

              <Row gutter={24}>
                <Col xs={24} md={8}>
                  <Form.Item label="距离函数" name="distance">
                    <Select>
                      <Select.Option value="cosine">Cosine</Select.Option>
                      <Select.Option value="dot">Dot Product</Select.Option>
                      <Select.Option value="euclid">Euclidean</Select.Option>
                    </Select>
                  </Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item label="Embedding 模型">
                    <Input value={ragConfig?.embedding_model || '-'} readOnly />
                  </Form.Item>
                </Col>
                <Col xs={24} md={8}>
                  <Form.Item label="向量维度">
                    <Input value={ragConfig?.embedding_dimension || '-'} readOnly />
                  </Form.Item>
                </Col>
              </Row>

              {qdrantTestResult && (
                <div style={{ marginBottom: 16, padding: 12, borderRadius: 4,
                  background: qdrantTestResult.connected ? '#f6ffed' : '#fff2f0',
                  border: `1px solid ${qdrantTestResult.connected ? '#b7eb8f' : '#ffccc7'}`
                }}>
                  <Space>
                    {qdrantTestResult.connected ? (
                      <CheckCircleOutlined style={{ color: '#52c41a' }} />
                    ) : (
                      <CloseCircleOutlined style={{ color: '#ff4d4f' }} />
                    )}
                    <Text>{qdrantTestResult.message}</Text>
                  </Space>
                </div>
              )}

              <Form.Item>
                <Space>
                  <Button type="primary" onClick={handleSaveQdrant}>
                    保存配置
                  </Button>
                  <Button
                    icon={<PlayCircleOutlined />}
                    onClick={handleTestQdrant}
                    loading={testingQdrant}
                  >
                    测试连接
                  </Button>
                  <Button
                    type="primary"
                    ghost
                    onClick={() => { setMigrateResult(null); setMigrateModalOpen(true) }}
                  >
                    从本地迁移到远程
                  </Button>
                </Space>
              </Form.Item>
            </Form>

            {/* 数据迁移弹窗 */}
            <Modal
              title="Qdrant 数据迁移"
              open={migrateModalOpen}
              onCancel={() => setMigrateModalOpen(false)}
              footer={null}
              width={520}
            >
              <div style={{ marginBottom: 16 }}>
                <Text type="secondary">
                  将本地 Qdrant 中的所有向量数据迁移到远程 Qdrant 服务器。
                  迁移过程中会保留所有向量和元数据。
                </Text>
              </div>
              {ragConfig && (
                <div style={{ padding: 16, background: '#fafafa', borderRadius: 4, marginBottom: 16 }}>
                  <div style={{ fontSize: 12, color: '#888', marginBottom: 8 }}>源（本地）</div>
                  <div>集合: <Text code>{ragConfig.qdrant_collection}</Text></div>
                  <div>路径: <Text code>{ragConfig.qdrant_path}</Text></div>
                </div>
              )}
              {migrateResult ? (
                <div style={{ padding: 16, borderRadius: 4,
                  background: migrateResult.success ? '#f6ffed' : '#fff2f0',
                  border: `1px solid ${migrateResult.success ? '#b7eb8f' : '#ffccc7'}`,
                  marginBottom: 16
                }}>
                  {migrateResult.success ? (
                    <>
                      <div style={{ fontWeight: 600, color: '#52c41a', marginBottom: 4 }}>
                        ✓ 迁移成功
                      </div>
                      <div style={{ fontSize: 12 }}>
                        已迁移 {migrateResult.migrated} / {migrateResult.total} 条向量，
                        耗时 {migrateResult.elapsed_seconds} 秒
                      </div>
                    </>
                  ) : (
                    <>
                      <div style={{ fontWeight: 600, color: '#ff4d4f', marginBottom: 4 }}>
                        ✗ 迁移失败
                      </div>
                      <div style={{ fontSize: 12 }}>{migrateResult.error}</div>
                    </>
                  )}
                </div>
              ) : null}
              <Space>
                <Button
                  type="primary"
                  loading={migrating}
                  onClick={() => handleMigrate(false)}
                >
                  开始迁移
                </Button>
                <Button
                  danger
                  loading={migrating}
                  onClick={() => {
                    Modal.confirm({
                      title: '确认覆盖？',
                      content: '目标集合已存在时将先删除再创建，数据会被清空。',
                      okText: '确认覆盖并迁移',
                      okType: 'danger',
                      onOk: () => handleMigrate(true),
                    })
                  }}
                >
                  覆盖目标集合并迁移
                </Button>
                <Button onClick={() => setMigrateModalOpen(false)}>
                  取消
                </Button>
              </Space>
            </Modal>
          </Form>
        </Card>
      ),
    },
    {
      key: 'integrations',
      label: (
        <Space>
          <ApiOutlined /> 外部集成
        </Space>
      ),
      children: (
        <Card>
          <Row gutter={[16, 16]}>
            {integrationCards.map((item) => {
              const status = getIntegrationStatus(item.key)
              return (
                <Col xs={24} md={12} lg={8} key={item.key}>
                  <Card
                    size="small"
                    title={item.name}
                    extra={
                      <Tag color={status.connected ? 'green' : 'default'}>
                        {status.connected ? '已连接' : '未配置'}
                      </Tag>
                    }
                  >
                    <p style={{ color: '#888', fontSize: 12, margin: 0, minHeight: 32 }}>
                      {item.desc}
                    </p>
                    <Space style={{ marginTop: 8 }}>
                      <Button
                        type="link"
                        size="small"
                        style={{ paddingLeft: 0 }}
                        onClick={() => handleTestConnection(item.key)}
                      >
                        测试连接
                      </Button>
                      <Button
                        type="link"
                        size="small"
                        icon={<EditOutlined />}
                        onClick={() => handleOpenConfig(item.key)}
                      >
                        配置
                      </Button>
                    </Space>
                  </Card>
                </Col>
              )
            })}
          </Row>

          {/* 配置抽屉 */}
          <Drawer
            title={activeIntegration ? drawerTitleMap[activeIntegration] : '配置'}
            width={640}
            open={drawerOpen}
            onClose={() => setDrawerOpen(false)}
            extra={
              <Space>
                <Button onClick={() => setDrawerOpen(false)}>取消</Button>
                <Button type="primary" onClick={handleSaveConfig} loading={drawerSaving}>
                  保存
                </Button>
              </Space>
            }
          >
            {drawerLoading ? (
              <div style={{ textAlign: 'center', padding: 60 }}>
                <Spin />
              </div>
            ) : (
              <>
                {activeIntegration === 'jira' && (
                  <Form form={jiraForm} layout="vertical">
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="服务商" name="provider">
                          <Select
                            options={[
                              { value: 'atlassian_cloud', label: 'Atlassian Cloud' },
                              { value: 'server', label: 'Jira Server' },
                              { value: 'datacenter', label: 'Jira Data Center' },
                            ]}
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="Base URL" name="base_url" rules={[{ required: true }]}>
                          <Input placeholder="https://your-domain.atlassian.net" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="用户名 / 邮箱" name="username">
                          <Input placeholder="your@email.com" />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="API Token" name="api_token">
                          <Input.Password placeholder="ATATT3xFf..." />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={12} md={6}>
                        <Form.Item label="超时(秒)" name="timeout">
                          <InputNumber min={1} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认项目" name="default_project">
                          <Input placeholder="PROJ" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认Issue类型" name="default_issue_type">
                          <Input placeholder="Story" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认优先级" name="default_priority">
                          <Input placeholder="Medium" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Divider orientation="left">Issue 类型名称</Divider>
                    <Row gutter={16}>
                      <Col xs={12} md={8}>
                        <Form.Item label="Story" name="story_issue_type">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="Bug" name="bug_issue_type">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="Task" name="task_issue_type">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="Sub-task" name="subtask_issue_type">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="Epic" name="epic_issue_type">
                          <Input />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Divider orientation="left">工作流状态名称</Divider>
                    <Row gutter={16}>
                      <Col xs={12} md={6}>
                        <Form.Item label="待办" name="todo_status">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="进行中" name="in_progress_status">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="完成" name="done_status">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="阻塞" name="blocked_status">
                          <Input />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Divider orientation="left">Bug 默认配置</Divider>
                    <Form.Item label="Bug 默认优先级" name="bug_default_priority">
                      <Input />
                    </Form.Item>
                  </Form>
                )}

                {activeIntegration === 'confluence' && (
                  <Form form={confluenceForm} layout="vertical">
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="服务商" name="provider">
                          <Select
                            options={[
                              { value: 'atlassian_cloud', label: 'Atlassian Cloud' },
                              { value: 'server', label: 'Confluence Server' },
                              { value: 'datacenter', label: 'Confluence Data Center' },
                            ]}
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="Base URL" name="base_url" rules={[{ required: true }]}>
                          <Input placeholder="https://your-domain.atlassian.net/wiki" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="用户名 / 邮箱" name="username">
                          <Input placeholder="your@email.com" />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="API Token" name="api_token">
                          <Input.Password placeholder="ATATT3xFf..." />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={12} md={6}>
                        <Form.Item label="超时(秒)" name="timeout">
                          <InputNumber min={1} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="Context Path" name="context_path">
                          <Input placeholder="/wiki" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认空间" name="default_space">
                          <Input placeholder="~yourspace" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认父页面ID" name="default_parent_page_id">
                          <Input placeholder="123456" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={12} md={8}>
                        <Form.Item label="启用" name="enabled" valuePropName="checked">
                          <Switch />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={16}>
                        <Form.Item label="报告标题前缀" name="report_title_prefix">
                          <Input placeholder="[测试报告] " />
                        </Form.Item>
                      </Col>
                    </Row>
                  </Form>
                )}

                {activeIntegration === 'zentao' && (
                  <Form form={zentaoForm} layout="vertical">
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="Base URL" name="base_url">
                          <Input placeholder="http://localhost:8081" />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="用户名" name="username">
                          <Input placeholder="admin" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="密码" name="password">
                          <Input.Password placeholder="123456" />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="超时(秒)" name="timeout">
                          <InputNumber min={1} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="启用" name="enabled" valuePropName="checked">
                          <Switch />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Divider orientation="left">默认配置</Divider>
                    <Row gutter={16}>
                      <Col xs={12} md={8}>
                        <Form.Item label="默认产品" name="default_product">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="默认项目" name="default_project">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="默认执行" name="default_execution">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="需求优先级" name="default_story_pri">
                          <InputNumber min={1} max={5} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="任务优先级" name="default_task_pri">
                          <InputNumber min={1} max={5} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="Bug严重程度" name="bug_default_severity">
                          <InputNumber min={1} max={5} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="Bug优先级" name="bug_default_pri">
                          <InputNumber min={1} max={5} style={{ width: '100%' }} />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={8}>
                        <Form.Item label="文档类型" name="doc_default_type">
                          <Input placeholder="html" />
                        </Form.Item>
                      </Col>
                    </Row>
                  </Form>
                )}

                {activeIntegration === 'git' && (
                  <Form form={gitForm} layout="vertical">
                    <Form.Item label="远程仓库地址" name="remote_url">
                      <Input placeholder="https://github.com/your-org/your-repo.git" />
                    </Form.Item>
                    <Form.Item label="访问 Token" name="token">
                      <Input.Password placeholder="ghp_xxxxxxxxxxxx" />
                    </Form.Item>
                    <Form.Item label="分支前缀" name="branch_prefix">
                      <Input placeholder="ai-generated/" />
                    </Form.Item>
                  </Form>
                )}

                {activeIntegration === 'ci_cd' && (
                  <Form form={ciCdForm} layout="vertical">
                    <Row gutter={16}>
                      <Col xs={24} md={12}>
                        <Form.Item label="CI/CD 平台" name="platform">
                          <Select
                            options={[
                              { value: 'github', label: 'GitHub Actions' },
                              { value: 'gitlab', label: 'GitLab CI' },
                              { value: 'jenkins', label: 'Jenkins' },
                            ]}
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} md={12}>
                        <Form.Item label="工作流名称" name="workflow_name">
                          <Input placeholder="deploy.yml" />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Form.Item label="触发 Token" name="trigger_token">
                      <Input.Password placeholder="用于触发流水线的 token" />
                    </Form.Item>
                  </Form>
                )}

                {activeIntegration === 'test_management' && (
                  <Form form={testMgmtForm} layout="vertical">
                    <Row gutter={16}>
                      <Col xs={12} md={8}>
                        <Form.Item label="启用" name="enabled" valuePropName="checked">
                          <Switch />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={16}>
                        <Form.Item label="测试管理工具" name="provider">
                          <Select
                            options={[
                              { value: 'kiwi', label: 'Kiwi TCMS' },
                              { value: 'testrail', label: 'TestRail' },
                              { value: 'zephyr', label: 'Zephyr' },
                              { value: 'testlink', label: 'TestLink' },
                              { value: 'polarion', label: 'Polarion' },
                            ]}
                          />
                        </Form.Item>
                      </Col>
                    </Row>
                    <Row gutter={16}>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认产品" name="default_product">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认版本" name="default_version">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认构建" name="default_build">
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col xs={12} md={6}>
                        <Form.Item label="默认分类" name="default_category">
                          <Input />
                        </Form.Item>
                      </Col>
                    </Row>
                  </Form>
                )}
              </>
            )}
          </Drawer>
        </Card>
      ),
    },
    {
      key: 'security',
      label: (
        <Space>
          <SafetyOutlined /> 安全 & 沙箱
        </Space>
      ),
      children: (
        <Card>
          <Form form={securityForm} layout="vertical" onFinish={handleSaveSecurity}>
            <Row gutter={24}>
              <Col xs={24} md={12}>
                <Form.Item
                  label="Prompt 注入检测"
                  name="injection_detection"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  label="数据泄露防护"
                  name="data_leakage_protection"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  label="有害内容过滤"
                  name="harmful_content_filter"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
              <Col xs={24} md={12}>
                <Form.Item
                  label="PII 脱敏"
                  name="pii_redaction"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
            </Row>
            <Form.Item>
              <Button type="primary" htmlType="submit">
                保存安全配置
              </Button>
            </Form.Item>
          </Form>

          <Divider orientation="left">沙箱配置</Divider>

          {sandboxStatus && (
            <Row gutter={24} style={{ marginBottom: 16 }}>
              <Col xs={12} md={6}>
                <Text type="secondary">状态：</Text>
                <Tag color={sandboxStatus.status === 'running' ? 'green' : 'red'}>
                  {sandboxStatus.status}
                </Tag>
              </Col>
              <Col xs={12} md={6}>
                <Text type="secondary">后端：</Text>
                <Tag>{sandboxStatus.backend}</Tag>
              </Col>
              <Col xs={12} md={6}>
                <Text type="secondary">运行容器：</Text>
                <strong>{sandboxStatus.containers_running || 0}</strong>
              </Col>
              <Col xs={12} md={6}>
                <Button
                  size="small"
                  icon={<PlayCircleOutlined />}
                  onClick={handleTestSandbox}
                  loading={testingSandbox}
                >
                  测试沙箱
                </Button>
              </Col>
            </Row>
          )}

          <Form form={sandboxForm} layout="vertical" onFinish={handleSaveSandbox}>
            <Row gutter={24}>
              <Col xs={12} md={6}>
                <Form.Item
                  label="启用沙箱"
                  name="enabled"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item label="后端" name="backend">
                  <Select
                    options={[
                      { value: 'docker', label: 'Docker' },
                      { value: 'local', label: '本地' },
                    ]}
                  />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item label="CPU 限制 (核)" name="cpu_limit">
                  <InputNumber step={0.5} min={0.1} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item label="内存限制 (MB)" name="memory_limit_mb">
                  <InputNumber min={64} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item label="超时时间 (秒)" name="timeout_seconds">
                  <InputNumber min={10} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item
                  label="网络访问"
                  name="network_enabled"
                  valuePropName="checked"
                >
                  <Switch />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item>
              <Button type="primary" htmlType="submit">
                保存沙箱配置
              </Button>
            </Form.Item>
          </Form>
        </Card>
      ),
    },
    {
      key: 'workflow',
      label: (
        <Space>
          <SettingOutlined /> 工作流
        </Space>
      ),
      children: (
        <Card>
          <Form form={workflowForm} layout="vertical">
            <Title level={5}>HITL 人工检查点</Title>
            <Row gutter={24}>
              {[
                { key: 'h1', label: 'H1 需求评审' },
                { key: 'h2', label: 'H2 任务拆解确认' },
                { key: 'h3', label: 'H3 测试用例评审' },
                { key: 'h4', label: 'H4 最终检查' },
              ].map((item) => (
                <Col xs={12} md={6} key={item.key}>
                  <Form.Item
                    label={item.label}
                    name={item.key}
                    valuePropName="checked"
                    initialValue={true}
                  >
                    <Switch />
                  </Form.Item>
                </Col>
              ))}
            </Row>

            <Divider />

            <Row gutter={24}>
              <Col xs={12} md={6}>
                <Form.Item
                  label="跳过开发阶段"
                  name="skip_development"
                  valuePropName="checked"
                  initialValue={false}
                >
                  <Switch />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item
                  label="最大修复迭代"
                  name="max_iterations"
                  initialValue={3}
                >
                  <InputNumber min={1} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
              <Col xs={12} md={6}>
                <Form.Item
                  label="推送阈值"
                  name="push_threshold"
                  initialValue={0.9}
                >
                  <InputNumber step={0.1} min={0} max={1} style={{ width: '100%' }} />
                </Form.Item>
              </Col>
            </Row>

            <Form.Item>
              <Button type="primary" onClick={() => message.success('工作流配置已保存')}>
                保存配置
              </Button>
            </Form.Item>
          </Form>
        </Card>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">系统设置</div>
          <div className="page-desc">平台各项配置集中管理</div>
        </div>
        <Button icon={<SettingOutlined />} onClick={loadAllConfig}>
          刷新配置
        </Button>
      </div>

      {loading ? (
        <div style={{ textAlign: 'center', padding: 60 }}>
          <Spin size="large" />
        </div>
      ) : (
        <Card>
          <Tabs items={tabItems} />
        </Card>
      )}
    </div>
  )
}
