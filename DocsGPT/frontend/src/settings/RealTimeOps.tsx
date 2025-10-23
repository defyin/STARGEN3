/**
 * RealTimeOps.tsx - realtime operations dashboard
 */

import React, { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSelector } from 'react-redux';

import opsService from '../api/services/opsService';
import Input from '../components/Input';
import Spinner from '../components/Spinner';
import { selectToken } from '../preferences/preferenceSlice';

type EnvRow = {
  id: string;
  key: string;
  value: string;
};

type InstanceSummary = {
  id: string;
  display_name: string;
  description: string;
  filename: string | null;
  metadata: Record<string, unknown> | null;
};

type InstanceEditorState = {
  visible: boolean;
  mode: 'create' | 'edit';
  filename: string;
  content: string;
  loading: boolean;
};

type LogEntry = {
  created: string;
  level: string;
  message: string;
  module?: string;
  name?: string;
};

const LOG_AUTO_REFRESH_INTERVAL = 5000;

const levelBadgeClass = (level: string): string => {
  switch (level.toUpperCase()) {
    case 'ERROR':
    case 'CRITICAL':
      return 'bg-red-500/15 text-red-600 dark:text-red-300 border border-red-400/40';
    case 'WARN':
    case 'WARNING':
      return 'bg-yellow-500/20 text-yellow-700 dark:text-yellow-200 border border-yellow-400/40';
    case 'DEBUG':
      return 'bg-slate-500/15 text-slate-600 dark:text-slate-300 border border-slate-400/40';
    default:
      return 'bg-blue-500/15 text-blue-600 dark:text-blue-200 border border-blue-400/40';
  }
};

const makeRowId = (seed = ''): string =>
  `${Date.now()}-${Math.random().toString(36).slice(2)}${seed}`;

