import { useEffect, useMemo, useState } from 'react'
import {
  Card, Table, Button, Space, Modal, Form, Input, Select, InputNumber,
  message, Tabs, Tag, Drawer, Descriptions, Popconfirm, Checkbox, Alert,
} from 'antd'
import {
  PlusOutlined, TeamOutlined, KeyOutlined, ReloadOutlined,
  DeleteOutlined, ClearOutlined, FileTextOutlined, FolderOutlined,
} from '@ant-design/icons'
import {
  listTenants, createTenant, listTenantUsers, createTenantUser,
  listTenantConfigs, setTenantConfig,
  type TenantInfo, type TenantUser, type TenantConfigItem,
} from '@/api/tenant'
import { listDemoResources, cleanupDemo, type DemoResource } from '@/api/admin'

const planColors: Record<string, string> = { free: 'default', pro: 'blue', enterprise: 'purple' }
const roleColors: Record<string, string> = { admin: 'red', developer: 'green', viewer: 'orange', member: 'blue' }

const resourceTypeMeta: Record<string, { color: string; label: string; icon: JSX.Element }> = {
  jira_issue: { color: 'blue', label: 'Jira Issue', icon: <FileTextOutlined /> },
  confluence_page: { color: 'purple', label: 'Confluence Page', icon: <FileTextOutlined /> },
  workspace_dir: { color: 'orange', label: '工作目录', icon: <FolderOutlined /> },
}

