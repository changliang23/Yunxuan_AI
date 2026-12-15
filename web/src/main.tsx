import React from 'react'
import ReactDOM from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { ConfigProvider, App as AntdApp } from 'antd'
import zhCN from 'antd/locale/zh_CN'
import App from './App'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <ConfigProvider
      locale={zhCN}
      theme={{
        token: {
          // 主色：astro-blog 的 firefly 绿
          colorPrimary: '#22c55e',
          colorPrimaryHover: '#16a34a',
          colorPrimaryActive: '#15803d',
          // 中性色：slate
          colorBgLayout: '#f8fafc',
          colorBgContainer: '#ffffff',
          colorBorder: '#e2e8f0',
          colorBorderSecondary: '#f1f5f9',
          colorText: '#0f172a',
          colorTextSecondary: '#475569',
          colorTextTertiary: '#64748b',
          // 圆角
          borderRadius: 8,
          borderRadiusLG: 12,
          // 字体
          fontFamily:
            "'Inter', system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif",
          fontFamilyCode: "'JetBrains Mono', 'Fira Code', monospace",
        },
        components: {
          Layout: {
            siderBg: '#0f172a',
            headerBg: 'rgba(255,255,255,0.85)',
          },
          Menu: {
            darkItemBg: '#0f172a',
            darkItemSelectedBg: '#22c55e',
          },
        },
      }}
    >
      <AntdApp>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </AntdApp>
    </ConfigProvider>
  </React.StrictMode>,
)
