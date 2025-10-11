/**
 * writingService.ts - API client for writing workflows
 */

import apiClient from '../client';
import endpoints from '../endpoints';

const writingService = {
  getAgents: (token: string | null): Promise<Response> =>
    apiClient.get(endpoints.WRITING.AGENTS, token),
  getConfig: (token: string | null): Promise<Response> =>
    apiClient.get(endpoints.WRITING.CONFIG, token),

  updateConfig: (
    data: Record<string, unknown>,
    token: string | null,
  ): Promise<Response> => apiClient.put(endpoints.WRITING.CONFIG, data, token),

  sendMessage: (
    data: Record<string, unknown>,
    token: string | null,
  ): Promise<Response> =>
    apiClient.post(endpoints.WRITING.MESSAGE, data, token),
  streamMessage: (
    data: Record<string, unknown>,
    token: string | null,
    signal?: AbortSignal,
  ): Promise<Response> =>
    apiClient.post(endpoints.WRITING.STREAM, data, token, {}, signal),
};

export default writingService;
