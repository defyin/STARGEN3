/**
 * Writing.tsx - settings panel for LangGraph writing configuration
 */

import { FormEvent, useEffect, useState } from 'react';
import { useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';

import writingService from '../api/services/writingService';
import { RootState } from '../store';

interface WritingConfigForm {
  graph_endpoint: string;
  graph_id: string;
  api_key: string;
  model: string;
  temperature: number;
  system_prompt: string;
  metadata: string;
}

const defaultForm: WritingConfigForm = {
  graph_endpoint: '',
  graph_id: '',
  api_key: '',
  model: '',
  temperature: 0.7,
  system_prompt: '',
  metadata: '{}',
};

const WritingSettings = () => {
  const { t } = useTranslation();
  const token = useSelector((state: RootState) => state.preference.token);
  const role = useSelector(
    (state: RootState) => state.preference.user?.role ?? 'user',
  );
  const [form, setForm] = useState<WritingConfigForm>(defaultForm);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    const fetchConfig = async () => {
      if (!token) {
        return;
      }
      setLoading(true);
      try {
        const response = await writingService.getConfig(token);
        if (!response.ok) {
          throw new Error('Failed to load writing config');
        }
        const payload = await response.json();
        const config = payload.config ?? {};
        if (isMounted) {
          setForm({
            graph_endpoint: config.graph_endpoint ?? '',
            graph_id: config.graph_id ?? '',
            api_key: config.api_key ?? '',
            model: config.model ?? '',
            temperature: Number(config.temperature ?? 0.7),
            system_prompt: config.system_prompt ?? '',
            metadata:
              typeof config.metadata === 'object'
                ? JSON.stringify(config.metadata, null, 2)
                : (config.metadata ?? '{}'),
          });
        }
      } catch (err) {
        console.error(err);
        if (isMounted) {
          setMessage(
            t(
              'settings.writing.loadError',
              'Unable to load writing configuration.',
            ),
          );
        }
      } finally {
        if (isMounted) {
          setLoading(false);
        }
      }
    };
    fetchConfig();
    return () => {
      isMounted = false;
    };
  }, [token, t]);

  const handleChange = (key: keyof WritingConfigForm, value: string) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (role !== 'admin') {
      return;
    }
    if (!token) {
      setMessage(
        t(
          'settings.writing.saveError',
          'Unable to save writing configuration.',
        ),
      );
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      let metadata;
      try {
        metadata = form.metadata ? JSON.parse(form.metadata) : {};
      } catch (err) {
        setMessage(
          t('settings.writing.metadataError', 'Metadata must be valid JSON.'),
        );
        setSaving(false);
        return;
      }

      const payload = {
        graph_endpoint: form.graph_endpoint,
        graph_id: form.graph_id,
        api_key: form.api_key,
        model: form.model,
        temperature: Number.isFinite(form.temperature)
          ? form.temperature
          : Number(form.temperature) || 0.7,
        system_prompt: form.system_prompt,
        metadata,
      };

      const response = await writingService.updateConfig(payload, token);
      if (!response.ok) {
        throw new Error('Failed to update writing config');
      }
      setMessage(t('settings.writing.saveSuccess', 'Configuration saved.'));
    } catch (err) {
      console.error(err);
      setMessage(
        t(
          'settings.writing.saveError',
          'Unable to save writing configuration.',
        ),
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="mt-6 space-y-4">
      <header>
        <h2 className="text-xl font-semibold text-gray-900 dark:text-white">
          {t('settings.writing.title', 'Writing configuration')}
        </h2>
        <p className="text-sm text-gray-500 dark:text-gray-300">
          {t(
            'settings.writing.subtitle',
            'Administrators can configure LangGraph endpoints used for writing mode.',
          )}
        </p>
      </header>
      <form className="space-y-4" onSubmit={handleSubmit}>
        <div className="grid gap-4 md:grid-cols-2">
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.endpoint', 'Graph endpoint')}
            <input
              value={form.graph_endpoint}
              onChange={(event) =>
                handleChange('graph_endpoint', event.target.value)
              }
              className="mt-1 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            />
          </label>
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.graphId', 'Graph ID')}
            <input
              value={form.graph_id}
              onChange={(event) => handleChange('graph_id', event.target.value)}
              className="mt-1 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            />
          </label>
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.apiKey', 'API key')}
            <input
              value={form.api_key}
              onChange={(event) => handleChange('api_key', event.target.value)}
              className="mt-1 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            />
          </label>
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.model', 'Model')}
            <input
              value={form.model}
              onChange={(event) => handleChange('model', event.target.value)}
              className="mt-1 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            />
          </label>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.temperature', 'Temperature')}
            <input
              type="number"
              step="0.01"
              value={form.temperature}
              onChange={(event) =>
                setForm((prev) => ({
                  ...prev,
                  temperature: Number(event.target.value),
                }))
              }
              className="mt-1 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            />
          </label>
          <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
            {t('settings.writing.systemPrompt', 'System prompt')}
            <textarea
              value={form.system_prompt}
              onChange={(event) =>
                handleChange('system_prompt', event.target.value)
              }
              className="mt-1 h-28 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
              disabled={role !== 'admin'}
            ></textarea>
          </label>
        </div>
        <label className="flex flex-col text-sm text-gray-700 dark:text-gray-200">
          {t('settings.writing.metadata', 'Metadata (JSON)')}
          <textarea
            value={form.metadata}
            onChange={(event) => handleChange('metadata', event.target.value)}
            className="mt-1 h-32 rounded-2xl border border-gray-300 bg-transparent px-3 py-2 text-sm focus:border-purple-400 focus:ring-2 focus:ring-purple-200 focus:outline-none dark:border-gray-700 dark:text-white"
            disabled={role !== 'admin'}
          ></textarea>
        </label>
        {message ? <p className="text-xs text-purple-500">{message}</p> : null}
        {role === 'admin' ? (
          <button
            type="submit"
            className="rounded-2xl bg-purple-500 px-4 py-2 text-sm font-semibold text-white transition hover:bg-purple-600 disabled:opacity-60"
            disabled={saving || loading}
          >
            {saving
              ? t('settings.writing.saving', 'Saving...')
              : t('settings.writing.save', 'Save configuration')}
          </button>
        ) : (
          <p className="text-xs text-gray-500 dark:text-gray-400">
            {t(
              'settings.writing.readOnly',
              'You can view the configuration but only administrators can modify it.',
            )}
          </p>
        )}
      </form>
    </section>
  );
};

export default WritingSettings;