export default function TenantsPage() {
  const [tenants, setTenants] = useState<TenantInfo[]>([])
  const [loading, setLoading] = useState(false)
  const [selTenant, setSelTenant] = useState<TenantInfo | null>(null)
  const [users, setUsers] = useState<TenantUser[]>([])
  const [configs, setConfigs] = useState<TenantConfigItem[]>([])
  const [drawerOpen, setDrawerOpen] = useState(false)

  const [tenantModalOpen, setTenantModalOpen] = useState(false)
  const [userModalOpen, setUserModalOpen] = useState(false)
  const [configModalOpen, setConfigModalOpen] = useState(false)
  const [editingConfig, setEditingConfig] = useState<TenantConfigItem | null>(null)
  const [tenantForm] = Form.useForm()
  const [userForm] = Form.useForm()
  const [configForm] = Form.useForm()

  // Demo 资源清理
  const [resources, setResources] = useState<DemoResource[]>([])
  const [resLoading, setResLoading] = useState(false)
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set())
  const [cleanupReport, setCleanupReport] = useState<string>('')

  const loadTenants = async () => {
    try {
      setLoading(true)
      const data: any = await listTenants()
      setTenants(data || [])
    } catch (e) {
    } finally {
      setLoading(false)
    }
  }

  const loadTenantDetail = async (t: TenantInfo) => {
    setSelTenant(t)
    setDrawerOpen(true)
    try {
      const [u, c]: any[] = await Promise.all([listTenantUsers(t.id), listTenantConfigs(t.id)])
      setUsers(u || [])
      setConfigs(c || [])
    } catch (e) {}
  }

  const loadResources = async () => {
    try {
      setResLoading(true)
      const data: any = await listDemoResources({ include_deleted: false })
      setResources(data?.items || [])
      setSelectedIds(new Set())
      setCleanupReport('')
    } catch (e) {
    } finally {
      setResLoading(false)
    }
  }

  useEffect(() => { loadTenants() }, [])

  const handleCreateTenant = async () => {
    try {
      const v = await tenantForm.validateFields()
      await createTenant(v)
      message.success('租户已创建')
      setTenantModalOpen(false)
      tenantForm.resetFields()
      loadTenants()
    } catch (e: any) {
      if (e?.errorFields) return
    }
  }

  const handleCreateUser = async () => {
    if (!selTenant) return
    try {
      const v = await userForm.validateFields()
      await createTenantUser(selTenant.id, { ...v, tenant_id: selTenant.id })
      message.success('用户已创建')
      setUserModalOpen(false)
      userForm.resetFields()
      loadTenantDetail(selTenant)
    } catch (e: any) {
      if (e?.errorFields) return
    }
  }

  const handleSaveConfig = async () => {
    if (!selTenant) return
    try {
      const v = await configForm.validateFields()
      await setTenantConfig(selTenant.id, v)
      message.success('配置已保存（敏感项加密存储）')
      setConfigModalOpen(false)
      setEditingConfig(null)
      configForm.resetFields()
      listTenantConfigs(selTenant.id).then((c: any) => setConfigs(c || []))
    } catch (e: any) {
      if (e?.errorFields) return
    }
  }

  // 按工作流分组
  const groupedResources = useMemo(() => {
    const groups: Record<string, DemoResource[]> = {}
    for (const r of resources) {
      if (!groups[r.workflow_id]) groups[r.workflow_id] = []
      groups[r.workflow_id].push(r)
    }
    return groups
  }, [resources])

  const toggleSelect = (id: number) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const toggleSelectWorkflow = (items: DemoResource[], checked: boolean) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      for (const r of items) {
        if (checked) next.add(r.id)
        else next.delete(r.id)
      }
      return next
    })
  }

  const handleCleanup = async (dryRun: boolean) => {
    try {
      // 目前后端一次清整个 demo 租户，前端复选只是展示要清哪些
      const data: any = await cleanupDemo({ dry_run: dryRun })
      const lines = [
        dryRun ? '【预览】以下资源将被删除：' : '【已清理】',
        `Jira: ${data.jira.deleted} 个已删除, ${data.jira.failed} 个失败`,
        `Confluence: ${data.confluence.deleted} 个已删除, ${data.confluence.failed} 个失败`,
        `Workspace: ${data.workspace.deleted} 个已删除, ${data.workspace.failed} 个失败`,
      ]
      if (data.jira.errors?.length) lines.push('Jira 错误: ' + data.jira.errors.join('; '))
      if (data.confluence.errors?.length) lines.push('Confluence 错误: ' + data.confluence.errors.join('; '))
      setCleanupReport(lines.join('\n'))
      message.success(dryRun ? '预览完成' : '清理完成')
      loadResources()
    } catch (e: any) {
      message.error('清理失败: ' + (e?.message || ''))
    }
  }

  // 租户列表 tab
  const tenantsTab = (
    <Card
      title="租户与用户管理"
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadTenants}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setTenantModalOpen(true)}>
            新建租户
          </Button>
        </Space>
      }
    >
      <Table
        rowKey="id"
        loading={loading}
        dataSource={tenants}
        pagination={false}
        columns={[
          { title: 'ID', dataIndex: 'id', width: 60 },
          { title: '名称', dataIndex: 'name' },
          { title: '标识 (slug)', dataIndex: 'slug' },
          {
            title: '套餐', dataIndex: 'plan',
            render: (p: string) => <Tag color={planColors[p] || 'default'}>{p}</Tag>,
          },
          {
            title: '月度 Token 配额', dataIndex: 'monthly_token_quota',
            render: (n: number) => (n === 0 ? '不限' : n.toLocaleString()),
          },
          {
            title: '月度工作流配额', dataIndex: 'monthly_workflow_quota',
            render: (n: number) => (n === 0 ? '不限' : n),
          },
          { title: '创建时间', dataIndex: 'created_at', render: (s: string) => s?.slice(0, 10) },
          {
            title: '操作', width: 200,
            render: (_, r) => (
              <Button type="link" onClick={() => loadTenantDetail(r)}>
                管理用户 / 配置
              </Button>
            ),
          },
        ]}
      />
    </Card>
  )

  // Demo 资源清理 tab
  const cleanupTab = (
    <Card
      title={<Space><ClearOutlined /> Demo 资源清理</Space>}
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadResources}>刷新</Button>
          <Popconfirm
            title="预览清理计划"
            description="将列出所有待删除的资源，不实际执行"
            onConfirm={() => handleCleanup(true)}
          >
            <Button>预览</Button>
          </Popconfirm>
          <Popconfirm
            title="确认清理 demo 资源？"
            description="将删除 demo 租户在 Jira/Confluence 创建的对象，并清空 workspace 目录。此操作不可撤销。"
            onConfirm={() => handleCleanup(false)}
            okText="确认清理"
            okButtonProps={{ danger: true }}
          >
            <Button type="primary" danger icon={<DeleteOutlined />}>
              一键清理 Demo
            </Button>
          </Popconfirm>
        </Space>
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="此页面列出 demo 租户工作流在外部系统（Jira/Confluence）和本地 workspace/ 创建的所有资源。勾选后一键清理，避免演示垃圾数据堆积。"
      />
      {cleanupReport && (
        <Alert
          type="success"
          style={{ marginBottom: 16, whiteSpace: 'pre-wrap' }}
          message={cleanupReport}
        />
      )}
      <Table
        rowKey="id"
        loading={resLoading}
        dataSource={resources}
        pagination={false}
        expandable={{
          expandedRowRender: (r) => (
            <div style={{ paddingLeft: 24 }}>
              <Tag color={resourceTypeMeta[r.resource_type]?.color}>
                {resourceTypeMeta[r.resource_type]?.icon} {resourceTypeMeta[r.resource_type]?.label}
              </Tag>
              <span style={{ marginLeft: 8 }}>{r.external_id}</span>
              {r.url && (
                <a href={r.url} target="_blank" rel="noreferrer" style={{ marginLeft: 12 }}>
                  打开链接
                </a>
              )}
              <div style={{ color: '#666', marginTop: 4 }}>{r.summary}</div>
              {r.delete_error && (
                <Tag color="red" style={{ marginTop: 4 }}>删除失败: {r.delete_error}</Tag>
              )}
            </div>
          ),
          rowExpandable: () => false,
        }}
        columns={[
          {
            title: '选择',
            width: 50,
            render: (_, r) => (
              <Checkbox checked={selectedIds.has(r.id)} onChange={() => toggleSelect(r.id)} />
            ),
          },
          { title: '工作流', dataIndex: 'workflow_id', width: 200 },
          {
            title: '类型', dataIndex: 'resource_type', width: 140,
            render: (t: string) => (
              <Tag color={resourceTypeMeta[t]?.color}>{resourceTypeMeta[t]?.label || t}</Tag>
            ),
          },
          { title: '外部 ID', dataIndex: 'external_id', width: 160 },
          { title: '摘要', dataIndex: 'summary', ellipsis: true },
        ]}
      />
    </Card>
  )

  return (
    <Tabs
      defaultActiveKey="tenants"
      items={[
        { key: 'tenants', label: '租户列表', children: tenantsTab },
        { key: 'cleanup', label: 'Demo 资源清理', children: cleanupTab },
      ]}
    />
  )
}
