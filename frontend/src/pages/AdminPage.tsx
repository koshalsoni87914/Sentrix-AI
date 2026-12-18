import { useCallback, useEffect, useState, type FormEvent } from 'react'

import { settingsApi, usersApi } from '../api/endpoints'
import { EmptyState, ErrorBanner, LoadingState } from '../components/ui'
import { useAuthStore } from '../store/authStore'
import type {
  NotificationChannel,
  NotificationSettingInput,
  Severity,
  User,
  UserRole,
} from '../types/api'
import { extractErrorMessage } from '../utils/helpers'

export function AdminPage() {
  const currentUser = useAuthStore((s) => s.user)

  const [users, setUsers] = useState<User[]>([])
  const [newEmail, setNewEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [newRole, setNewRole] = useState<UserRole>('security_operator')

  const [notifRules, setNotifRules] = useState<NotificationSettingInput[]>([])
  const [retentionDays, setRetentionDays] = useState(30)

  const [loading, setLoading] = useState(true)
  const [savingNotifs, setSavingNotifs] = useState(false)
  const [savingRetention, setSavingRetention] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const loadAdminData = useCallback(async () => {
    setError(null)
    try {
      const [userList, notifs, ret] = await Promise.all([
        usersApi.list(),
        settingsApi.listNotifications(),
        settingsApi.getRetention(),
      ])
      setUsers(userList)
      setNotifRules(
        notifs.map((n) => ({
          channel: n.channel,
          target: n.target,
          is_enabled: n.is_enabled,
          min_severity: n.min_severity,
        })),
      )
      setRetentionDays(ret.retention_days)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to load admin settings'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void loadAdminData()
  }, [loadAdminData])

  const handleCreateUser = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setNotice(null)
    try {
      await usersApi.create({
        email: newEmail.trim(),
        password: newPassword,
        role: newRole,
        is_active: true,
      })
      setNewEmail('')
      setNewPassword('')
      setNotice('User created')
      await loadAdminData()
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to create user'))
    }
  }

  const handleUpdateUser = async (userId: string, patch: { role?: UserRole; is_active?: boolean }) => {
    setError(null)
    try {
      const updated = await usersApi.update(userId, patch)
      setUsers((prev) => prev.map((u) => (u.id === userId ? updated : u)))
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update user'))
    }
  }

  const handleDeleteUser = async (userId: string) => {
    setError(null)
    try {
      await usersApi.remove(userId)
      setUsers((prev) => prev.filter((u) => u.id !== userId))
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to delete user'))
    }
  }

  const addNotifRule = (channel: NotificationChannel) => {
    setNotifRules((prev) => [
      ...prev,
      { channel, target: '', is_enabled: true, min_severity: 'medium' },
    ])
  }

  const handleSaveNotifs = async () => {
    setSavingNotifs(true)
    setError(null)
    setNotice(null)
    try {
      const cleaned = notifRules.filter((r) => r.target.trim().length > 0)
      const saved = await settingsApi.saveNotifications(cleaned)
      setNotifRules(
        saved.map((n) => ({
          channel: n.channel,
          target: n.target,
          is_enabled: n.is_enabled,
          min_severity: n.min_severity,
        })),
      )
      setNotice('Notification settings saved')
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to save notification settings'))
    } finally {
      setSavingNotifs(false)
    }
  }

  const handleSaveRetention = async (e: FormEvent) => {
    e.preventDefault()
    setSavingRetention(true)
    setError(null)
    setNotice(null)
    try {
      const saved = await settingsApi.updateRetention(retentionDays)
      setRetentionDays(saved.retention_days)
      setNotice(`Retention updated to ${saved.retention_days} days`)
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update retention setting'))
    } finally {
      setSavingRetention(false)
    }
  }

  if (loading) return <LoadingState label="Loading administration panel..." />

  return (
    <div className="space-y-6">
      {error && <ErrorBanner message={error} onRetry={() => void loadAdminData()} />}
      {notice && (
        <div className="rounded-lg bg-emerald-500/10 border border-emerald-500/30 px-4 py-2.5 text-xs text-emerald-300">
          {notice}
        </div>
      )}

      {/* Users & Roles */}
      <section className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
        <h2 className="text-base font-semibold text-slate-100">Users &amp; Roles</h2>

        <form onSubmit={handleCreateUser} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
          <input
            type="email"
            required
            value={newEmail}
            onChange={(e) => setNewEmail(e.target.value)}
            placeholder="operator@sentrix.ai"
            className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
          />
          <input
            type="password"
            required
            minLength={8}
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            placeholder="Password (min 8 chars)"
            className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
          />
          <select
            value={newRole}
            onChange={(e) => setNewRole(e.target.value as UserRole)}
            className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-xs text-slate-100"
          >
            <option value="admin">Admin</option>
            <option value="security_operator">Security Operator</option>
            <option value="viewer">Viewer</option>
          </select>
          <button
            type="submit"
            className="rounded-lg bg-cyan-600 hover:bg-cyan-500 px-4 py-2 text-xs font-medium text-white"
          >
            Add User
          </button>
        </form>

        {users.length === 0 ? (
          <EmptyState title="No users found" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-2 pr-4 font-medium">Email</th>
                  <th className="py-2 pr-4 font-medium">Role</th>
                  <th className="py-2 pr-4 font-medium">Active</th>
                  <th className="py-2 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {users.map((u) => (
                  <tr key={u.id}>
                    <td className="py-2.5 pr-4 text-slate-200">{u.email}</td>
                    <td className="py-2.5 pr-4">
                      <select
                        value={u.role}
                        onChange={(e) =>
                          void handleUpdateUser(u.id, { role: e.target.value as UserRole })
                        }
                        className="rounded bg-slate-950 border border-slate-700 px-2 py-1 text-xs text-slate-100"
                      >
                        <option value="admin">Admin</option>
                        <option value="security_operator">Security Operator</option>
                        <option value="viewer">Viewer</option>
                      </select>
                    </td>
                    <td className="py-2.5 pr-4">
                      <input
                        type="checkbox"
                        checked={u.is_active}
                        onChange={(e) =>
                          void handleUpdateUser(u.id, { is_active: e.target.checked })
                        }
                        className="rounded border-slate-700 bg-slate-950"
                      />
                    </td>
                    <td className="py-2.5 text-right">
                      <button
                        type="button"
                        disabled={u.id === currentUser?.id}
                        onClick={() => void handleDeleteUser(u.id)}
                        className="text-rose-400 hover:text-rose-300 disabled:opacity-30"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Notification Settings */}
        <section className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-slate-100">Notification Settings</h2>
            <div className="space-x-2">
              <button
                type="button"
                onClick={() => addNotifRule('telegram')}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
              >
                + Telegram
              </button>
              <button
                type="button"
                onClick={() => addNotifRule('email')}
                className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700"
              >
                + Email
              </button>
            </div>
          </div>

          {notifRules.length === 0 ? (
            <EmptyState
              title="No notification targets configured"
              description="Add a Telegram chat ID or email recipient above."
            />
          ) : (
            <div className="space-y-2.5">
              {notifRules.map((rule, idx) => (
                <div
                  key={`${rule.channel}-${idx}`}
                  className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center bg-slate-950 border border-slate-800 rounded-lg p-3"
                >
                  <select
                    value={rule.channel}
                    onChange={(e) =>
                      setNotifRules((prev) =>
                        prev.map((r, i) =>
                          i === idx ? { ...r, channel: e.target.value as NotificationChannel } : r,
                        ),
                      )
                    }
                    className="sm:col-span-2 rounded bg-slate-900 border border-slate-700 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="telegram">Telegram</option>
                    <option value="email">Email</option>
                  </select>

                  <input
                    type="text"
                    value={rule.target}
                    onChange={(e) =>
                      setNotifRules((prev) =>
                        prev.map((r, i) => (i === idx ? { ...r, target: e.target.value } : r)),
                      )
                    }
                    placeholder={rule.channel === 'telegram' ? 'Chat ID (e.g. -100123)' : 'security@company.com'}
                    className="sm:col-span-5 rounded bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-xs text-slate-100"
                  />

                  <select
                    value={rule.min_severity}
                    onChange={(e) =>
                      setNotifRules((prev) =>
                        prev.map((r, i) =>
                          i === idx ? { ...r, min_severity: e.target.value as Severity } : r,
                        ),
                      )
                    }
                    className="sm:col-span-2 rounded bg-slate-900 border border-slate-700 px-2 py-1.5 text-xs text-slate-100"
                  >
                    <option value="low">Low+</option>
                    <option value="medium">Medium+</option>
                    <option value="high">High</option>
                  </select>

                  <label className="sm:col-span-2 inline-flex items-center gap-1.5 text-xs text-slate-300">
                    <input
                      type="checkbox"
                      checked={rule.is_enabled}
                      onChange={(e) =>
                        setNotifRules((prev) =>
                          prev.map((r, i) => (i === idx ? { ...r, is_enabled: e.target.checked } : r)),
                        )
                      }
                      className="rounded border-slate-700 bg-slate-900"
                    />
                    Enabled
                  </label>

                  <button
                    type="button"
                    onClick={() => setNotifRules((prev) => prev.filter((_, i) => i !== idx))}
                    className="sm:col-span-1 text-xs text-rose-400 hover:text-rose-300 text-right"
                  >
                    Remove
                  </button>
                </div>
              ))}
            </div>
          )}

          <button
            type="button"
            disabled={savingNotifs}
            onClick={() => void handleSaveNotifs()}
            className="rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white"
          >
            {savingNotifs ? 'Saving...' : 'Save Notification Settings'}
          </button>
        </section>

        {/* Retention Setting */}
        <form
          onSubmit={handleSaveRetention}
          className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4 h-fit"
        >
          <h2 className="text-base font-semibold text-slate-100">Snapshot Retention</h2>
          <p className="text-xs text-slate-400">
            Configure how many days raw and annotated intrusion snapshots are kept in MinIO.
          </p>
          <div className="space-y-1">
            <label className="text-xs text-slate-400">Retention Period (days)</label>
            <input
              type="number"
              min={1}
              max={3650}
              value={retentionDays}
              onChange={(e) => setRetentionDays(Number(e.target.value))}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <button
            type="submit"
            disabled={savingRetention}
            className="w-full rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-4 py-2 text-xs font-medium text-white"
          >
            {savingRetention ? 'Saving...' : 'Save Retention'}
          </button>
        </form>
      </div>
    </div>
  )
}
