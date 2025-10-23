/**
 * opsService.ts - Operations API client
 */

import apiClient from '../client';
import endpoints from '../endpoints';

const opsService = {
  getEnv: (token: string | null): Promise<Response> =>
    apiClient.get(endpoints.OPS.ENV, token),
  updateEnv: (
    entries: Array<{ key: string; value?: string | null; remove?: boolean }>,
    token: string | null,
  ): Promise<Response> =>
    apiClient.put(endpoints.OPS.ENV, { entries }, token),
  listInstances: (token: string | null): Promise<Response> =>
    apiClient.get(endpoints.OPS.INSTANCES, token),
  createInstance: (
    payload: { filename: string; content: string },
    token: string | null,
  ): Promise<Response> =>
    apiClient.post(endpoints.OPS.INSTANCES, payload, token),
  readInstance: (filename: string, token: string | null): Promise<Response> =>
    apiClient.get(endpoints.OPS.INSTANCE(filename), token),
  updateInstance: (
    filename: string,
    payload: { content: string },
    token: string | null,
  ): Promise<Response> =>
    apiClient.put(endpoints.OPS.INSTANCE(filename), payload, token),
  deleteInstance: (filename: string, token: string | null): Promise<Response> =>
    apiClient.delete(endpoints.OPS.INSTANCE(filename), token),
  restartServer: (token: string | null): Promise<Response> =>
    apiClient.post(endpoints.OPS.RESTART, {}, token),
  getLogs: (token: string | null, limit = 200): Promise<Response> => {
    const query = limit ? `?limit=${encodeURIComponent(String(limit))}` : '';
    return apiClient.get(`${endpoints.OPS.LOGS}${query}`, token);
  },
};

export default opsService;
