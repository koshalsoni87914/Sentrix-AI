import { useEffect } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

import { AppLayout } from './components/AppLayout'
import { ProtectedRoute } from './components/ProtectedRoute'
import { ActivityLogPage } from './pages/ActivityLogPage'
import { AdminPage } from './pages/AdminPage'
import { AlertsPage } from './pages/AlertsPage'
import { CamerasPage } from './pages/CamerasPage'
import { DashboardPage } from './pages/DashboardPage'
import { LiveViewPage } from './pages/LiveViewPage'
import { LoginPage } from './pages/LoginPage'
import { ZonesPage } from './pages/ZonesPage'
import { useAuthStore } from './store/authStore'

export function App() {
  const hydrate = useAuthStore((s) => s.hydrate)

  useEffect(() => {
    void hydrate()
  }, [hydrate])

  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />

        <Route
          element={
            <ProtectedRoute>
              <AppLayout />
            </ProtectedRoute>
          }
        >
          <Route path="/" element={<DashboardPage />} />
          <Route
            path="/live"
            element={
              <ProtectedRoute allowedRoles={['admin', 'security_operator']}>
                <LiveViewPage />
              </ProtectedRoute>
            }
          />
          <Route path="/alerts" element={<AlertsPage />} />
          <Route path="/logs" element={<ActivityLogPage />} />
          <Route
            path="/zones"
            element={
              <ProtectedRoute allowedRoles={['admin']}>
                <ZonesPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/cameras"
            element={
              <ProtectedRoute allowedRoles={['admin']}>
                <CamerasPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={['admin']}>
                <AdminPage />
              </ProtectedRoute>
            }
          />
        </Route>

        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  )
}

export default App
