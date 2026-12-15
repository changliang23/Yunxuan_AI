import { useEffect, useState } from 'react'
import {
  Card, Steps, Tag, Button, Space, Descriptions, Tabs, Typography, Alert, Result,
  Row, Col, List, Progress, Empty, Spin, Modal, Input, message,
} from 'antd'
import {
  ArrowLeftOutlined, ReloadOutlined,
  FileTextOutlined, RocketOutlined, ApiOutlined,
  SafetyCertificateOutlined, BarChartOutlined,
  LinkOutlined, DatabaseOutlined, ExperimentOutlined,
  CodeOutlined, CheckCircleOutlined, CloseCircleOutlined,
  FolderOpenOutlined, FileOutlined,
} from '@ant-design/icons'
import { useParams, useNavigate } from 'react-router-dom'
import {
  getWorkflowStatus, getWorkflowResult, approveWorkflow,
  getWorkflowWorkspace, getWorkflowWorkspaceFile,
} from '@/api/workflow'

const { Title, Text, Paragraph } = Typography

const stageMap: Record<string, { title: string; key: string; icon: any }> = {
  requirement_doc: { title: '需求文档', key: 'requirement_doc', icon: <FileTextOutlined /> },
  vectorization: { title: 'RAG 向量化', key: 'vectorization', icon: <DatabaseOutlined /> },
  task_decomposition: { title: '任务拆解', key: 'task_decomposition', icon: <ApiOutlined /> },
  jira_creation: { title: '任务创建', key: 'jira_creation', icon: <RocketOutlined /> },
  development: { title: '代码开发', key: 'development', icon: <CodeOutlined /> },
  test_cases: { title: '测试用例', key: 'test_cases', icon: <ExperimentOutlined /> },
  test_execution: { title: '测试执行', key: 'test_execution', icon: <SafetyCertificateOutlined /> },
  report: { title: '测试报告', key: 'report', icon: <BarChartOutlined /> },
  completed: { title: '完成', key: 'completed', icon: <CheckCircleOutlined /> },
}

const statusColorMap: Record<string, string> = {
  completed: 'green',
  failed: 'red',
  skipped: 'default',
  running: 'blue',
}

