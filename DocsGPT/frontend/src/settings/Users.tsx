import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSelector } from 'react-redux';

import authService from '../api/services/authService';
import { selectToken } from '../preferences/preferenceSlice';

interface UserRecord {
  user_id: string;
  username: string;
  role: 'admin' | 'user';
  created_at?: string | null;
  updated_at?: string | null;
}

const formatDate = (value?: string | null) => {
  if (!value) return '-';
  try {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return value;
    return date.toLocaleString();
  } catch (error) {
    return value;
  }
};

export default function Users() {
  const { t } = useTranslation();
  const token = useSelector(selectToken);
  const [users, setUsers] = useState<UserRecord[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<'admin' | 'user'>('user');
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadUsers = useCallback(async () => {
    if (!token) {
      setUsers([]);
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const response = await authService.listUsers(token);
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          payload?.message ||
            t('settings.users.fetchError', 'Failed to load users'),
        );
        setUsers([]);
        return;
      }
      setUsers(payload?.users ?? []);
    } catch (err) {
      console.error(err);
      setError(t('settings.users.fetchError', 'Failed to load users'));
    } finally {
      setIsLoading(false);
    }
  }, [t, token]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const sortedUsers = useMemo(() => {
    return users
      .slice()
      .sort((a, b) => {
        const nameA = a?.username ?? '';
        const nameB = b?.username ?? '';

        if (!nameA && !nameB) {
          return 0;
        }

        return nameA.localeCompare(nameB, undefined, {
          sensitivity: 'base',
        });
      });
  }, [users]);

  const handleCreateUser = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!token) return;
    setIsSubmitting(true);
    setError(null);
    try {
      const response = await authService.createUser(
        { username: username.trim(), password, role },
        token,
      );
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          payload?.message ||
            t('settings.users.createError', 'Unable to create user'),
        );
        return;
      }
      setUsername('');
      setPassword('');
      setRole('user');
      setUsers((prev) => [...prev, payload.user]);
    } catch (err) {
      console.error(err);
      setError(t('settings.users.createError', 'Unable to create user'));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRoleChange = async (
    userId: string,
    nextRole: 'admin' | 'user',
  ) => {
    if (!token) return;
    try {
      const response = await authService.updateUser(
        userId,
        { role: nextRole },
        token,
      );
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          payload?.message ||
            t('settings.users.updateError', 'Unable to update user'),
        );
        return;
      }
      setUsers((prev) =>
        prev.map((user) =>
          user.user_id === userId
            ? { ...user, role: nextRole, updated_at: payload.user?.updated_at }
            : user,
        ),
      );
    } catch (err) {
      console.error(err);
      setError(t('settings.users.updateError', 'Unable to update user'));
    }
  };

  const handleResetPassword = async (userId: string, username: string) => {
    if (!token) return;
    const newPassword = window.prompt(
      t('settings.users.resetPrompt', 'Enter new password for {{username}}', {
        username,
      }) ?? '',
    );
    if (!newPassword) return;
    try {
      const response = await authService.updateUser(
        userId,
        { password: newPassword },
        token,
      );
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          payload?.message ||
            t('settings.users.updateError', 'Unable to update user'),
        );
        return;
      }
      setUsers((prev) =>
        prev.map((user) =>
          user.user_id === userId
            ? { ...user, updated_at: payload.user?.updated_at }
            : user,
        ),
      );
    } catch (err) {
      console.error(err);
      setError(t('settings.users.updateError', 'Unable to update user'));
    }
  };

  const handleDeleteUser = async (userId: string) => {
    if (!token) return;
    const target = users.find((u) => u.user_id === userId);
    if (target?.username === 'admin') {
      setError(
        t(
          'settings.users.deleteAdminError',
          'Cannot delete the default admin user',
        ),
      );
      return;
    }

    if (
      !window.confirm(t('settings.users.deleteConfirm', 'Delete this user?'))
    ) {
      return;
    }
    try {
      const response = await authService.deleteUser(userId, token);
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(
          payload?.message ||
            t('settings.users.deleteError', 'Unable to delete user'),
        );
        return;
      }
      setUsers((prev) => prev.filter((user) => user.user_id !== userId));
    } catch (err) {
      console.error(err);
      setError(t('settings.users.deleteError', 'Unable to delete user'));
    }
  };

  return (
    <div className="mt-6 space-y-8">
      <section className="dark:bg-chinese-black rounded-3xl border border-gray-200 p-6 shadow-sm dark:border-gray-700">
        <h2 className="text-eerie-black text-lg font-semibold dark:text-white">
          {t('settings.users.createTitle', 'Create user')}
        </h2>
        <p className="mt-1 text-sm text-gray-500 dark:text-gray-300">
          {t(
            'settings.users.createSubtitle',
            'Generate new accounts for teammates and set their privileges.',
          )}
        </p>
        <form
          className="mt-4 grid gap-4 md:grid-cols-3"
          onSubmit={handleCreateUser}
        >
          <div className="flex flex-col gap-2">
            <label className="text-sm font-medium text-gray-700 dark:text-gray-200">
              {t('auth.username', 'Username')}
            </label>
            <input
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              required
              className="dark:bg-space-cadet rounded-2xl border border-gray-300 px-4 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              placeholder={t(
                'settings.users.usernamePlaceholder',
                'e.g. alice',
              )}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label className="text-sm font-medium text-gray-700 dark:text-gray-200">
              {t('auth.password', 'Password')}
            </label>
            <input
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
              type="password"
              className="dark:bg-space-cadet rounded-2xl border border-gray-300 px-4 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              placeholder={t(
                'settings.users.passwordPlaceholder',
                'Temporary password',
              )}
            />
          </div>
          <div className="flex flex-col gap-2">
            <label className="text-sm font-medium text-gray-700 dark:text-gray-200">
              {t('settings.users.role', 'Role')}
            </label>
            <select
              value={role}
              onChange={(event) =>
                setRole(event.target.value as 'admin' | 'user')
              }
              className="dark:bg-space-cadet rounded-2xl border border-gray-300 px-4 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
            >
              <option value="user">
                {t('settings.users.roleUser', 'Standard user')}
              </option>
              <option value="admin">
                {t('settings.users.roleAdmin', 'Administrator')}
              </option>
            </select>
          </div>
          <div className="md:col-span-3">
            <button
              type="submit"
              disabled={isSubmitting}
              className="bg-purple-30 rounded-2xl px-6 py-2 text-sm font-semibold text-white transition hover:bg-[#6F3FD1] disabled:cursor-not-allowed disabled:opacity-70"
            >
              {isSubmitting
                ? t('settings.users.creating', 'Creating...')
                : t('settings.users.createButton', 'Create user')}
            </button>
          </div>
        </form>
        {error ? (
          <div className="bg-rosso-corsa/10 text-rosso-corsa dark:bg-rosso-corsa/20 mt-4 rounded-2xl px-4 py-2 text-sm">
            {error}
          </div>
        ) : null}
      </section>

      <section className="dark:bg-chinese-black rounded-3xl border border-gray-200 p-6 shadow-sm dark:border-gray-700">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-eerie-black text-lg font-semibold dark:text-white">
              {t('settings.users.listTitle', 'Existing users')}
            </h2>
            <p className="mt-1 text-sm text-gray-500 dark:text-gray-300">
              {t(
                'settings.users.listSubtitle',
                'Manage access levels and reset credentials.',
              )}
            </p>
          </div>
          <button
            onClick={loadUsers}
            className="rounded-2xl border border-gray-200 px-4 py-2 text-xs font-medium text-gray-600 transition hover:bg-gray-100 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-[#28292E]"
          >
            {t('settings.users.refresh', 'Refresh')}
          </button>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="min-w-full divide-y divide-gray-200 text-sm dark:divide-gray-700">
            <thead className="dark:bg-space-cadet bg-gray-50">
              <tr>
                <th className="px-4 py-3 text-left font-medium text-gray-500 dark:text-gray-300">
                  {t('auth.username', 'Username')}
                </th>
                <th className="px-4 py-3 text-left font-medium text-gray-500 dark:text-gray-300">
                  {t('settings.users.role', 'Role')}
                </th>
                <th className="px-4 py-3 text-left font-medium text-gray-500 dark:text-gray-300">
                  {t('settings.users.createdAt', 'Created')}
                </th>
                <th className="px-4 py-3 text-left font-medium text-gray-500 dark:text-gray-300">
                  {t('settings.users.updatedAt', 'Updated')}
                </th>
                <th className="px-4 py-3 text-right font-medium text-gray-500 dark:text-gray-300">
                  {t('settings.users.actions', 'Actions')}
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-200 dark:divide-gray-700">
              {isLoading ? (
                <tr>
                  <td
                    colSpan={5}
                    className="px-4 py-6 text-center text-gray-500 dark:text-gray-300"
                  >
                    {t('settings.users.loading', 'Loading users...')}
                  </td>
                </tr>
              ) : sortedUsers.length === 0 ? (
                <tr>
                  <td
                    colSpan={5}
                    className="px-4 py-6 text-center text-gray-500 dark:text-gray-300"
                  >
                    {t('settings.users.empty', 'No users found')}
                  </td>
                </tr>
              ) : (
                sortedUsers.map((account) => (
                  <tr key={account.user_id}>
                    <td className="px-4 py-3 text-gray-800 dark:text-gray-100">
                      {account.username}
                    </td>
                    <td className="px-4 py-3">
                      <select
                        value={account.role}
                        onChange={(event) =>
                          handleRoleChange(
                            account.user_id,
                            event.target.value as 'admin' | 'user',
                          )
                        }
                        disabled={account.username === 'admin'}
                        className="dark:bg-space-cadet rounded-xl border border-gray-200 px-3 py-1 text-sm text-gray-700 focus:border-purple-300 focus:ring-2 focus:ring-purple-200 focus:outline-none disabled:cursor-not-allowed disabled:bg-gray-100 dark:border-gray-700 dark:text-white"
                      >
                        <option value="user">
                          {t('settings.users.roleUser', 'Standard user')}
                        </option>
                        <option value="admin">
                          {t('settings.users.roleAdmin', 'Administrator')}
                        </option>
                      </select>
                    </td>
                    <td className="px-4 py-3 text-gray-600 dark:text-gray-300">
                      {formatDate(account.created_at)}
                    </td>
                    <td className="px-4 py-3 text-gray-600 dark:text-gray-300">
                      {formatDate(account.updated_at)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="flex justify-end gap-2">
                        <button
                          onClick={() =>
                            handleResetPassword(
                              account.user_id,
                              account.username,
                            )
                          }
                          className="rounded-xl border border-gray-200 px-3 py-1 text-xs font-medium text-gray-600 transition hover:bg-gray-100 dark:border-gray-700 dark:text-gray-200 dark:hover:bg-[#28292E]"
                        >
                          {t('settings.users.resetPassword', 'Reset password')}
                        </button>
                        <button
                          onClick={() => handleDeleteUser(account.user_id)}
                          disabled={account.username === 'admin'}
                          className="border-rosso-corsa text-rosso-corsa hover:bg-rosso-corsa rounded-xl border px-3 py-1 text-xs font-medium transition hover:text-white disabled:cursor-not-allowed disabled:opacity-60"
                        >
                          {t('settings.users.delete', 'Delete')}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