const RealTimeOps: React.FC = () => {
  const { t } = useTranslation();
  const token = useSelector(selectToken);

  const [envRows, setEnvRows] = useState<EnvRow[]>([]);
  const [envLoading, setEnvLoading] = useState(false);

  const [instances, setInstances] = useState<InstanceSummary[]>([]);
  const [instancesLoading, setInstancesLoading] = useState(false);

  const [logEntries, setLogEntries] = useState<LogEntry[]>([]);
  const [logsLoading, setLogsLoading] = useState(false);
  const [autoRefresh, setAutoRefresh] = useState(true);

  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savingEnv, setSavingEnv] = useState(false);
  const [instanceEditor, setInstanceEditor] = useState<InstanceEditorState>({
    visible: false,
    mode: 'create',
    filename: '',
    content: '',
    loading: false,
  });

  const resetNotices = () => {
    setMessage(null);
    setError(null);
  };

  const loadEnv = React.useCallback(async () => {
    if (!token) {
      setEnvRows([]);
      setEnvLoading(false);
      return;
    }
    setEnvLoading(true);
    try {
      const response = await opsService.getEnv(token);
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const payload = await response.json();
      const rows: EnvRow[] = (payload.entries ?? []).map(
        (entry: { key: string; value: string }) => ({
          id: makeRowId(entry.key),
          key: entry.key,
          value: entry.value ?? '',
        }),
      );
      setEnvRows(rows);
    } catch (err) {
      setError(t('settings.ops.envLoadError', 'Failed to load environment.'));
      console.error(err);
    } finally {
      setEnvLoading(false);
    }
  }, [token, t]);

  useEffect(() => {
    void loadEnv();
  }, [loadEnv]);

  useEffect(() => {
    if (!token) {
      setInstances([]);
      return;
    }
    setInstancesLoading(true);
    const loadInstances = async () => {
      try {
        const response = await opsService.listInstances(token);
        if (!response.ok) {
          throw new Error(await response.text());
        }
        const payload = await response.json();
        setInstances(payload.instances ?? []);
      } catch (err) {
        setError(
          t('settings.ops.instanceLoadError', 'Failed to load instances.'),
        );
        console.error(err);
      } finally {
        setInstancesLoading(false);
      }
    };
    void loadInstances();
  }, [token, t]);

  const fetchLogs = React.useCallback(
    async (silent = false) => {
      if (!token) {
        setLogEntries([]);
        return;
      }
      if (!silent) {
        setLogsLoading(true);
      }
      try {
        const response = await opsService.getLogs(token, 200);
        if (!response.ok) {
          throw new Error(await response.text());
        }
        const payload = await response.json();
        setLogEntries(payload.logs ?? []);
      } catch (err) {
        if (!silent) {
          setError(
            t('settings.ops.logsLoadError', 'Failed to load realtime logs.'),
          );
        }
        console.error(err);
      } finally {
        if (!silent) {
          setLogsLoading(false);
        }
      }
    },
    [token, t],
  );

  useEffect(() => {
    if (!token) {
      setLogEntries([]);
      return;
    }
    void fetchLogs();
  }, [token, fetchLogs]);

  useEffect(() => {
    if (!token || !autoRefresh) {
      return;
    }
    const timer = setInterval(() => {
      void fetchLogs(true);
    }, LOG_AUTO_REFRESH_INTERVAL);
    return () => clearInterval(timer);
  }, [autoRefresh, token, fetchLogs]);

  const preparedEnvPayload = useMemo(
    () =>
      envRows.map((row) => ({
        key: row.key.trim(),
        value: row.value,
      })),
    [envRows],
  );

  const handleEnvValueChange = (id: string, value: string) => {
    resetNotices();
    setEnvRows((rows) =>
      rows.map((row) =>
        row.id === id
          ? {
              ...row,
              value,
            }
          : row,
      ),
    );
  };

  const handleSaveEnv = async () => {
    setSavingEnv(true);
    try {
      const response = await opsService.updateEnv(preparedEnvPayload, token);
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const payload = await response.json();
      const rows: EnvRow[] = (payload.entries ?? []).map(
        (entry: { key: string; value: string }) => ({
          id: makeRowId(entry.key),
          key: entry.key,
          value: entry.value ?? '',
        }),
      );
      setEnvRows(rows);
      setMessage(t('settings.ops.envSaved', 'Environment updated.'));
    } catch (err) {
      setError(t('settings.ops.envSaveError', 'Failed to update environment.'));
      console.error(err);
    } finally {
      setSavingEnv(false);
    }
  };

  const openInstanceEditor = async (
    mode: 'create' | 'edit',
    filename?: string | null,
  ) => {
    resetNotices();
    if (mode === 'create') {
      setInstanceEditor({
        visible: true,
        mode,
        filename: '',
        content: '# new instance\n',
        loading: false,
      });
      return;
    }
    if (!filename) {
      return;
    }
    setInstanceEditor({
      visible: true,
      mode,
      filename,
      content: '',
      loading: true,
    });
    try {
      const response = await opsService.readInstance(filename, token);
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const payload = await response.json();
      setInstanceEditor({
        visible: true,
        mode,
        filename: payload.filename ?? filename,
        content: payload.content ?? '',
        loading: false,
      });
    } catch (err) {
      setError(
        t('settings.ops.instanceLoadError', 'Failed to load instances.'),
      );
      console.error(err);
      setInstanceEditor({
        visible: false,
        mode: 'create',
        filename: '',
        content: '',
        loading: false,
      });
    }
  };

  const closeInstanceEditor = () => {
    setInstanceEditor({
      visible: false,
      mode: 'create',
      filename: '',
      content: '',
      loading: false,
    });
  };

  const handleInstanceSave = async () => {
    resetNotices();
    const { filename, content, mode } = instanceEditor;
    if (!filename.trim()) {
      setError(
        t(
          'settings.ops.instanceFilenameRequired',
          'Filename is required for instances.',
        ),
      );
      return;
    }
    const normalizedFilename = filename.trim();
    try {
      if (mode === 'create') {
        const response = await opsService.createInstance(
          {
            filename: normalizedFilename,
            content,
          },
          token,
        );
        if (!response.ok) {
          throw new Error(await response.text());
        }
        const payload = await response.json();
        setInstances(payload.instances ?? []);
        setMessage(
          t('settings.ops.instanceCreated', 'Instance created successfully.'),
        );
      } else {
        const response = await opsService.updateInstance(
          normalizedFilename,
          { content },
          token,
        );
        if (!response.ok) {
          throw new Error(await response.text());
        }
        const payload = await response.json();
        setInstances(payload.instances ?? []);
        setMessage(
          t('settings.ops.instanceUpdated', 'Instance updated successfully.'),
        );
      }
      closeInstanceEditor();
    } catch (err) {
      setError(
        t('settings.ops.instanceSaveError', 'Failed to save instance file.'),
      );
      console.error(err);
    }
  };

  const handleInstanceDelete = async (filename: string | null) => {
    resetNotices();
    if (!filename) {
      return;
    }
    const confirmed = window.confirm(
      t(
        'settings.ops.confirmDeleteInstance',
        'Delete this instance file? This action cannot be undone.',
      ),
    );
    if (!confirmed) {
      return;
    }
    try {
      const response = await opsService.deleteInstance(filename, token);
      if (!response.ok) {
        throw new Error(await response.text());
      }
      const payload = await response.json();
      setInstances(payload.instances ?? []);
      setMessage(
        t('settings.ops.instanceDeleted', 'Instance deleted successfully.'),
      );
    } catch (err) {
      setError(
        t('settings.ops.instanceDeleteError', 'Failed to delete instance.'),
      );
      console.error(err);
    }
  };

  const handleRestart = async () => {
    resetNotices();
    const confirmed = window.confirm(
      t(
        'settings.ops.confirmRestart',
        'Confirm restart? The server will shut down and should be relaunched by the process manager.',
      ),
    );
    if (!confirmed) {
      return;
    }
    try {
      const response = await opsService.restartServer(token);
      if (!response.ok) {
        throw new Error(await response.text());
      }
      setMessage(
        t(
          'settings.ops.restartTriggered',
          'Restart signal sent. The service will terminate shortly.',
        ),
      );
    } catch (err) {
      setError(
        t('settings.ops.restartError', 'Failed to send restart signal.'),
      );
      console.error(err);
    }
  };

  const formattedLogs = useMemo(
    () =>
      logEntries.map((entry) => {
        const timestamp = new Date(entry.created).toLocaleString();
        return {
          ...entry,
          timestamp,
        };
      }),
    [logEntries],
  );

  return (
    <div className="space-y-10">
      <div className="flex flex-col gap-3 rounded-2xl border border-gray-200 bg-white p-6 shadow-sm dark:border-gray-700 dark:bg-[#1f2230]">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold text-gray-900 dark:text-gray-100">
            {t('settings.ops.envTitle', 'Environment Configuration')}
          </h2>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => {
                resetNotices();
                void loadEnv();
              }}
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
            >
              {t('settings.ops.refreshEnv', 'Refresh')}
            </button>
            <button
              type="button"
              onClick={handleSaveEnv}
              disabled={savingEnv}
              className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:bg-indigo-400"
            >
              {savingEnv
                ? t('settings.ops.saving', 'Saving…')
                : t('settings.ops.saveEnv', 'Save changes')}
            </button>
          </div>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          {t(
            'settings.ops.envHint',
            'Update values in place; all keys from the .env file are listed below.',
          )}
        </p>
        {envLoading ? (
          <div className="flex items-center justify-center py-8">
            <Spinner />
          </div>
        ) : envRows.length > 0 ? (
          <div className="space-y-3">
            {envRows.map((row) => (
              <div
                key={row.id}
                className="flex flex-col gap-2 rounded-lg border border-gray-200 bg-white p-3 dark:border-gray-700 dark:bg-transparent md:flex-row md:items-center"
              >
                <span className="w-full truncate font-mono text-sm text-gray-600 dark:text-gray-300 md:w-64">
                  {row.key}
                </span>
                <Input
                  id={`env-value-${row.id}`}
                  name={`env-value-${row.id}`}
                  type="text"
                  placeholder={t('settings.ops.envValue', 'Value')}
                  value={row.value}
                  onChange={(event) =>
                    handleEnvValueChange(row.id, event.target.value)
                  }
                  className="flex-1"
                />
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-gray-300 p-6 text-center text-sm text-gray-500 dark:border-gray-700 dark:text-gray-400">
            {t('settings.ops.noEnv', 'No variables defined yet.')}
          </div>
        )}
      </div>

      <div className="flex flex-col gap-3 rounded-2xl border border-gray-200 bg-white p-6 shadow-sm dark:border-gray-700 dark:bg-[#1f2230]">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold text-gray-900 dark:text-gray-100">
            {t('settings.ops.instancesTitle', 'Deep Research Instances')}
          </h2>
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => openInstanceEditor('create')}
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
            >
              {t('settings.ops.addInstance', 'Add instance')}
            </button>
            <button
              type="button"
              onClick={() => {
                resetNotices();
                setInstancesLoading(true);
                opsService
                  .listInstances(token)
                  .then(async (response) => {
                    if (!response.ok) {
                      throw new Error(await response.text());
                    }
                    const payload = await response.json();
                    setInstances(payload.instances ?? []);
                  })
                  .catch((err) => {
                    setError(
                      t(
                        'settings.ops.instanceLoadError',
                        'Failed to load instances.',
                      ),
                    );
                    console.error(err);
                  })
                  .finally(() => setInstancesLoading(false));
              }}
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
            >
              {t('settings.ops.refresh', 'Refresh')}
            </button>
          </div>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          {t(
            'settings.ops.instancesHint',
            'Any YAML added here is immediately available in the writing workspace.',
          )}
        </p>
        {instancesLoading ? (
          <div className="flex items-center justify-center py-8">
            <Spinner />
          </div>
        ) : instances.length > 0 ? (
          <div className="space-y-3">
            {instances.map((item) => (
              <div
                key={`${item.id}-${item.filename}`}
                className="flex flex-col gap-2 rounded-lg border border-gray-200 p-4 dark:border-gray-700"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-base font-semibold text-gray-900 dark:text-gray-100">
                      {item.display_name || item.id}
                    </p>
                    <p className="text-sm text-gray-500 dark:text-gray-400">
                      {item.description || item.id}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-gray-300 px-2 py-0.5 text-xs text-gray-500 dark:border-gray-600 dark:text-gray-300">
                      {item.filename ?? '—'}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        openInstanceEditor(
                          'edit',
                          item.filename ?? `${item.id}.yaml`,
                        )
                      }
                      className="rounded-md border border-gray-300 px-3 py-1 text-sm text-gray-700 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
                    >
                      {t('settings.ops.edit', 'Edit')}
                    </button>
                    <button
                      type="button"
                      onClick={() => handleInstanceDelete(item.filename)}
                      className="rounded-md border border-red-400 px-3 py-1 text-sm text-red-500 transition hover:bg-red-50 dark:border-red-500 dark:text-red-300 dark:hover:bg-red-900/40"
                    >
                      {t('settings.ops.delete', 'Delete')}
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="rounded-lg border border-dashed border-gray-300 p-6 text-center text-sm text-gray-500 dark:border-gray-700 dark:text-gray-400">
            {t('settings.ops.noInstances', 'No instances found yet.')}
          </div>
        )}
      </div>

      <div className="flex flex-col gap-3 rounded-2xl border border-gray-200 bg-white p-6 shadow-sm dark:border-gray-700 dark:bg-[#1f2230]">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold text-gray-900 dark:text-gray-100">
            {t('settings.ops.logsTitle', 'Realtime Logs')}
          </h2>
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-sm text-gray-600 dark:text-gray-300">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(event) => setAutoRefresh(event.target.checked)}
              />
              {t('settings.ops.autoRefresh', 'Auto refresh')}
            </label>
            <button
              type="button"
              onClick={() => fetchLogs()}
              disabled={logsLoading}
              className="rounded-lg border border-gray-300 px-3 py-1.5 text-sm font-medium text-gray-700 transition hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-60 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
            >
              {logsLoading
                ? t('settings.ops.loadingLogs', 'Loading…')
                : t('settings.ops.refreshLogs', 'Refresh')}
            </button>
          </div>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400">
          {t(
            'settings.ops.logsHint',
            'Displays the latest application logs captured by the backend.',
          )}
        </p>
        <div className="rounded-lg border border-gray-200 bg-gray-50 dark:border-gray-700 dark:bg-[#111827]">
          {logsLoading && formattedLogs.length === 0 ? (
            <div className="flex items-center justify-center py-8">
              <Spinner />
            </div>
          ) : formattedLogs.length > 0 ? (
            <div className="max-h-80 overflow-auto text-sm">
              {formattedLogs.map((entry, index) => (
                <div
                  key={`${entry.created}-${index}`}
                  className="flex flex-col gap-1 border-b border-gray-200 px-4 py-3 last:border-b-0 dark:border-gray-700"
                >
                  <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500 dark:text-gray-400">
                    <span className={`rounded-full px-2 py-0.5 ${levelBadgeClass(entry.level)}`}>
                      {entry.level}
                    </span>
                    <span>{entry.timestamp}</span>
                    {entry.module && (
                      <span className="truncate text-gray-400 dark:text-gray-500">
                        {entry.module}
                      </span>
                    )}
                  </div>
                  <pre className="whitespace-pre-wrap break-words font-mono text-sm text-gray-800 dark:text-gray-100">
                    {entry.message}
                  </pre>
                </div>
              ))}
            </div>
          ) : (
            <div className="px-4 py-6 text-center text-sm text-gray-500 dark:text-gray-400">
              {t('settings.ops.noLogs', 'No log entries captured yet.')}
            </div>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-3 rounded-2xl border border-red-200 bg-red-50 p-6 shadow-sm dark:border-red-900 dark:bg-red-950/40">
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold text-red-700 dark:text-red-300">
            {t('settings.ops.restartTitle', 'Server restart')}
          </h2>
          <button
            type="button"
            onClick={handleRestart}
            className="rounded-lg bg-red-600 px-4 py-1.5 text-sm font-semibold text-white shadow-sm transition hover:bg-red-500"
          >
            {t('settings.ops.restartButton', 'Restart server')}
          </button>
        </div>
        <p className="text-sm text-red-700 dark:text-red-200">
          {t(
            'settings.ops.restartHint',
            'Use only when necessary. The process manager (or CLI) must restart the service after termination.',
          )}
        </p>
      </div>

      {(message || error) && (
        <div
          className={`rounded-lg border px-4 py-3 text-sm ${
            message
              ? 'border-green-300 bg-green-50 text-green-800 dark:border-green-900 dark:bg-green-900/40 dark:text-green-200'
              : 'border-red-300 bg-red-50 text-red-700 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200'
          }`}
        >
          {message || error}
        </div>
      )}

      {instanceEditor.visible && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4 py-6 backdrop-blur-sm">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-xl dark:border-gray-700 dark:bg-[#1f2230]">
            <div className="flex items-center justify-between border-b border-gray-200 px-6 py-4 dark:border-gray-700">
              <h3 className="text-lg font-semibold text-gray-900 dark:text-gray-100">
                {instanceEditor.mode === 'create'
                  ? t('settings.ops.createInstance', 'Create new instance')
                  : t('settings.ops.editInstance', 'Edit instance file')}
              </h3>
              <button
                type="button"
                onClick={closeInstanceEditor}
                className="rounded-full border border-gray-300 px-3 py-1 text-sm text-gray-600 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-300 dark:hover:bg-gray-700"
              >
                {t('settings.ops.close', 'Close')}
              </button>
            </div>
            <div className="flex flex-col gap-4 overflow-y-auto px-6 py-4">
              <Input
                id="instance-filename"
                name="instance-filename"
                type="text"
                placeholder={t('settings.ops.filename', 'Filename')}
                value={instanceEditor.filename}
                onChange={(event) =>
                  setInstanceEditor((prev) => ({
                    ...prev,
                    filename: event.target.value,
                  }))
                }
                disabled={instanceEditor.mode === 'edit'}
              />
              {instanceEditor.loading ? (
                <div className="flex items-center justify-center py-10">
                  <Spinner />
                </div>
              ) : (
                <textarea
                  className="h-[320px] w-full rounded-lg border border-gray-300 bg-gray-50 p-3 text-sm font-mono text-gray-800 dark:border-gray-700 dark:bg-[#111827] dark:text-gray-100"
                  value={instanceEditor.content}
                  onChange={(event) =>
                    setInstanceEditor((prev) => ({
                      ...prev,
                      content: event.target.value,
                    }))
                  }
                />
              )}
            </div>
            <div className="flex justify-end gap-3 border-t border-gray-200 px-6 py-4 dark:border-gray-700">
              <button
                type="button"
                onClick={closeInstanceEditor}
                className="rounded-lg border border-gray-300 px-4 py-1.5 text-sm font-medium text-gray-700 transition hover:bg-gray-100 dark:border-gray-600 dark:text-gray-200 dark:hover:bg-gray-700"
              >
                {t('settings.ops.cancel', 'Cancel')}
              </button>
              <button
                type="button"
                onClick={handleInstanceSave}
                className="rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-semibold text-white shadow-sm transition hover:bg-indigo-500"
              >
                {instanceEditor.mode === 'create'
                  ? t('settings.ops.create', 'Create')
                  : t('settings.ops.update', 'Update')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default RealTimeOps;