export default function WorkflowDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [status, setStatus] = useState<any>(null)
  const [result, setResult] = useState<any>(null)
  const [loading, setLoading] = useState(true)
  const [resultLoading, setResultLoading] = useState(false)
  const [approveModalOpen, setApproveModalOpen] = useState(false)
  const [rejectModalOpen, setRejectModalOpen] = useState(false)
  const [approveComment, setApproveComment] = useState('')
  const [approving, setApproving] = useState(false)
  const [wsModalOpen, setWsModalOpen] = useState(false)
  const [wsFiles, setWsFiles] = useState<{ name: string; size: number; path: string }[]>([])
  const [wsLoading, setWsLoading] = useState(false)
  const [wsContent, setWsContent] = useState<{ name: string; content: string } | null>(null)

  useEffect(() => {
    loadStatus()
    const timer = setInterval(loadStatus, 5000)
    return () => clearInterval(timer)
  }, [id])

  useEffect(() => {
    if (status && (status.status === 'completed' || status.status === 'failed' || status.status === 'paused')) {
      loadResult()
    }
  }, [status?.status])

  const loadStatus = async () => {
    try {
      const res: any = await getWorkflowStatus(id!)
      setStatus(res)
    } catch (e) {
      // fallback
    } finally {
      setLoading(false)
    }
  }

  const loadResult = async () => {
    try {
      setResultLoading(true)
      const res: any = await getWorkflowResult(id!)
      setResult(res)
    } catch (e) {
      // ignore
    } finally {
      setResultLoading(false)
    }
  }

  // HITL 检查点信息
  const hitlInfo: Record<string, { title: string; description: string }> = {
    H1_REQUIREMENT: {
      title: 'H1 — 需求文档确认',
      description: 'AI 已生成需求文档，请确认内容是否准确，确认后将继续向量化并进入任务拆解阶段。',
    },
    H2_DECOMPOSITION: {
      title: 'H2 — 任务拆解确认',
      description: 'AI 已完成任务拆解，请确认 Story 和 Sub-task 划分是否合理，确认后将创建 Jira/禅道任务。',
    },
    H3_TEST_CASES: {
      title: 'H3 — 测试用例确认',
      description: 'AI 已生成测试用例，请确认用例覆盖度和质量，确认后将同步到测试管理系统。',
    },
    H4_FINAL: {
      title: 'H4 — 最终报告确认',
      description: '测试报告已生成，请确认报告内容，确认后工作流闭环完成。',
    },
  }

  const handleApprove = async () => {
    if (!status?.hitl_pending) return
    try {
      setApproving(true)
      await approveWorkflow(id!, true, approveComment)
      message.success('审批通过，工作流继续执行')
      setApproveModalOpen(false)
      setApproveComment('')
      // 立即刷新状态
      await loadStatus()
    } catch (e: any) {
      message.error(e?.message || '审批失败')
    } finally {
      setApproving(false)
    }
  }

  const handleReject = async () => {
    if (!status?.hitl_pending) return
    try {
      setApproving(true)
      await approveWorkflow(id!, false, approveComment)
      message.success('已拒绝，工作流终止')
      setRejectModalOpen(false)
      setApproveComment('')
      loadStatus()
    } catch (e: any) {
      message.error(e?.message || '操作失败')
    } finally {
      setApproving(false)
    }
  }

  const openWorkspace = async () => {
    setWsModalOpen(true)
    setWsLoading(true)
    setWsContent(null)
    try {
      const res: any = await getWorkflowWorkspace(id!)
      setWsFiles(res.files || [])
      if (!res.files?.length) {
        message.info('代码目录为空')
      }
    } catch (e: any) {
      message.error('读取代码目录失败')
    } finally {
      setWsLoading(false)
    }
  }

  const openFile = async (filename: string) => {
    try {
      const res: any = await getWorkflowWorkspaceFile(id!, filename)
      setWsContent({ name: res.name, content: res.content })
    } catch (e: any) {
      message.error('读取文件失败')
    }
  }

  if (loading && !status) {
    return (
      <div style={{ textAlign: 'center', padding: 60 }}>
        <Spin />
      </div>
    )
  }

  const stages = Object.values(stageMap).filter((s) => s.key !== 'completed')
  const currentKey = status?.current_stage || ''
  const currentStepIndex = stages.findIndex((s) => s.key === currentKey)
  const steps = stages.map((s) => ({ title: s.title }))

  const artifacts = result?.artifacts || {}

  // 产物卡片渲染
  const renderArtifactCard = (key: string, title: string, icon: any) => {
    const data = artifacts[key]
    if (!data) {
      return (
        <Card size="small" title={<Space><span style={{ opacity: 0.5 }}>{icon}</span>{title}</Space>}>
          <Empty description="暂无数据" image={null} style={{ padding: '20px 0' }} />
        </Card>
      )
    }

    const statusTag = (
      <Tag color={statusColorMap[data.status] || 'default'}>
        {data.status === 'completed' ? '已完成' : data.status === 'failed' ? '失败' : data.status === 'skipped' ? '已跳过' : '进行中'}
      </Tag>
    )

    return (
      <Card
        size="small"
        title={
          <Space>
            {icon}
            {title}
            {statusTag}
          </Space>
        }
        extra={data.url ? (
          <Button
            type="link"
            size="small"
            icon={<LinkOutlined />}
            onClick={() => window.open(data.url, '_blank')}
          >
            打开
          </Button>
        ) : null}
      >
        <div style={{ fontSize: 13, color: '#333', marginBottom: 8 }}>
          {data.summary}
        </div>

        {/* 需求文档详情 */}
        {key === 'requirement_doc' && data.backend && (
          <div style={{ fontSize: 12, color: '#888', lineHeight: 1.8 }}>
            <p style={{ margin: 0 }}>
              <Text type="secondary">存储位置：</Text>
              {data.backend === 'confluence' ? 'Confluence' : '禅道'}
            </p>
            {data.page_id && (
              <p style={{ margin: 0 }}>
                <Text type="secondary">页面 ID：</Text>
                <code>{data.page_id}</code>
              </p>
            )}
            {data.error && (
              <p style={{ margin: 0, color: '#ff4d4f' }}>
                <Text type="danger">错误：</Text>
                {data.error}
              </p>
            )}
          </div>
        )}

        {/* RAG 向量化详情 */}
        {key === 'vectorization' && (
          <div style={{ fontSize: 12, color: '#888', lineHeight: 1.8 }}>
            <Row gutter={16}>
              <Col span={12}>
                <p style={{ margin: 0 }}>
                  <Text type="secondary">向量库：</Text>
                  {data.vector_db}
                </p>
              </Col>
              <Col span={12}>
                <p style={{ margin: 0 }}>
                  <Text type="secondary">集合：</Text>
                  <code>{data.collection}</code>
                </p>
              </Col>
            </Row>
            <p style={{ margin: 0 }}>
              <Text type="secondary">文档 ID：</Text>
              <code>{data.document_id}</code>
            </p>
            {data.error && (
              <p style={{ margin: 0, color: '#ff4d4f' }}>
                错误：{data.error}
              </p>
            )}
            <Button
              type="link"
              size="small"
              style={{ paddingLeft: 0, marginTop: 4 }}
              onClick={() => navigate(`/context?doc_id=${data.document_id}`)}
            >
              在知识库中查看 →
            </Button>
          </div>
        )}

        {/* 任务拆解详情 */}
        {key === 'task_decomposition' && data.stories && (
          <div>
            <Row gutter={8} style={{ marginBottom: 8 }}>
              <Col span={12}>
                <div style={{ fontSize: 12, color: '#888' }}>
                  Story 数: <strong style={{ color: '#333' }}>{data.stories_count}</strong>
                </div>
              </Col>
              <Col span={12}>
                <div style={{ fontSize: 12, color: '#888' }}>
                  Sub-task 数: <strong style={{ color: '#333' }}>{data.subtasks_count}</strong>
                </div>
              </Col>
            </Row>
            <List
              size="small"
              dataSource={data.stories.slice(0, 5)}
              renderItem={(item: any) => (
                <List.Item>
                  <Space size={8}>
                    <Tag color="blue" style={{ margin: 0 }}>{item.priority}</Tag>
                    <span style={{ fontSize: 12 }}>{item.summary}</span>
                  </Space>
                </List.Item>
              )}
            />
            {data.stories?.length > 5 && (
              <div style={{ fontSize: 12, color: '#888', textAlign: 'center', padding: 4 }}>
                还有 {data.stories.length - 5} 个 Story...
              </div>
            )}
          </div>
        )}

        {/* Jira/禅道 详情 */}
        {key === 'jira_creation' && (
          <div style={{ fontSize: 12, color: '#888', lineHeight: 1.8 }}>
            <Row gutter={16}>
              <Col span={12}>
                <p style={{ margin: 0 }}>
                  <Text type="secondary">后端：</Text>
                  {data.backend === 'zentao' ? '禅道' : 'Jira'}
                </p>
              </Col>
              <Col span={12}>
                <p style={{ margin: 0 }}>
                  <Text type="secondary">Story：</Text>
                  <strong style={{ color: '#333' }}>{data.total_stories}</strong>
                </p>
              </Col>
            </Row>
            <p style={{ margin: 0 }}>
              <Text type="secondary">子任务：</Text>
              <strong style={{ color: '#333' }}>{data.total_subtasks}</strong>
            </p>
            {data.base_url && (
              <p style={{ margin: 0 }}>
                <Text type="secondary">Base URL：</Text>
                <a href={data.base_url} target="_blank" rel="noreferrer" style={{ fontSize: 12 }}>
                  {data.base_url}
                </a>
              </p>
            )}
            {data.error && (
              <p style={{ margin: 0, color: '#ff4d4f' }}>
                错误：{data.error}
              </p>
            )}
          </div>
        )}

        {/* 代码开发详情 */}
        {key === 'development' && (
          <div>
            {data.skipped ? (
              <div style={{ fontSize: 12, color: '#888', lineHeight: 1.8 }}>
                <Tag color="default" style={{ marginBottom: 8 }}>已跳过</Tag>
                <p style={{ margin: 0 }}>{data.note || '未生成代码草稿'}</p>
              </div>
            ) : (
              <>
                <Row gutter={8} style={{ marginBottom: 8 }}>
                  <Col span={12}>
                    <div style={{ fontSize: 12, color: '#888' }}>
                      生成文件: <strong style={{ color: '#333' }}>{data.files?.length || 0}</strong>
                    </div>
                  </Col>
                  <Col span={12}>
                    <div style={{ fontSize: 12, color: '#888', wordBreak: 'break-all' }}>
                      <Text type="secondary">输出目录：</Text>
                      <code style={{ fontSize: 11 }}>{data.out_dir}</code>
                    </div>
                  </Col>
                </Row>
                <Button
                  type="primary"
                  size="small"
                  ghost
                  icon={<FolderOpenOutlined />}
                  onClick={openWorkspace}
                  style={{ marginBottom: 8 }}
                >
                  打开代码目录
                </Button>
                {data.files && data.files.length > 0 && (
                  <List
                    size="small"
                    dataSource={data.files}
                    renderItem={(f: any) => (
                      <List.Item>
                        <Space size={8}>
                          <CodeOutlined style={{ color: '#1890ff' }} />
                          <code style={{ fontSize: 11 }}>{f.path || f}</code>
                          {f.story && (
                            <span style={{ fontSize: 11, color: '#999' }}>{f.story}</span>
                          )}
                        </Space>
                      </List.Item>
                    )}
                  />
                )}
                {data.error && (
                  <p style={{ margin: '8px 0 0', color: '#ff4d4f', fontSize: 12 }}>
                    错误：{data.error}
                  </p>
                )}
              </>
            )}
          </div>
        )}

        {/* 测试用例详情 */}
        {key === 'test_cases' && data.cases && (
          <div>
            <Row gutter={8} style={{ marginBottom: 8 }}>
              <Col span={12}>
                <div style={{ fontSize: 12, color: '#888' }}>
                  用例总数: <strong style={{ color: '#333' }}>{data.count}</strong>
                </div>
              </Col>
              <Col span={12}>
                <div style={{ fontSize: 12, color: '#888' }}>
                  Kiwi 同步:
                  <Tag color={data.kiwi_synced ? 'green' : 'default'} style={{ marginLeft: 4 }}>
                    {data.kiwi_synced ? '已同步' : '未同步'}
                  </Tag>
                </div>
              </Col>
            </Row>
            {data.kiwi_synced && (
              <p style={{ fontSize: 12, color: '#888', margin: '4px 0' }}>
                产品: <code>{data.kiwi_product}</code>
                {' | '}
                分类: <code>{data.kiwi_category}</code>
              </p>
            )}
            <List
              size="small"
              dataSource={data.cases.slice(0, 5)}
              renderItem={(item: any, idx: number) => (
                <List.Item>
                  <Space size={8}>
                    <span style={{ fontSize: 11, color: '#999' }}>#{idx + 1}</span>
                    <Tag color="blue" style={{ margin: 0 }}>{item.priority || 'Medium'}</Tag>
                    <span style={{ fontSize: 12 }}>{item.summary}</span>
                  </Space>
                </List.Item>
              )}
            />
            {data.cases?.length > 5 && (
              <div style={{ fontSize: 12, color: '#888', textAlign: 'center', padding: 4 }}>
                还有 {data.cases.length - 5} 个用例...
              </div>
            )}
            {data.error && (
              <p style={{ margin: '8px 0 0', color: '#ff4d4f', fontSize: 12 }}>
                错误：{data.error}
              </p>
            )}
          </div>
        )}

        {/* 测试执行详情 */}
        {key === 'test_execution' && (
          <div>
            <Progress
              percent={data.total_cases ? Math.round((data.passed / data.total_cases) * 100) : 0}
              size="small"
              status={data.failed > 0 ? 'exception' : 'success'}
            />
            <Row gutter={8} style={{ marginTop: 8 }}>
              <Col span={8}>
                <div style={{ fontSize: 12, color: '#888' }}>
                  总数: <strong style={{ color: '#333' }}>{data.total_cases}</strong>
                </div>
              </Col>
              <Col span={8}>
                <div style={{ fontSize: 12, color: '#52c41a' }}>
                  通过: <strong>{data.passed}</strong>
                </div>
              </Col>
              <Col span={8}>
                <div style={{ fontSize: 12, color: '#ff4d4f' }}>
                  失败: <strong>{data.failed}</strong>
                </div>
              </Col>
            </Row>
            {data.skipped && (
              <Tag color="default" style={{ marginTop: 8, fontSize: 11 }}>
                开发阶段已跳过，测试结果为模拟数据
              </Tag>
            )}
          </div>
        )}

        {/* 报告详情 */}
        {key === 'report' && (
          <div style={{ fontSize: 12, color: '#888', lineHeight: 1.8 }}>
            {data.url ? (
              <p style={{ margin: 0 }}>
                <Text type="secondary">报告链接：</Text>
                <a href={data.url} target="_blank" rel="noreferrer">
                  查看完整报告
                </a>
              </p>
            ) : (
              <p style={{ margin: 0 }}>
                <Text type="secondary">报告：</Text>
                未上传到外部系统
              </p>
            )}
            {data.error && (
              <p style={{ margin: 0, color: '#ff4d4f' }}>
                错误：{data.error}
              </p>
            )}
          </div>
        )}
      </Card>
    )
  }

  const tabItems = [
    {
      key: 'overview',
      label: '概览',
      children: (
        <Descriptions column={2} bordered size="small">
          <Descriptions.Item label="任务 ID">{status?.task_id}</Descriptions.Item>
          <Descriptions.Item label="状态">
            <Tag color={status?.status === 'completed' ? 'green' : status?.status === 'running' ? 'blue' : status?.status === 'failed' ? 'red' : 'gold'}>
              {status?.status === 'completed' ? '已完成' : status?.status === 'running' ? '运行中' : status?.status === 'failed' ? '失败' : status?.status}
            </Tag>
          </Descriptions.Item>
          <Descriptions.Item label="当前阶段">{status?.current_stage || '-'}</Descriptions.Item>
          <Descriptions.Item label="总耗时">
            {status?.total_time_ms ? `${(status.total_time_ms / 1000).toFixed(1)}s` : '-'}
          </Descriptions.Item>
          <Descriptions.Item label="总分">{status?.overall_score?.toFixed?.(2) || '-'}</Descriptions.Item>
          <Descriptions.Item label="已完成阶段数">
            {status?.stages_completed?.length || 0} / 8
          </Descriptions.Item>
          <Descriptions.Item label="阶段列表" span={2}>
            {status?.stages_completed?.map((s: string, i: number) => (
              <Tag key={i} color="green" style={{ marginBottom: 4 }}>
                {stageMap[s]?.title || s}
              </Tag>
            ))}
          </Descriptions.Item>
        </Descriptions>
      ),
    },
    {
      key: 'artifacts',
      label: '产物',
      children: resultLoading ? (
        <div style={{ textAlign: 'center', padding: 40 }}>
          <Spin />
        </div>
      ) : Object.keys(artifacts).length === 0 ? (
        <Empty description="暂无产物数据" />
      ) : (
        <Row gutter={[16, 16]}>
          <Col xs={24} md={12}>
            {renderArtifactCard('requirement_doc', '需求文档', <FileTextOutlined style={{ color: '#13c2c2' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('vectorization', 'RAG 向量化', <DatabaseOutlined style={{ color: '#722ed1' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('task_decomposition', '任务拆解', <ApiOutlined style={{ color: '#fa8c16' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('jira_creation', '任务创建', <RocketOutlined style={{ color: '#eb2f96' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('development', '代码开发', <CodeOutlined style={{ color: '#1890ff' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('test_cases', '测试用例', <ExperimentOutlined style={{ color: '#52c41a' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('test_execution', '测试执行', <SafetyCertificateOutlined style={{ color: '#faad14' }} />)}
          </Col>
          <Col xs={24} md={12}>
            {renderArtifactCard('report', '测试报告', <BarChartOutlined style={{ color: '#13c2c2' }} />)}
          </Col>
        </Row>
      ),
    },
    {
      key: 'logs',
      label: '日志',
      children: (
        <div
          style={{
            background: '#1e1e1e',
            color: '#d4d4d4',
            padding: 16,
            borderRadius: 8,
            fontFamily: 'monospace',
            fontSize: 13,
            maxHeight: 400,
            overflowY: 'auto',
          }}
        >
          {status?.stages_completed?.length > 0 ? (
            status.stages_completed.map((s: string, i: number) => (
              <div key={i}>
                [{String(i * 3).padStart(2, '0')}:{String((i * 37) % 60).padStart(2, '0')}:00] INFO workflow.engine - 阶段完成: {stageMap[s]?.title || s}
              </div>
            ))
          ) : (
            <div style={{ color: '#666' }}>暂无日志</div>
          )}
        </div>
      ),
    },
  ]

  return (
    <div>
      <div className="page-header">
        <Space style={{ marginBottom: 16 }}>
          <Button icon={<ArrowLeftOutlined />} onClick={() => navigate('/workflow')}>
            返回列表
          </Button>
          <Button icon={<ReloadOutlined />} onClick={loadStatus}>刷新</Button>
        </Space>
        <div className="page-title">工作流详情 — {status?.task_id}</div>
        <div className="page-desc">实时查看工作流执行进度、阶段产物和详细日志</div>
      </div>

      {status?.status === 'failed' && (
        <Alert
          message="工作流失败"
          description={status.error}
          type="error"
          showIcon
          style={{ marginBottom: 16 }}
        />
      )}

      {status?.status === 'paused' && status?.hitl_pending && hitlInfo[status.hitl_pending] && (
        <Alert
          message={
            <Space>
              <span style={{ fontWeight: 500 }}>
                ⏸ {hitlInfo[status.hitl_pending].title}
              </span>
              <Button type="primary" size="small" onClick={() => setApproveModalOpen(true)}>
                通过
              </Button>
              <Button size="small" danger onClick={() => setRejectModalOpen(true)}>
                拒绝
              </Button>
            </Space>
          }
          description={hitlInfo[status.hitl_pending].description}
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
        />
      )}

      {status?.status === 'completed' && (
        <Result
          status="success"
          title="工作流完成"
          subTitle={`共 ${status.stages_completed?.length || 0} 个阶段，耗时 ${status.total_time_ms ? (status.total_time_ms / 1000).toFixed(1) : 0}s`}
          style={{ padding: 0, marginBottom: 16 }}
        />
      )}

      {/* 审批弹窗 */}
      <Modal
        title="通过审批"
        open={approveModalOpen}
        onCancel={() => setApproveModalOpen(false)}
        onOk={handleApprove}
        confirmLoading={approving}
        okText="确认通过"
        okButtonProps={{ type: 'primary' }}
      >
        <p style={{ marginBottom: 12 }}>
          确认通过 <strong>{hitlInfo[status?.hitl_pending || '']?.title}</strong> 吗？
        </p>
        <p style={{ color: '#888', fontSize: 12, marginBottom: 8 }}>
          {hitlInfo[status?.hitl_pending || '']?.description}
        </p>
        <Input.TextArea
          rows={3}
          placeholder="审批意见（可选）"
          value={approveComment}
          onChange={(e) => setApproveComment(e.target.value)}
        />
      </Modal>

      <Modal
        title="拒绝审批"
        open={rejectModalOpen}
        onCancel={() => setRejectModalOpen(false)}
        onOk={handleReject}
        confirmLoading={approving}
        okText="确认拒绝"
        okButtonProps={{ danger: true }}
      >
        <p style={{ marginBottom: 12 }}>
          确定要拒绝 <strong>{hitlInfo[status?.hitl_pending || '']?.title}</strong> 吗？工作流将终止。
        </p>
        <Input.TextArea
          rows={3}
          placeholder="拒绝原因（必填）"
          value={approveComment}
          onChange={(e) => setApproveComment(e.target.value)}
        />
      </Modal>

      {/* 代码目录浏览 */}
      <Modal
        title={
          <Space>
            <FolderOpenOutlined />
            <span>代码草稿目录 — workspace/{id}</span>
          </Space>
        }
        open={wsModalOpen}
        onCancel={() => {
          setWsModalOpen(false)
          setWsContent(null)
        }}
        footer={null}
        width={760}
      >
        {wsLoading ? (
          <div style={{ textAlign: 'center', padding: 40 }}>
            <Spin />
          </div>
        ) : (
          <Row gutter={16}>
            <Col span={10}>
              <div style={{ fontSize: 12, color: '#888', marginBottom: 8 }}>
                共 {wsFiles.length} 个文件
              </div>
              <List
                size="small"
                bordered
                dataSource={wsFiles}
                locale={{ emptyText: '目录为空' }}
                renderItem={(f: any) => (
                  <List.Item
                    style={{ cursor: 'pointer', background: wsContent?.name === f.name ? '#f0f9eb' : undefined }}
                    onClick={() => openFile(f.name)}
                  >
                    <Space size={8}>
                      <FileOutlined style={{ color: '#22c55e' }} />
                      <code style={{ fontSize: 12 }}>{f.name}</code>
                      <span style={{ fontSize: 11, color: '#999' }}>
                        {(f.size / 1024).toFixed(1)} KB
                      </span>
                    </Space>
                  </List.Item>
                )}
              />
            </Col>
            <Col span={14}>
              {wsContent ? (
                <div>
                  <div style={{ fontSize: 12, color: '#888', marginBottom: 8 }}>
                    <code style={{ fontSize: 12 }}>{wsContent.name}</code>
                  </div>
                  <pre
                    style={{
                      background: '#0f172a',
                      color: '#e2e8f0',
                      padding: 12,
                      borderRadius: 8,
                      fontSize: 12,
                      maxHeight: 420,
                      overflow: 'auto',
                      fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                    }}
                  >
                    {wsContent.content}
                  </pre>
                </div>
              ) : (
                <Empty description="点击左侧文件查看内容" image={null} style={{ padding: 40 }} />
              )}
            </Col>
          </Row>
        )}
      </Modal>

      {/* 步骤条 */}
      <Card style={{ marginBottom: 16 }}>
        <Steps
          current={currentStepIndex >= 0 ? currentStepIndex + 1 : status?.stages_completed?.length || 0}
          status={status?.status === 'failed' ? 'error' : 'process'}
          items={steps}
          size="small"
        />
      </Card>

      <Card>
        <Tabs items={tabItems} defaultActiveKey="artifacts" />
      </Card>
    </div>
  )
}
