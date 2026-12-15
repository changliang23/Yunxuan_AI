import { useEffect, useState } from 'react'
import { Row, Col, Card, Tag, Space, Input, Select, Button, Modal, Descriptions, Typography, message, Empty } from 'antd'
import {
  SearchOutlined,
  PlayCircleOutlined,
  SafetyOutlined,
  ThunderboltOutlined,
  SettingOutlined,
} from '@ant-design/icons'
import request from '@/api/request'
import { listTools, getToolCategories, testTool } from '@/api/tools'

const { Title } = Typography

const permissionColors: Record<string, string> = {
  READ: 'green',
  WRITE: 'blue',
  HIGH_RISK: 'orange',
  SYSTEM: 'red',
}

export default function ToolsPage() {
  const [tools, setTools] = useState<any[]>([])
  const [categories, setCategories] = useState<any>({})
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [categoryFilter, setCategoryFilter] = useState<string>('')
  const [permissionFilter, setPermissionFilter] = useState<string>('')
  const [detailTool, setDetailTool] = useState<any>(null)
  const [detailOpen, setDetailOpen] = useState(false)
  const [pipelineOpen, setPipelineOpen] = useState(false)
  const [pipelineData, setPipelineData] = useState<any>(null)

  useEffect(() => {
    loadData()
  }, [])

  const loadData = async () => {
    try {
      setLoading(true)
      const [t, c]: any[] = await Promise.all([listTools(), getToolCategories()])
      setTools(t.tools || [])
      setCategories(c || {})
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '工具列表加载失败')
    } finally {
      setLoading(false)
    }
  }

  const displayTools = tools

  const filteredTools = displayTools.filter((t) => {
    if (keyword && !t.name.includes(keyword) && !t.description.includes(keyword)) return false
    if (categoryFilter && t.category !== categoryFilter) return false
    if (permissionFilter && t.permission !== permissionFilter) return false
    return true
  })

  const handleViewDetail = (tool: any) => {
    setDetailTool(tool)
    setDetailOpen(true)
  }

  const openPipeline = async () => {
    try {
      const data: any = await request.get('/tools/pipeline/status')
      setPipelineData(data)
    } catch (e) {
      setPipelineData({ layers: [], pre_hooks: [], post_hooks: [], tool_count: 0 })
    }
    setPipelineOpen(true)
  }

  const handleTest = async (toolName: string) => {
    try {
      const r: any = await testTool(toolName)
      if (r.testable === false) {
        message.info(`${toolName}：${r.message || '不支持连通性测试'}`)
      } else if (r.connected) {
        message.success(`${toolName} 连通正常`)
      } else {
        message.warning(`${toolName} 连通失败`)
      }
    } catch (e: any) {
      message.error(e?.response?.data?.detail || '测试失败')
    }
  }

  const categoryList = Object.keys(categories?.categories || {})

  return (
    <div>
      <div className="page-header">
        <div className="page-title">工具平面</div>
        <div className="page-desc">6 层执行管道的工具注册表，共 {filteredTools.length} 个工具</div>
      </div>

      <Card style={{ marginBottom: 16 }} size="small">
        <Space wrap>
          <Input
            prefix={<SearchOutlined />}
            placeholder="搜索工具..."
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
            style={{ width: 240 }}
          />
          <Select
            placeholder="分类"
            value={categoryFilter || undefined}
            onChange={setCategoryFilter}
            allowClear
            style={{ width: 150 }}
            options={categoryList.map((c) => ({ label: c, value: c }))}
          />
          <Select
            placeholder="权限级别"
            value={permissionFilter || undefined}
            onChange={setPermissionFilter}
            allowClear
            style={{ width: 150 }}
            options={[
              { label: 'READ', value: 'READ' },
              { label: 'WRITE', value: 'WRITE' },
              { label: 'HIGH_RISK', value: 'HIGH_RISK' },
              { label: 'SYSTEM', value: 'SYSTEM' },
            ]}
          />
          <Button icon={<SettingOutlined />} onClick={openPipeline}>6 层管道设置</Button>
        </Space>
      </Card>

      <Row gutter={[16, 16]}>
        {filteredTools.length === 0 && (
          <Col span={24}>
            <Empty description="暂无已注册工具" />
          </Col>
        )}
        {filteredTools.map((tool) => (
          <Col xs={24} sm={12} lg={8} xl={6} key={tool.name}>
            <Card
              size="small"
              hoverable
              actions={[
                <Button type="link" size="small" icon={<PlayCircleOutlined />} key="run" onClick={() => handleTest(tool.name)}>测试</Button>,
                <Button type="link" size="small" key="detail" onClick={() => handleViewDetail(tool)}>详情</Button>,
              ]}
            >
              <Card.Meta
                title={
                  <Space size={8}>
                    <code style={{ fontSize: 13 }}>{tool.name}</code>
                  </Space>
                }
                description={
                  <div>
                    <div style={{ marginBottom: 8 }}>{tool.description}</div>
                    <Space>
                      <Tag color={permissionColors[tool.permission] || 'default'}>
                        {tool.permission}
                      </Tag>
                      <Tag style={{ fontSize: 11 }}>{tool.category}</Tag>
                    </Space>
                  </div>
                }
              />
            </Card>
          </Col>
        ))}
      </Row>

      <Modal
        title={detailTool?.name}
        open={detailOpen}
        onCancel={() => setDetailOpen(false)}
        footer={null}
        width={700}
      >
        {detailTool && (
          <div>
            <Descriptions column={2} size="small" bordered>
              <Descriptions.Item label="工具名称" span={2}>
                <code>{detailTool.name}</code>
              </Descriptions.Item>
              <Descriptions.Item label="描述" span={2}>
                {detailTool.description}
              </Descriptions.Item>
              <Descriptions.Item label="权限级别">
                <Tag color={permissionColors[detailTool.permission]}>{detailTool.permission}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="分类">{detailTool.category}</Descriptions.Item>
              <Descriptions.Item label="输入 Schema" span={2}>
                <pre style={{ fontSize: 12, background: '#f5f5f5', padding: 8, borderRadius: 4, margin: 0 }}>
{JSON.stringify(detailTool.input_schema || { type: 'object', properties: {} }, null, 2)}
                </pre>
              </Descriptions.Item>
            </Descriptions>

            <div style={{ marginTop: 16 }}>
              <Space>
                <Button type="primary" icon={<PlayCircleOutlined />} onClick={() => handleTest(detailTool.name)}>
                  连通测试
                </Button>
                <Button icon={<SafetyOutlined />} onClick={() => message.info(`权限级别：${detailTool.permission}（${detailTool.permission === 'READ' ? '自动放行' : 'WRITE/HIGH_RISK 需审批'}）`)}>
                  权限策略
                </Button>
                <Button icon={<ThunderboltOutlined />} onClick={openPipeline}>
                  6 层管道配置
                </Button>
              </Space>
            </div>
          </div>
        )}
      </Modal>

      {/* 6 层管道状态弹窗 */}
      <Modal
        title="工具执行管道（6 层 + Hooks）"
        open={pipelineOpen}
        onCancel={() => setPipelineOpen(false)}
        footer={<Button onClick={() => setPipelineOpen(false)}>关闭</Button>}
        width={640}
      >
        {pipelineData && (
          <>
            <Descriptions column={1} size="small" style={{ marginBottom: 16 }}>
              <Descriptions.Item label="已注册工具数">{pipelineData.tool_count}</Descriptions.Item>
              <Descriptions.Item label="Pre Hooks">{(pipelineData.pre_hooks || []).join(', ') || '（无）'}</Descriptions.Item>
              <Descriptions.Item label="Post Hooks">{(pipelineData.post_hooks || []).join(', ') || '（无）'}</Descriptions.Item>
            </Descriptions>
            <Row gutter={[8, 8]}>
              {(pipelineData.layers || []).map((l: any) => (
                <Col span={24} key={l.n}>
                  <Card size="small">
                    <Space>
                      <Tag color="blue">L{l.n}</Tag>
                      <strong>{l.name}</strong>
                      <span style={{ color: '#888' }}>{l.impl}</span>
                    </Space>
                  </Card>
                </Col>
              ))}
            </Row>
          </>
        )}
      </Modal>
    </div>
  )
}
