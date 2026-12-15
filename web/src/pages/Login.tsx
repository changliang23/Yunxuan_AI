import { useState } from 'react'
import { Form, Input, Button, Card, Typography, message } from 'antd'
import { UserOutlined, LockOutlined } from '@ant-design/icons'
import { useNavigate } from 'react-router-dom'
import { useAuthStore } from '@/store'
import { login, getCurrentUser } from '@/api/auth'

const { Title, Text } = Typography

export default function LoginPage() {
  const navigate = useNavigate()
  const setAuth = useAuthStore((s) => s.setAuth)
  const [loading, setLoading] = useState(false)

  const onFinish = async (values: any) => {
    try {
      setLoading(true)
      const res: any = await login(values.username, values.password)
      setAuth(res.access_token, {
        username: values.username,
        role: 'admin',
        email: '',
        displayName: values.username,
      })
      try {
        const userRes: any = await getCurrentUser()
        setAuth(res.access_token, {
          username: userRes.username,
          role: userRes.role,
          email: userRes.email,
          displayName: userRes.display_name,
        })
      } catch (e) {
        console.warn('fetch user info failed', e)
      }
      message.success('登录成功')
      navigate('/dashboard')
    } catch (e) {
      // message 已在拦截器中处理
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background:
          'radial-gradient(circle at 20% 20%, rgba(22,119,255,0.10), transparent 50%), radial-gradient(circle at 80% 80%, rgba(22,119,255,0.06), transparent 50%), #f8fafc',
      }}
    >
      <Card
        style={{
          width: 420,
          borderRadius: 16,
          border: '1px solid #e2e8f0',
          boxShadow: '0 8px 32px rgba(15,23,42,0.08), 0 0 0 1px rgba(22,119,255,0.05)',
        }}
      >
        <div style={{ textAlign: 'center', marginBottom: 32 }}>
          <img
            src="/logo.png"
            alt="云萱"
            style={{
              width: 72,
              height: 72,
              margin: '0 auto 16px',
              borderRadius: 18,
              display: 'block',
              boxShadow: '0 4px 14px rgba(22,119,255,0.25)',
            }}
          />
          <Title level={3} style={{ marginBottom: 4, fontWeight: 700, color: '#0f172a', letterSpacing: '-0.02em' }}>
            云萱 AI 原生工程平台
          </Title>
          <Text style={{ color: '#1677ff', fontSize: 13, fontWeight: 500 }}>
            Yunxuan AI Engineering Platform
          </Text>
          <div style={{ marginTop: 12, color: '#64748b', fontSize: 12, lineHeight: 1.6 }}>
            AI 工程化 · 测试开发 · 全栈开发一体化工作台
          </div>
        </div>

        <Form
          name="login"
          onFinish={onFinish}
          size="large"
          autoComplete="off"
        >
          <Form.Item
            name="username"
            rules={[{ required: true, message: '请输入用户名' }]}
          >
            <Input prefix={<UserOutlined />} placeholder="用户名" />
          </Form.Item>

          <Form.Item
            name="password"
            rules={[{ required: true, message: '请输入密码' }]}
          >
            <Input.Password prefix={<LockOutlined />} placeholder="密码" />
          </Form.Item>

          <Form.Item style={{ marginBottom: 0 }}>
            <Button
              type="primary"
              htmlType="submit"
              block
              loading={loading}
              style={{ height: 44, fontWeight: 600, letterSpacing: 4 }}
            >
              登 录
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </div>
  )
}
