import type { ReactNode } from 'react'
import { Layout, Menu, Button, Dropdown, Avatar, Badge, theme } from 'antd'
import {
  DashboardOutlined,
  RocketOutlined,
  RobotOutlined,
  ToolOutlined,
  BarChartOutlined,
  SafetyOutlined,
  DatabaseOutlined,
  LineChartOutlined,
  SettingOutlined,
  ExperimentOutlined,
  TeamOutlined,
  MenuFoldOutlined,
  MenuUnfoldOutlined,
  BellOutlined,
  UserOutlined,
  LogoutOutlined,
} from '@ant-design/icons'
import { useNavigate, useLocation } from 'react-router-dom'
import { useAuthStore, useUIStore } from '@/store'
import { logout as apiLogout } from '@/api/auth'

const { Header, Sider, Content } = Layout

// 所有菜单项
const allMenuItems = [
  { key: '/dashboard', icon: <DashboardOutlined />, label: '总览' },
  { key: '/workflow', icon: <RocketOutlined />, label: '工作流' },
  { key: '/agents', icon: <RobotOutlined />, label: 'Agent 协作' },
  { key: '/tools', icon: <ToolOutlined />, label: '工具平面' },
  { key: '/evaluation', icon: <BarChartOutlined />, label: '质量评估' },
  { key: '/security', icon: <SafetyOutlined />, label: '安全策略' },
  { key: '/context', icon: <DatabaseOutlined />, label: '知识库' },
  { key: '/observability', icon: <LineChartOutlined />, label: '可观测性' },
  { key: '/test-management', icon: <ExperimentOutlined />, label: '测试管理' },
  // 以下仅 admin 可见
  { key: '/tenants', icon: <TeamOutlined />, label: '租户管理', adminOnly: true },
  { key: '/settings', icon: <SettingOutlined />, label: '系统设置', adminOnly: true },
]

interface MainLayoutProps {
  children: ReactNode
}

export default function MainLayout({ children }: MainLayoutProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const { collapsed, toggleCollapsed } = useUIStore()
  const { user, logout } = useAuthStore()
  const {
    token: { colorBgContainer, borderRadiusLG },
  } = theme.useToken()

  const handleLogout = async () => {
    try {
      await apiLogout()
    } catch (e) {
      // 即使后端调用失败也要清本地态
    }
    logout()
    navigate('/login')
  }

  const userMenuItems = [
    {
      key: 'profile',
      icon: <UserOutlined />,
      label: user?.displayName || user?.username,
    },
    { type: 'divider' as const },
    {
      key: 'logout',
      icon: <LogoutOutlined />,
      label: '退出登录',
      onClick: handleLogout,
    },
  ]

  // 按角色过滤菜单：admin 看到全部，其他角色隐藏 adminOnly 项
  const isAdmin = user?.role === 'admin'
  const menuItems = allMenuItems.filter((item) => !item.adminOnly || isAdmin)

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider
        trigger={null}
        collapsible
        collapsed={collapsed}
        width={220}
        style={{
          position: 'fixed',
          left: 0,
          top: 0,
          bottom: 0,
          height: '100vh',
          overflow: 'auto',
          zIndex: 10,
        }}
      >
        <div className="logo">
          <img src="/logo.png" alt="云萱" />
          {!collapsed && <span>云萱 AI 平台</span>}
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[location.pathname]}
          items={menuItems}
          onClick={({ key }) => navigate(key)}
        />
      </Sider>
      <Layout
        style={{
          marginLeft: collapsed ? 80 : 220,
          transition: 'margin-left 0.2s',
        }}
      >
        <Header
          style={{
            padding: '0 16px',
            background: colorBgContainer,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            position: 'sticky',
            top: 0,
            zIndex: 9,
          }}
        >
          <Button
            type="text"
            icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
            onClick={toggleCollapsed}
            style={{ fontSize: '16px', width: 64, height: 64 }}
          />
          <div style={{ display: 'flex', gap: 16, alignItems: 'center' }}>
            <Badge count={3} size="small">
              <Button type="text" icon={<BellOutlined />} />
            </Badge>
            <Dropdown menu={{ items: userMenuItems }} placement="bottomRight">
              <div style={{ cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 8 }}>
                <Avatar icon={<UserOutlined />} />
                <span>{user?.displayName || user?.username}</span>
              </div>
            </Dropdown>
          </div>
        </Header>
        <Content
          style={{
            margin: '16px',
            padding: 24,
            minHeight: 280,
            background: colorBgContainer,
            borderRadius: borderRadiusLG,
          }}
        >
          {children}
        </Content>
      </Layout>
    </Layout>
  )
}
