/**
 * preferenceSlice.ts - 业务逻辑处理
 * 功能：业务逻辑处理，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

import {
  createListenerMiddleware,
  createSlice,
  isAnyOf,
  PayloadAction,
} from '@reduxjs/toolkit';

import { Agent } from '../agents/types';
import { ActiveState, Doc } from '../models/misc';
import { RootState } from '../store';
import { setLocalApiKey, setLocalRecentDocs } from './preferenceApi';

export interface Preference {
  apiKey: string;
  prompt: { name: string; id: string; type: string };
  chunks: string;
  token_limit: number;
  selectedDocs: Doc[] | null;
  sourceDocs: Doc[] | null;
  embeddingsName: string;
  conversations: {
    data: { name: string; id: string }[] | null;
    loading: boolean;
  };
  token: string | null;
  user: { user_id: string; username: string; role: string } | null;
  modalState: ActiveState;
  paginatedDocuments: Doc[] | null;
  agents: Agent[] | null;
  sharedAgents: Agent[] | null;
  selectedAgent: Agent | null;
}

const storedUser = localStorage.getItem('authUser');

const initialState: Preference = {
  apiKey: 'xxx',
  prompt: { name: 'default', id: 'default', type: 'public' },
  chunks: '2',
  token_limit: 2000,
  selectedDocs: [
    {
      id: 'default',
      name: 'default',
      type: 'remote',
      date: 'default',
      model: 'openai_text-embedding-ada-002',
      retriever: 'classic',
    },
  ] as Doc[],
  sourceDocs: null,
  embeddingsName:
    import.meta.env.VITE_EMBEDDINGS_NAME ?? '',
  conversations: {
    data: null,
    loading: false,
  },
  token: localStorage.getItem('authToken') || null,
  user: storedUser ? JSON.parse(storedUser) : null,
  modalState: 'INACTIVE',
  paginatedDocuments: null,
  agents: null,
  sharedAgents: null,
  selectedAgent: null,
};

export const prefSlice = createSlice({
  name: 'preference',
  initialState,
  reducers: {
    setApiKey: (state, action) => {
      state.apiKey = action.payload;
    },
    setSelectedDocs: (state, action) => {
      state.selectedDocs = action.payload;
    },
    setSourceDocs: (state, action) => {
      state.sourceDocs = action.payload;
    },
    setEmbeddingsName: (state, action) => {
      state.embeddingsName = action.payload;
    },
    setPaginatedDocuments: (state, action) => {
      state.paginatedDocuments = action.payload;
    },
    setConversations: (state, action) => {
      state.conversations = action.payload;
    },
    setToken: (state, action) => {
      state.token = action.payload;
    },
    setUser: (
      state,
      action: PayloadAction<{
        user_id: string;
        username: string;
        role: string;
      } | null>,
    ) => {
      state.user = action.payload;
    },
    clearAuthState: (state) => {
      state.token = null;
      state.user = null;
    },
    setPrompt: (state, action) => {
      state.prompt = action.payload;
    },
    setChunks: (state, action) => {
      state.chunks = action.payload;
    },
    setTokenLimit: (state, action) => {
      state.token_limit = action.payload;
    },
    setModalStateDeleteConv: (state, action: PayloadAction<ActiveState>) => {
      state.modalState = action.payload;
    },
    setAgents: (state, action) => {
      state.agents = action.payload;
    },
    setSharedAgents: (state, action) => {
      state.sharedAgents = action.payload;
    },
    setSelectedAgent: (state, action) => {
      state.selectedAgent = action.payload;
    },
  },
});

export const {
  setApiKey,
  setSelectedDocs,
  setSourceDocs,
  setEmbeddingsName,
  setConversations,
  setToken,
  setUser,
  clearAuthState,
  setPrompt,
  setChunks,
  setTokenLimit,
  setModalStateDeleteConv,
  setPaginatedDocuments,
  setAgents,
  setSharedAgents,
  setSelectedAgent,
} = prefSlice.actions;
export default prefSlice.reducer;

export const prefListenerMiddleware = createListenerMiddleware();
prefListenerMiddleware.startListening({
  matcher: isAnyOf(setApiKey),
  effect: (action, listenerApi) => {
    setLocalApiKey((listenerApi.getState() as RootState).preference.apiKey);
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setSelectedDocs),
  effect: (action, listenerApi) => {
    const state = listenerApi.getState() as RootState;
    setLocalRecentDocs(state.preference.selectedDocs ?? null, state.preference.token);
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setPrompt),
  effect: (action, listenerApi) => {
    localStorage.setItem(
      'STARGENPrompt',
      JSON.stringify((listenerApi.getState() as RootState).preference.prompt),
    );
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setToken),
  effect: (action, listenerApi) => {
    const token = (listenerApi.getState() as RootState).preference.token;
    if (token) {
      localStorage.setItem('authToken', token);
    } else {
      localStorage.removeItem('authToken');
    }
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setUser, clearAuthState),
  effect: (action, listenerApi) => {
    const user = (listenerApi.getState() as RootState).preference.user;
    if (user) {
      localStorage.setItem('authUser', JSON.stringify(user));
    } else {
      localStorage.removeItem('authUser');
    }
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setChunks),
  effect: (action, listenerApi) => {
    localStorage.setItem(
      'STARGENChunks',
      JSON.stringify((listenerApi.getState() as RootState).preference.chunks),
    );
  },
});

prefListenerMiddleware.startListening({
  matcher: isAnyOf(setTokenLimit),
  effect: (action, listenerApi) => {
    localStorage.setItem(
      'STARGENTokenLimit',
      JSON.stringify(
        (listenerApi.getState() as RootState).preference.token_limit,
      ),
    );
  },
});

export const selectApiKey = (state: RootState) => state.preference.apiKey;
export const selectApiKeyStatus = (state: RootState) =>
  !!state.preference.apiKey;
export const selectSelectedDocsStatus = (state: RootState) =>
  !!state.preference.selectedDocs;
export const selectSourceDocs = (state: RootState) =>
  state.preference.sourceDocs;
export const selectEmbeddingsName = (state: RootState) =>
  state.preference.embeddingsName;
export const selectModalStateDeleteConv = (state: RootState) =>
  state.preference.modalState;
export const selectSelectedDocs = (state: RootState) =>
  state.preference.selectedDocs;
export const selectConversations = (state: RootState) =>
  state.preference.conversations;
export const selectConversationId = (state: RootState) =>
  state.conversation.conversationId;
export const selectToken = (state: RootState) => state.preference.token;
export const selectUser = (state: RootState) => state.preference.user;
export const selectUserRole = (state: RootState) => state.preference.user?.role;
export const selectPrompt = (state: RootState) => state.preference.prompt;
export const selectChunks = (state: RootState) => state.preference.chunks;
export const selectTokenLimit = (state: RootState) =>
  state.preference.token_limit;
export const selectPaginatedDocuments = (state: RootState) =>
  state.preference.paginatedDocuments;
export const selectAgents = (state: RootState) => state.preference.agents;
export const selectSharedAgents = (state: RootState) =>
  state.preference.sharedAgents;
export const selectSelectedAgent = (state: RootState) =>
  state.preference.selectedAgent;
