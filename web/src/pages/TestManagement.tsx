import { useEffect, useState } from 'react'
import {
  Card, Tabs, Table, Button, Space, Input, Select, Tag,
  Typography, Statistic, Row, Col, Spin, Empty, Alert,
} from 'antd'
import {
  ExperimentOutlined,
  SearchOutlined,
  ReloadOutlined,
  DatabaseOutlined,
  ApiOutlined,
  RocketOutlined,
  LinkOutlined,
} from '@ant-design/icons'
import {
  getTestMgmtStatus,
  getTestProducts,
  getTestCategories,
  searchTestCases,
  getTestPlans,
  getTestRuns,
  type TestProduct,
  type TestCase,
  type TestPlan,
  type TestRun,
} from '@/api/testManagement'

const { Title } = Typography

export default function TestManagementPage() {
  const [status, setStatus] = useState<any>(null)
  const [loading, setLoading] = useState(false)
  const [products, setProducts] = useState<TestProduct[]>([])
  const [cases, setCases] = useState<TestCase[]>([])
  const [casesTotal, setCasesTotal] = useState(0)
  const [plans, setPlans] = useState<TestPlan[]>([])
  const [runs, setRuns] = useState<TestRun[]>([])
  const [selectedProduct, setSelectedProduct] = useState<number | undefined>()
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)

  useEffect(() => {
    loadStatus()
    loadProducts()
  }, [])

  useEffect(() => {
    if (status?.connected) {
      loadCases()
    }
  }, [selectedProduct, keyword, page, pageSize])

  const loadStatus = async () => {
    try {
      const res = await getTestMgmtStatus()
      setStatus(res)
    } catch (e) {
      setStatus({ enabled: false, connected: false, message: '服务不可用' })
    }
  }

  const loadProducts = async () => {
    try {
      const res: any = await getTestProducts()
      setProducts(res.products || [])
    } catch (e) {
      // 未启用时忽略
    }
  }

  const loadCases = async () => {
    try {
      setLoading(true)
      const res: any = await searchTestCases({
        product_id: selectedProduct,
        keyword,
        page,
        page_size: pageSize,
      })
      setCases(res.items || [])
      setCasesTotal(res.total || 0)
    } catch (e) {
      setCases([])
      setCasesTotal(0)
    } finally {
      setLoading(false)
    }
  }

  const loadPlans = async () => {
    try {
      setLoading(true)
      const res: any = await getTestPlans(selectedProduct)
      setPlans(res.items || [])
    } catch (e) {
      setPlans([])
    } finally {
      setLoading(false)
    }
  }

  const loadRuns = async () => {
    try {
      setLoading(true)
      const res: any = await getTestRuns()
      setRuns(res.items || [])
    } catch (e) {
      setRuns([])
    } finally {
      setLoading(false)
    }
  }

  const caseColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    {
      title: '标题',
      dataIndex: 'summary',
      key: 'summary',
      render: (s: string) => <span style={{ fontSize: 13 }}>{s}</span>,
    },
    {
      title: '优先级',
      dataIndex: 'priority',
      key: 'priority',
      width: 100,
      render: (p: string) => {
        const colorMap: Record<string, string> = {
          HIGH: 'red', P1: 'red', high: 'red', urgent: 'red',
          MEDIUM: 'orange', P2: 'orange', P3: 'orange', medium: 'orange', normal: 'orange',
          LOW: 'green', P4: 'green', P5: 'green', low: 'green',
        }
        return <Tag color={colorMap[p] || 'default'}>{p}</Tag>
      },
    },
    {
      title: '状态',
      dataIndex: 'status',
      key: 'status',
      width: 100,
      render: (s: string) => <Tag>{s}</Tag>,
    },
    { title: '分类', dataIndex: 'category', key: 'category', width: 140 },
    { title: '作者', dataIndex: 'author', key: 'author', width: 120 },
  ]

  const planColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    { title: '计划名称', dataIndex: 'name', key: 'name' },
    { title: '产品版本', dataIndex: 'product_version', key: 'version', width: 140 },
    { title: '类型', dataIndex: 'type', key: 'type', width: 100 },
  ]

  const runColumns = [
    { title: 'ID', dataIndex: 'id', key: 'id', width: 80 },
    { title: '运行名称', dataIndex: 'summary', key: 'summary' },
    { title: '计划 ID', dataIndex: 'plan_id', key: 'plan_id', width: 100 },
    { title: '构建', dataIndex: 'build', key: 'build', width: 120 },
    { title: '状态', dataIndex: 'status', key: 'status', width: 100, render: (s: string) => <Tag>{s}</Tag> },
  ]

  const tabItems = [
    {
      key: 'cases',
      label: '测试用例',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }} wrap>
            <Select
              placeholder="选择产品"
              allowClear
              style={{ width: 200 }}
              value={selectedProduct}
              onChange={(v) => { setSelectedProduct(v); setPage(1) }}
              options={products.map(p => ({ value: p.id, label: p.name }))}
            />
            <Input
              placeholder="搜索关键词..."
              prefix={<SearchOutlined />}
              value={keyword}
              onChange={(e) => { setKeyword(e.target.value); setPage(1) }}
              style={{ width: 240 }}
              allowClear
            />
            <Button icon={<ReloadOutlined />} onClick={loadCases}>刷新</Button>
          </Space>
          <Table
            loading={loading}
            dataSource={cases}
            columns={caseColumns}
            rowKey="id"
            pagination={{
              current: page,
              pageSize,
              total: casesTotal,
              showSizeChanger: true,
              pageSizeOptions: ['10', '20', '50', '100'],
              onChange: (p, ps) => { setPage(p); setPageSize(ps) },
            }}
            size="small"
          />
        </div>
      ),
    },
    {
      key: 'plans',
      label: '测试计划',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }}>
            <Select
              placeholder="选择产品"
              allowClear
              style={{ width: 200 }}
              value={selectedProduct}
              onChange={setSelectedProduct}
              options={products.map(p => ({ value: p.id, label: p.name }))}
            />
            <Button type="primary" icon={<SearchOutlined />} onClick={loadPlans}>
              查询
            </Button>
          </Space>
          <Table
            loading={loading}
            dataSource={plans}
            columns={planColumns}
            rowKey="id"
            pagination={{ pageSize: 20 }}
            size="small"
          />
        </div>
      ),
    },
    {
      key: 'runs',
      label: '测试运行',
      children: (
        <div>
          <Space style={{ marginBottom: 16 }}>
            <Button type="primary" icon={<SearchOutlined />} onClick={loadRuns}>
              加载测试运行
            </Button>
          </Space>
          <Table
            loading={loading}
            dataSource={runs}
            columns={runColumns}
            rowKey="id"
            pagination={{ pageSize: 20 }}
            size="small"
          />
        </div>
      ),
    },
  ]

  if (!status) {
    return (
      <div style={{ textAlign: 'center', padding: 60 }}>
        <Spin />
      </div>
    )
  }

  return (
    <div>
      <div className="page-header" style={{ display: 'flex', justifyContent: 'space-between' }}>
        <div>
          <div className="page-title">测试管理中心</div>
          <div className="page-desc">
            Kiwi TCMS 测试管理集成 — 用例、计划、运行统一管理
          </div>
        </div>
        <Space>
          <Button icon={<ReloadOutlined />} onClick={loadStatus}>刷新状态</Button>
          {status?.enabled && (
            <Button
              type="default"
              icon={<LinkOutlined />}
              onClick={() => window.open(status?.url || 'http://localhost:8082', '_blank')}
            >
              打开 Kiwi TCMS
            </Button>
          )}
        </Space>
      </div>

      {/* 状态卡片 */}
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={6}>
          <Card>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <ExperimentOutlined style={{ fontSize: 28, color: status?.connected ? '#52c41a' : '#ff4d4f' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>
                  {status?.connected ? '已连接' : '未连接'}
                </div>
                <div style={{ color: '#888', fontSize: 12 }}>连接状态</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <DatabaseOutlined style={{ fontSize: 28, color: '#13c2c2' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>{status?.provider || '-'}</div>
                <div style={{ color: '#888', fontSize: 12 }}>测试管理工具</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <ApiOutlined style={{ fontSize: 28, color: '#722ed1' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>{status?.product_count ?? 0}</div>
                <div style={{ color: '#888', fontSize: 12 }}>产品数量</div>
              </div>
            </div>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <RocketOutlined style={{ fontSize: 28, color: '#fa8c16' }} />
              <div>
                <div style={{ fontSize: 24, fontWeight: 700 }}>{casesTotal}</div>
                <div style={{ color: '#888', fontSize: 12 }}>用例总数</div>
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      {!status?.connected && (
        <Alert
          message="测试管理未连接"
          description={status?.message || '请在系统设置中配置 Kiwi TCMS 连接信息'}
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
        />
      )}

      <Card>
        <Tabs items={tabItems} />
      </Card>
    </div>
  )
}
