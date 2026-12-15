import { useEffect, useState } from 'react'
import { Table, Button, Tag, Space, Modal, Form, Input, Switch, message, Progress } from 'antd'
import { PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { listWorkflows, startWorkflow } from '@/api/workflow'

const TOTAL_STAGES = 8

const stageNameMap: Record<string, string> = {
  requirement_doc: '需求文档',
  vectorization: 'RAG向量',
  task_decomposition: '任务拆解',
  jira_creation: '任务创建',
  development: '开发',
  test_cases: '测试用例',
  test_execution: '测试执行',
  report: '测试报告',
}

export default function WorkflowList() {
  const navigate = useNavigate()
  const [loading, setLoading] = useState(false)
  const [data, setData] = useState<any[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [modalOpen, setModalOpen] = useState(false)
  const [form] = Form.useForm()

  useEffect(() => {
    loadData()
  }, [page])

  const loadData = async () => {
    try {
      setLoading(true)
      const res: any = await listWorkflows(page, 10)
      setData(res.workflows || [])
      setTotal(res.total || 0)
    } finally {
      setLoading(false)
    }
  }

  const handleStart = async (values: any) => {
    try {
      const res: any = await startWorkflow({
        requirement: values.requirement,
        auto_approve: values.auto_approve,
        // 勾选「生成代码草稿」→ 不跳过开发阶段；不勾 → 跳过
        skip_development: !values.generate_code,
      })
      message.success('工作流已启动')
      setModalOpen(false)
      form.resetFields()
      navigate(`/workflow/${res.task_id}`)
    } catch (e) {}
  }

  const columns = [
    {
      title: '任务 ID',
      dataIndex: 'task_id',
      key: 'task_id',
      width: 160,
      render: (id: string, record: any) => (
        <a onClick={() => navigate(`/workflow/${id}`)}>{id}</a>
      ),
    },
    {
      title: '标题/需求',
      dataIndex: 'title',
      key: 'title',
      ellipsis: true,
      render: (t: string, record: any) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
          <span style={{ color: '#333' }}>{t || record.task_id}</span>
          {record.recovered_from_qdrant && (
            <Tag color="default" style={{ fontSize: 10, padding: '0 4px' }}>
              已归档
            </Tag>
          )}
        </div>
      ),
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      render: (s: string) => {
        const colorMap: Record<string, string> = {
          completed: 'green',
          running: 'blue',
          failed: 'red',
          cancelled: 'default',
          pending: 'gold',
        }
        return <Tag color={colorMap[s] || 'default'}>{s}</Tag>
      },
    },
    {
      title: '完成阶段',
      dataIndex: 'stages_completed',
      key: 'stages',
      width: 260,
      render: (stages: string[]) => (
        <Space size={4} wrap>
          {stages?.slice(0, 4).map((s) => (
            <Tag key={s} color="cyan" style={{ fontSize: 11, padding: '0 6px' }}>
              {stageNameMap[s] || s}
            </Tag>
          ))}
          {stages?.length > 4 && (
            <Tag style={{ fontSize: 11, padding: '0 6px' }}>+{stages.length - 4}</Tag>
          )}
        </Space>
      ),
    },
    {
      title: '进度',
      key: 'progress',
      width: 160,
      render: (_: any, record: any) => {
        const completed = record.stages_completed?.length || 0
        const percent = record.status === 'completed' ? 100 : Math.round((completed / TOTAL_STAGES) * 100)
        return (
          <Progress
            percent={percent}
            size="small"
            status={record.status === 'failed' ? 'exception' : undefined}
          />
        )
      },
    },
    {
      title: '总分',
      dataIndex: 'overall_score',
      key: 'score',
      render: (s: number) => s?.toFixed?.(2) || '-',
    },
    {
      title: '操作',
      key: 'action',
      render: (_: any, record: any) => (
        <Space>
          <Button type="link" size="small" onClick={() => navigate(`/workflow/${record.task_id}`)}>
            详情
          </Button>
        </Space>
      ),
    },
  ]

  const displayData = data
  const displayTotal = total

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">工作流管理</div>
          <div className="page-desc">管理和监控 AI 工程工作流</div>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadData}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setModalOpen(true)}>
            新建工作流
          </Button>
        </Space>
      </div>

      <Table
        loading={loading}
        dataSource={displayData}
        columns={columns}
        rowKey="task_id"
        pagination={{
          current: page,
          total: displayTotal,
          pageSize: 10,
          onChange: (p) => setPage(p),
        }}
      />

      <Modal
        title="新建工作流"
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        footer={null}
        width={600}
      >
        <Form form={form} layout="vertical" onFinish={handleStart}>
          <Form.Item
            label="需求描述"
            name="requirement"
            rules={[{ required: true, message: '请输入需求描述' }]}
          >
            <Input.TextArea rows={4} placeholder="请描述你的需求，例如：开发一个用户登录系统" />
          </Form.Item>
          <Form.Item label="运行模式" name="auto_approve" valuePropName="checked" initialValue={true}>
            <Switch checkedChildren="全自动" unCheckedChildren="人工审批" />
          </Form.Item>
          <Form.Item label="生成代码草稿（开发阶段）" name="generate_code" valuePropName="checked" initialValue={false}
            tooltip="勾选后用 LLM 按 Story 生成代码草稿到 workspace 目录（需在 .env 配置 LLM_API_KEY）">
            <Switch checkedChildren="生成" unCheckedChildren="跳过" />
          </Form.Item>
          <Form.Item>
            <Space>
              <Button type="primary" htmlType="submit">启动工作流</Button>
              <Button onClick={() => setModalOpen(false)}>取消</Button>
            </Space>
          </Form.Item>
        </Form>
      </Modal>
    </div>
  )
}
