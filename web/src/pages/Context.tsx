import { useEffect, useState } from 'react'
import {
  Row, Col, Card, Table, Button, Space, Input, Tag,
  Upload, Modal, Form, message, Typography, Spin, Empty,
  Progress, Tooltip, Divider, Statistic, Popconfirm,
} from 'antd'
import {
  UploadOutlined,
  PlusOutlined,
  SearchOutlined,
  DatabaseOutlined,
  SyncOutlined,
  FileTextOutlined,
  ReloadOutlined,
  ExperimentOutlined,
  LinkOutlined,
  ApiOutlined,
  BranchesOutlined,
  RocketOutlined,
  InfoCircleOutlined,
  DashboardOutlined,
} from '@ant-design/icons'
import type { UploadProps } from 'antd'
import {
  getDocuments,
  getDocument,
  createDocument,
  deleteDocument,
  uploadDocument,
  searchContext,
  getContextStats,
  getContextConfig,
  reindexContext,
  getQdrantHealth,
  getQdrantCollection,
  getQdrantSources,
  type ContextDoc,
  type ContextStats,
  type RagConfig,
  type SearchResult,
  type QdrantCollectionInfo,
  type QdrantHealth,
  type QdrantSourceGroup,
} from '@/api/context'

const { Text } = Typography

