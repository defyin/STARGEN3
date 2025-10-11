/**
 * conversationService.ts - 业务逻辑处理
 * 功能：业务逻辑处理，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

import apiClient from '../client';
import endpoints from '../endpoints';

const conversationService = {
  answer: (
    data: any,
    token: string | null,
    signal: AbortSignal,
  ): Promise<any> =>
    apiClient.post(endpoints.CONVERSATION.ANSWER, data, token, {}, signal),
  answerStream: (
    data: any,
    token: string | null,
    signal: AbortSignal,
  ): Promise<any> =>
    apiClient.post(
      endpoints.CONVERSATION.ANSWER_STREAMING,
      data,
      token,
      {},
      signal,
    ),
  search: (data: any, token: string | null): Promise<any> =>
    apiClient.post(endpoints.CONVERSATION.SEARCH, data, token, {}),
  feedback: (data: any, token: string | null): Promise<any> =>
    apiClient.post(endpoints.CONVERSATION.FEEDBACK, data, token, {}),
  getConversation: (id: string, token: string | null): Promise<any> =>
    apiClient.get(endpoints.CONVERSATION.CONVERSATION(id), token, {}),
  getConversations: (token: string | null): Promise<any> =>
    apiClient.get(endpoints.CONVERSATION.CONVERSATIONS, token, {}),
  shareConversation: (
    isPromptable: boolean,
    data: any,
    token: string | null,
  ): Promise<any> =>
    apiClient.post(
      endpoints.CONVERSATION.SHARE_CONVERSATION(isPromptable),
      data,
      token,
      {},
    ),
  getSharedConversation: (
    identifier: string,
    token: string | null,
  ): Promise<any> =>
    apiClient.get(
      endpoints.CONVERSATION.SHARED_CONVERSATION(identifier),
      token,
      {},
    ),
  delete: (id: string, data: any, token: string | null): Promise<any> =>
    apiClient.post(endpoints.CONVERSATION.DELETE(id), data, token, {}),
  deleteAll: (token: string | null): Promise<any> =>
    apiClient.get(endpoints.CONVERSATION.DELETE_ALL, token, {}),
  update: (data: any, token: string | null): Promise<any> =>
    apiClient.post(endpoints.CONVERSATION.UPDATE, data, token, {}),
};

export default conversationService;
