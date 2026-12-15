import type { ReactNode } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import MainLayout from '@/layout/MainLayout'
import LoginPage from '@/pages/Login'
import Dashboard from '@/pages/Dashboard'
import WorkflowList from '@/pages/workflow/List'
import WorkflowDetail from '@/pages/workflow/Detail'
import AgentsPage from '@/pages/Agents'
import ToolsPage from '@/pages/Tools'
import EvaluationPage from '@/pages/Evaluation'
import SecurityPage from '@/pages/Security'
import ContextPage from '@/pages/Context'
import ObservabilityPage from '@/pages/Observability'
import SettingsPage from '@/pages/Settings'
import TestManagementPage from '@/pages/TestManagement'
import TenantsPage from '@/pages/Tenants'
import { useAuthStore } from '@/store'

function PrivateRoute({ children }: { children: ReactNode }) {
  const { isAuthenticated } = useAuthStore()
  return isAuthenticated ? <>{children}</> : <Navigate to="/login" />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        path="/"
        element={
          <PrivateRoute>
            <MainLayout>
              <Dashboard />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/dashboard"
        element={
          <PrivateRoute>
            <MainLayout>
              <Dashboard />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/workflow"
        element={
          <PrivateRoute>
            <MainLayout>
              <WorkflowList />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/workflow/:id"
        element={
          <PrivateRoute>
            <MainLayout>
              <WorkflowDetail />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/agents"
        element={
          <PrivateRoute>
            <MainLayout>
              <AgentsPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/tools"
        element={
          <PrivateRoute>
            <MainLayout>
              <ToolsPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/evaluation"
        element={
          <PrivateRoute>
            <MainLayout>
              <EvaluationPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/security"
        element={
          <PrivateRoute>
            <MainLayout>
              <SecurityPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/context"
        element={
          <PrivateRoute>
            <MainLayout>
              <ContextPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/observability"
        element={
          <PrivateRoute>
            <MainLayout>
              <ObservabilityPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/test-management"
        element={
          <PrivateRoute>
            <MainLayout>
              <TestManagementPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/settings"
        element={
          <PrivateRoute>
            <MainLayout>
              <SettingsPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
      <Route
        path="/tenants"
        element={
          <PrivateRoute>
            <MainLayout>
              <TenantsPage />
            </MainLayout>
          </PrivateRoute>
        }
      />
    </Routes>
  )
}