export default function ContextPage() {
  const [loading, setLoading] = useState(false)
  const [docs, setDocs] = useState<ContextDoc[]>([])
  const [docsTotal, setDocsTotal] = useState(0)
  const [stats, setStats] = useState<ContextStats | null>(null)
  const [config, setConfig] = useState<RagConfig | null>(null)
  const [uploadModal, setUploadModal] = useState(false)
  const [detailModal, setDetailModal] = useState(false)
  const [currentDoc, setCurrentDoc] = useState<ContextDoc | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const [form] = Form.useForm()
  const [searchText, setSearchText] = useState('')
  const [searchResults, setSearchResults] = useState<SearchResult[]>([])
  const [searching, setSearching] = useState(false)
  const [reindexing, setReindexing] = useState(false)
  const [page, setPage] = useState(1)

  // Qdrant 相关状态
  const [qdrantHealth, setQdrantHealth] = useState<QdrantHealth | null>(null)
  const [qdrantCollection, setQdrantCollection] = useState<QdrantCollectionInfo | null>(null)
  const [qdrantSources, setQdrantSources] = useState<QdrantSourceGroup[]>([])
  const [qdrantLoading, setQdrantLoading] = useState(false)

  useEffect(() => {
    loadData()
  }, [page])

  const loadData = async () => {
    setLoading(true)
    try {
      const docsPromise = getDocuments({ page, page_size: 10 })
        .then((res: any) => {
          setDocs(res.items || [])
          setDocsTotal(res.total || 0)
        })
        .catch(() => {})
      const statsPromise = getContextStats()
        .then((res) => setStats(res as any))
        .catch(() => {})
      const configPromise = getContextConfig()
        .then((res) => setConfig(res))
        .catch(() => {})
      await Promise.all([docsPromise, statsPromise, configPromise])
    } finally {
      setLoading(false)
    }
    // 同时加载 Qdrant 数据
    loadQdrantData()
  }

  const loadQdrantData = async () => {
    setQdrantLoading(true)
    try {
      const [health, collection, sources] = await Promise.allSettled([
        getQdrantHealth(),
        getQdrantCollection(),
        getQdrantSources(),
      ])
      if (health.status === 'fulfilled') setQdrantHealth(health.value)
      if (collection.status === 'fulfilled') setQdrantCollection(collection.value)
      if (sources.status === 'fulfilled') setQdrantSources(sources.value.groups || [])
    } finally {
      setQdrantLoading(false)
    }
  }

  const openQdrantDashboard = () => {
    const url = qdrantCollection?.dashboard_url || 'http://localhost:6333/dashboard'
    window.open(url, '_blank')
  }

  const openQdrantCollection = () => {
    const baseUrl = qdrantCollection?.dashboard_url || 'http://localhost:6333/dashboard'
    // Qdrant dashboard 中集合的 URL 格式
    const collectionName = qdrantCollection?.name || config?.qdrant_collection || 'context_store'
    window.open(`${baseUrl}#/collections/${collectionName}`, '_blank')
  }

  const handleSearch = async () => {
    if (!searchText.trim()) return
    try {
      setSearching(true)
      const res: any = await searchContext(searchText, { top_k: 5 })
      setSearchResults(res?.results || [])
    } catch (e) {
      message.error('检索失败')
    } finally {
      setSearching(false)
    }
  }

  const handleAddDoc = async (values: any) => {
    try {
      await createDocument(values)
      message.success('文档已添加，正在向量化...')
      setUploadModal(false)
      form.resetFields()
      loadData()
    } catch (e) {
      message.error('添加失败')
    }
  }

  const handleDelete = async (id: string) => {
    try {
      await deleteDocument(id)
      message.success('已删除')
      loadData()
    } catch (e) {
      message.error('删除失败')
    }
  }

  const handleViewDoc = async (id: string) => {
    try {
      setDetailLoading(true)
      const doc = await getDocument(id)
      setCurrentDoc(doc as any)
      setDetailModal(true)
    } catch (e) {
      message.error('获取文档详情失败')
    } finally {
      setDetailLoading(false)
    }
  }

  const handleReindex = async () => {
    try {
      setReindexing(true)
      await reindexContext()
      message.success('重建索引任务已启动')
    } catch (e) {
      message.error('重建索引失败')
    } finally {
      setReindexing(false)
    }
  }

  const uploadProps: UploadProps = {
    customRequest: async ({ file }) => {
      try {
        await uploadDocument(file as File)
        message.success('文件上传成功')
        loadData()
      } catch (e) {
        message.error('上传失败')
      }
    },
    showUploadList: false,
  }

  const docColumns = [
    {
      title: '文档标题',
      dataIndex: 'title',
      key: 'title',
      render: (t: string) => (
        <Space>
          <FileTextOutlined />
          {t}
        </Space>
      ),
    },
    {
      title: '来源',
      dataIndex: 'source',
      key: 'source',
      width: 120,
      render: (s: string) => <Tag>{s}</Tag>,
    },
    {
      title: 'Chunk 数',
      dataIndex: 'chunk_count',
      key: 'chunk_count',
      width: 100,
      render: (v: number) => v || 0,
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => {
        const colors: Record<string, string> = {
          completed: 'green',
          processing: 'blue',
          pending: 'gold',
          failed: 'red',
        }
        return <Tag color={colors[s]}>{s}</Tag>
      },
    },
    {
      title: '创建时间',
      dataIndex: 'created_at',
      key: 'time',
      width: 160,
    },
    {
      title: '操作',
      key: 'action',
      width: 120,
      render: (_: any, record: any) => (
        <Space>
          <Button type="link" size="small" onClick={() => handleViewDoc(record.id)}>
            查看
          </Button>
          <Popconfirm
            title="确认删除该文档？"
            description="删除后对应的向量数据也会被清除"
            onConfirm={() => handleDelete(record.id)}
            okText="确认删除"
            okButtonProps={{ danger: true }}
          >
            <Button type="link" size="small" danger>删除</Button>
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">知识库 / RAG 管理</div>
          <div className="page-desc">
            文档管理、向量化、检索效果测试
            {qdrantHealth?.connected && (
              <Tag color="green" style={{ marginLeft: 8 }}>
                Qdrant 已连接 ({qdrantCollection?.vectors_count?.toLocaleString()} vectors)
              </Tag>
            )}
          </div>
        </div>
        <Space>
          <Button icon={<DashboardOutlined />} onClick={openQdrantDashboard}>
            打开 Qdrant Dashboard
          </Button>
          {qdrantHealth?.mode === 'local' && (
            <Tooltip title="当前为嵌入式（本地文件）模式，该实例本身没有 Web Dashboard。此按钮指向你本机 6333 端口独立运行的 Qdrant 服务；如需让平台直连该服务，请在「系统管理 → 数据库」中将 Qdrant 模式切为 remote 并填写 http://localhost:6333">
              <Button icon={<InfoCircleOutlined />}>
                本地模式
              </Button>
            </Tooltip>
          )}
          <Button icon={<ReloadOutlined />} onClick={loadData}>
            刷新
          </Button>
        </Space>
      </div>

      {/* 统计卡片 */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={6}>
          <Card
            hoverable
            onClick={() => {
              const el = document.getElementById('qdrant-detail-card')
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
            }}
            style={{ cursor: 'pointer' }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <DatabaseOutlined style={{ fontSize: 28, color: '#13c2c2' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>
                  {(stats as any)?.qdrant_vectors_count ?? stats?.total_chunks ?? 0}
                </div>
                <div style={{ color: '#888', fontSize: 12 }}>Vector 向量数 ↓</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card
            hoverable
            onClick={() => {
              const el = document.getElementById('doc-list-card')
              if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' })
            }}
            style={{ cursor: 'pointer' }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <FileTextOutlined style={{ fontSize: 28, color: '#722ed1' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>
                  {(stats as any)?.total_documents ?? stats?.total_docs ?? 0}
                </div>
                <div style={{ color: '#888', fontSize: 12 }}>文档总数 ↓</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <SearchOutlined style={{ fontSize: 28, color: '#fa8c16' }} />
              <div>
                <div style={{ fontSize: 18, fontWeight: 700, lineHeight: 1.4 }}>
                  {config?.embedding_model || '-'}
                  {(config as any)?.embedding_is_mock && (
                    <Tag color="orange" style={{ marginLeft: 6, fontSize: 10 }}>Mock</Tag>
                  )}
                </div>
                <div style={{ color: '#888', fontSize: 12 }}>Embedding 模型</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card
            hoverable={qdrantHealth?.mode === 'remote'}
            onClick={qdrantHealth?.mode === 'remote' ? openQdrantDashboard : undefined}
            style={{ cursor: qdrantHealth?.mode === 'remote' ? 'pointer' : 'default' }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <ExperimentOutlined
                style={{
                  fontSize: 28,
                  color: qdrantHealth?.connected ? '#52c41a' : '#ff4d4f',
                }}
              />
              <div>
                <div style={{ fontSize: 20, fontWeight: 700, display: 'flex', alignItems: 'center', gap: 6 }}>
                  Qdrant
                  <Tag color={qdrantHealth?.connected ? 'green' : 'red'} style={{ fontSize: 10 }}>
                    {qdrantHealth?.connected ? '已连接' : '未连接'}
                  </Tag>
                </div>
                <div style={{ color: '#888', fontSize: 12 }}>
                  {qdrantHealth?.mode === 'local' ? '本地模式' : '远程模式'}
                  {qdrantHealth?.mode === 'remote' && (
                    <span style={{ color: '#13c2c2', marginLeft: 4 }}>→ 打开 Dashboard</span>
                  )}
                </div>
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      {/* 主体内容 */}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={16}>
          <Card
            id="doc-list-card"
            title="文档列表"
            extra={
              <Space>
                <Upload {...uploadProps}>
                  <Button icon={<UploadOutlined />}>上传文件</Button>
                </Upload>
                <Button type="primary" icon={<PlusOutlined />} onClick={() => setUploadModal(true)}>
                  手动添加
                </Button>
                <Button icon={<SyncOutlined />} onClick={handleReindex} loading={reindexing}>
                  重建索引
                </Button>
              </Space>
            }
          >
            {loading ? (
              <div style={{ textAlign: 'center', padding: 40 }}>
                <Spin />
              </div>
            ) : docs.length === 0 ? (
              <Empty description="暂无文档，上传或手动添加第一篇文档吧" />
            ) : (
              <Table
                dataSource={docs}
                columns={docColumns}
                rowKey="id"
                pagination={{
                  current: page,
                  pageSize: 10,
                  total: docsTotal,
                  onChange: (p) => setPage(p),
                }}
                size="small"
              />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={8}>
          <Card title="检索测试">
            <Space.Compact style={{ width: '100%', marginBottom: 16 }}>
              <Input
                placeholder="输入检索查询..."
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
                onPressEnter={handleSearch}
              />
              <Button
                type="primary"
                icon={<SearchOutlined />}
                onClick={handleSearch}
                loading={searching}
              >
                检索
              </Button>
            </Space.Compact>

            {searchResults.length > 0 && (
              <div>
                {searchResults.map((r, i) => (
                  <div
                    key={i}
                    style={{ padding: '12px 0', borderBottom: '1px solid #f0f0f0' }}
                  >
                    <div style={{ fontWeight: 500, marginBottom: 4 }}>{r.title}</div>
                    <div style={{ fontSize: 12, color: '#666', marginBottom: 4 }}>
                      {r.content}
                    </div>
                    <Space size={8}>
                      <Tag color="blue">相似度: {(r.score * 100).toFixed(1)}%</Tag>
                      <Tag style={{ fontSize: 11 }}>{r.source}</Tag>
                    </Space>
                  </div>
                ))}
              </div>
            )}

            {searchText && searchResults.length === 0 && !searching && (
              <div style={{ textAlign: 'center', color: '#999', padding: 20 }}>
                暂无结果
              </div>
            )}
          </Card>

          {/* Qdrant 集合详情 */}
          <Card
            id="qdrant-detail-card"
            title={
              <Space>
                <DatabaseOutlined style={{ color: '#13c2c2' }} />
                Qdrant 向量库
              </Space>
            }
            style={{ marginTop: 16 }}
            size="small"
            extra={
              <Space>
                <Button
                  type="link"
                  size="small"
                  icon={<ReloadOutlined />}
                  onClick={loadQdrantData}
                  loading={qdrantLoading}
                >
                  刷新
                </Button>
                {qdrantCollection?.mode === 'remote' && (
                  <Button
                    type="link"
                    size="small"
                    icon={<DashboardOutlined />}
                    onClick={openQdrantDashboard}
                  >
                    控制台
                  </Button>
                )}
              </Space>
            }
          >
            {qdrantLoading ? (
              <div style={{ textAlign: 'center', padding: 20 }}>
                <Spin size="small" />
              </div>
            ) : qdrantCollection ? (
              <div style={{ fontSize: 12, lineHeight: 2.2 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>集合名称</span>
                  {qdrantCollection.mode === 'remote' ? (
                    <Tooltip title="点击在 Qdrant Dashboard 中查看">
                      <a onClick={openQdrantCollection} style={{ fontWeight: 500 }}>
                        {qdrantCollection.name} <LinkOutlined style={{ fontSize: 10 }} />
                      </a>
                    </Tooltip>
                  ) : (
                    <strong>{qdrantCollection.name}</strong>
                  )}
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>向量数量</span>
                  <strong>{qdrantCollection.vectors_count.toLocaleString()}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>向量维度</span>
                  <strong>{qdrantCollection.dimension}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>距离函数</span>
                  <Tag color="blue">{qdrantCollection.distance}</Tag>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>运行模式</span>
                  <Tag color={qdrantCollection.mode === 'local' ? 'default' : 'purple'}>
                    {qdrantCollection.mode === 'local' ? '本地' : '远程'}
                  </Tag>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>状态</span>
                  <Tag color="green">{qdrantCollection.status}</Tag>
                </div>
                {qdrantCollection.mode === 'local' && qdrantCollection.path && (
                  <div>
                    <Divider style={{ margin: '8px 0' }} />
                    <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                      <span style={{ color: '#888' }}>本地存储路径</span>
                      <Tooltip title={qdrantCollection.path}>
                        <Text code style={{ fontSize: 11, maxWidth: 180, overflow: 'hidden', textOverflow: 'ellipsis', display: 'inline-block', verticalAlign: 'middle' }}>
                          {qdrantCollection.path}
                        </Text>
                      </Tooltip>
                    </div>
                    <div style={{ color: '#999', fontSize: 11, marginTop: 4, fontStyle: 'italic' }}>
                      本地模式无 Web Dashboard，数据存储在本地文件中
                    </div>
                    <div style={{ color: '#52c41a', fontSize: 11, marginTop: 2 }}>
                      ✓ 数据已验证：{qdrantCollection.vectors_count} 条向量真实存在于 Qdrant
                    </div>
                  </div>
                )}
                {qdrantCollection.mode === 'remote' && qdrantCollection.url && (
                  <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                    <span style={{ color: '#888' }}>服务地址</span>
                    <Text code style={{ fontSize: 11 }}>{qdrantCollection.url}</Text>
                  </div>
                )}
              </div>
            ) : (
              <Empty description="未连接" image={null} />
            )}
          </Card>

          {/* 来源分布 */}
          {qdrantSources.length > 0 && (
            <Card
              title={
                <Space>
                  <BranchesOutlined style={{ color: '#722ed1' }} />
                  来源分布
                </Space>
              }
              style={{ marginTop: 16 }}
              size="small"
            >
              <div style={{ fontSize: 12 }}>
                {qdrantSources.map((g) => {
                  const total = qdrantSources.reduce((s, x) => s + x.count, 0)
                  const pct = total > 0 ? (g.count / total) * 100 : 0
                  const colorMap: Record<string, string> = {
                    confluence: '#13c2c2',
                    jira: '#fa8c16',
                    manual: '#722ed1',
                    workflow: '#eb2f96',
                    code: '#52c41a',
                    wiki: '#1890ff',
                  }
                  return (
                    <div key={g.source} style={{ marginBottom: 10 }}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
                        <Tag color={colorMap[g.source] || 'default'} style={{ margin: 0 }}>
                          {g.source}
                        </Tag>
                        <span style={{ color: '#666' }}>
                          {g.count} 个 ({pct.toFixed(1)}%)
                        </span>
                      </div>
                      <Progress
                        percent={pct}
                        showInfo={false}
                        size="small"
                        strokeColor={colorMap[g.source] || '#13c2c2'}
                      />
                    </div>
                  )
                })}
              </div>
            </Card>
          )}

          {/* RAG 配置 */}
          <Card
            title={
              <Space>
                <ApiOutlined style={{ color: '#fa8c16' }} />
                RAG 配置
              </Space>
            }
            style={{ marginTop: 16 }}
            size="small"
          >
            {config ? (
              <div style={{ fontSize: 12, color: '#666', lineHeight: 2.2 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Chunk Size</span>
                  <strong>{config.chunk_size}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Chunk Overlap</span>
                  <strong>{config.chunk_overlap}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Top-K</span>
                  <strong>{(config as any).default_top_k ?? config.top_k}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Score Threshold</span>
                  <strong>{(config as any).default_score_threshold ?? config.score_threshold}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Embedding 模型</span>
                  <strong>{config.embedding_model}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>Embedding 维度</span>
                  <strong>{(config as any).embedding_dimension || '-'}</strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <span style={{ color: '#888' }}>向量数据库</span>
                  <strong>{config.vector_db}</strong>
                </div>
              </div>
            ) : (
              <Empty description="加载中..." image={null} />
            )}
          </Card>
        </Col>
      </Row>

      <Modal
        title="手动添加文档"
        open={uploadModal}
        onCancel={() => setUploadModal(false)}
        footer={null}
      >
        <Form form={form} layout="vertical" onFinish={handleAddDoc}>
          <Form.Item label="标题" name="title" rules={[{ required: true, message: '请输入标题' }]}>
            <Input placeholder="文档标题" />
          </Form.Item>
          <Form.Item label="内容" name="content" rules={[{ required: true, message: '请输入内容' }]}>
            <Input.TextArea rows={6} placeholder="文档内容..." />
          </Form.Item>
          <Form.Item label="来源" name="source" initialValue="manual">
            <Input />
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" htmlType="submit">
                添加并向量化
              </Button>
              <Button onClick={() => setUploadModal(false)}>取消</Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>

      {/* 文档详情弹窗 */}
      <Modal
        title={
          <Space>
            <FileTextOutlined />
            {currentDoc?.title || '文档详情'}
          </Space>
        }
        open={detailModal}
        onCancel={() => setDetailModal(false)}
        footer={null}
        width={720}
      >
        {detailLoading ? (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin />
          </div>
        ) : currentDoc ? (
          <div>
            <div style={{ marginBottom: 16 }}>
              <Space wrap>
                <Tag color="blue">来源: {currentDoc.source}</Tag>
                <Tag color="green">状态: {currentDoc.status}</Tag>
                <Tag>Chunk 数: {currentDoc.chunk_count || 0}</Tag>
                {currentDoc.created_at && (
                  <Tag color="default">创建: {currentDoc.created_at}</Tag>
                )}
                {currentDoc.url && (
                  <Tag color="purple">
                    <a href={currentDoc.url} target="_blank" rel="noreferrer">
                      原始链接 <LinkOutlined />
                    </a>
                  </Tag>
                )}
              </Space>
            </div>
            <Divider style={{ margin: '8px 0 16px' }} />
            <div>
              <Text type="secondary" style={{ fontSize: 12, marginBottom: 8, display: 'block' }}>
                文档内容
              </Text>
              <div
                style={{
                  padding: 16,
                  background: '#fafafa',
                  borderRadius: 4,
                  maxHeight: 400,
                  overflow: 'auto',
                  whiteSpace: 'pre-wrap',
                  wordBreak: 'break-word',
                  fontSize: 13,
                  lineHeight: 1.8,
                }}
              >
                {(currentDoc as any).content || '（无内容）'}
              </div>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  )
}
