import { useEffect, useState } from 'react'
import { Row, Col, Card, Tag, List, Button, Modal, Space, Avatar, Typography } from 'antd'
import {
  UserOutlined,
  MessageOutlined,
  TeamOutlined,
  ApiOutlined,
  ExperimentOutlined,
  AuditOutlined,
  SafetyCertificateOutlined,
  EyeOutlined,
} from '@ant-design/icons'
import { listAgents } from '@/api/agents'

const { Title, Paragraph } = Typography

const agentIcons: Record<string, any> = {
  supervisor: <TeamOutlined />,
  requirement_analyst: <EyeOutlined />,
  architect: <ApiOutlined />,
  developer: <UserOutlined />,
  tester: <ExperimentOutlined />,
  evaluator: <AuditOutlined />,
  security_officer: <SafetyCertificateOutlined />,
}

const agentColors: Record<string, string> = {
  supervisor: '#722ed1',
  requirement_analyst: '#13c2c2',
  architect: '#1890ff',
  developer: '#fa8c16',
  tester: '#52c41a',
  evaluator: '#eb2f96',
  security_officer: '#f5222d',
}

export default function AgentsPage() {
  const [agents, setAgents] = useState<any[]>([])
  const [detailAgent, setDetailAgent] = useState<any>(null)
  const [modalOpen, setModalOpen] = useState(false)

  useEffect(() => {
    loadAgents()
  }, [])

  const loadAgents = async () => {
    try {
      const res: any = await listAgents()
      setAgents(res.agents || [])
    } catch (e) {}
  }

  const displayAgents = agents.length > 0 ? agents : [
    { name: 'supervisor', role: '监督协调官', description: '负责整体任务分配、进度跟踪、质量把控', responsibilities: ['任务拆解与分配', 'Agent 间协调', '进度监控', '结果整合'], tools: ['all'] },
    { name: 'requirement_analyst', role: '需求分析师', description: '负责需求理解、结构化分析、文档生成', responsibilities: ['需求理解与澄清', '结构化需求提取', '需求文档生成', 'Confluence 同步'], tools: ['confluence_reader', 'rag_search'] },
    { name: 'architect', role: '架构设计师', description: '负责系统架构设计、技术选型、接口定义', responsibilities: ['系统架构设计', '技术方案选型', '接口定义', '设计文档输出'], tools: ['code_analyzer', 'rag_search'] },
    { name: 'developer', role: '开发工程师', description: '负责代码实现、重构、单元测试编写', responsibilities: ['功能代码实现', '代码重构', '单元测试编写', '代码规范检查'], tools: ['code_writer', 'code_linter'] },
    { name: 'tester', role: '测试工程师', description: '负责测试用例设计、测试执行、缺陷管理', responsibilities: ['测试用例设计', '测试执行', '缺陷报告', '测试管理同步'], tools: ['test_generator', 'pytest_runner'] },
    { name: 'evaluator', role: '质量评估师', description: '负责 L1/L2/L3 分级质量评估', responsibilities: ['冒烟测试', '质量评测', '深度评估', '评估报告'], tools: ['ragas_evaluator', 'llm_judge'] },
    { name: 'security_officer', role: '安全审查官', description: '负责安全审查、漏洞检测、合规检查', responsibilities: ['Prompt 注入防护', '数据泄露检测', 'OWASP 审查', '安全报告'], tools: ['security_scanner'] },
  ]

  const handleViewDetail = (agent: any) => {
    setDetailAgent(agent)
    setModalOpen(true)
  }

  return (
    <div>
      <div className="page-header">
        <div className="page-title">Agent 协作中心</div>
        <div className="page-desc">7 个 Specialist Agent + 1 个 Supervisor 协同工作</div>
      </div>

      <Row gutter={[16, 16]}>
        {displayAgents.map((agent) => (
          <Col xs={24} sm={12} lg={8} key={agent.name}>
            <Card
              hoverable
              actions={[
                <Button type="link" icon={<EyeOutlined />} key="detail" onClick={() => handleViewDetail(agent)}>详情</Button>,
              ]}
            >
              <Card.Meta
                avatar={
                  <Avatar
                    size={48}
                    style={{ backgroundColor: agentColors[agent.name] || '#13c2c2' }}
                    icon={agentIcons[agent.name] || <UserOutlined />}
                  />
                }
                title={
                  <Space>
                    {agent.role}
                    <Tag color="cyan" style={{ fontSize: 11 }}>{agent.name}</Tag>
                  </Space>
                }
                description={agent.description}
              />
              <div style={{ marginTop: 12 }}>
                <div style={{ fontSize: 12, color: '#888', marginBottom: 4 }}>主要职责：</div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                  {agent.responsibilities?.slice(0, 3).map((r: string) => (
                    <Tag key={r} style={{ fontSize: 11, margin: 2 }}>{r}</Tag>
                  ))}
                </div>
              </div>
            </Card>
          </Col>
        ))}
      </Row>

      <Modal
        title={detailAgent?.role}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        footer={null}
        width={600}
      >
        {detailAgent && (
          <div>
            <Paragraph>
              <strong>描述：</strong>{detailAgent.description}
            </Paragraph>
            <Paragraph>
              <strong>职责：</strong>
            </Paragraph>
            <List
              size="small"
              dataSource={detailAgent.responsibilities}
              renderItem={(item: string) => <List.Item>• {item}</List.Item>}
            />
            <div style={{ marginTop: 16 }}>
              <strong>可用工具：</strong>
              <div style={{ marginTop: 8, display: 'flex', flexWrap: 'wrap', gap: 4 }}>
                {detailAgent.tools?.map((t: string) => (
                  <Tag key={t} color="blue">{t}</Tag>
                ))}
              </div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
