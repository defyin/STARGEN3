/**
 * writingConversationSlice.ts - state management for writing conversations
 */

import { createAsyncThunk, createSlice, PayloadAction } from '@reduxjs/toolkit';

import writingService from '../api/services/writingService';
import { getConversations } from '../preferences/preferenceApi';
import { setConversations } from '../preferences/preferenceSlice';
import { RootState } from '../store';
import { Query, Status } from '../conversation/conversationModels';

export interface WritingConversationState {
  queries: Query[];
  status: Status;
  conversationId: string | null;
  error: string | null;
  selectedAgentId: string | null;
  pendingClarification: {
    question: string;
    index: number;
    agentId: string;
  } | null;
  activeTopic: string | null;
  clarificationResponses: string[];
}

const initialState: WritingConversationState = {
  queries: [],
  status: 'idle',
  conversationId: null,
  error: null,
  selectedAgentId: null,
  pendingClarification: null,
  activeTopic: null,
  clarificationResponses: [],
};

let abortController: AbortController | null = null;

export function abortWritingRun() {
  if (abortController) {
    abortController.abort();
    abortController = null;
  }
}

export const sendWritingMessage = createAsyncThunk<
  {
    conversationId: string;
    response: string;
    thought?: string;
    sources?: Query['sources'];
    tool_calls?: Query['tool_calls'];
    requiresClarification?: boolean;
    clarification?: {
      question: string;
      index: number;
      agent_id: string;
    } | null;
    metadata?: Record<string, unknown> | null;
  },
  {
    prompt: string;
    agentId?: string | null;
    overrides?: Record<string, unknown>;
  },
  { state: RootState }
>(
  'writing/sendMessage',
  async (
    { prompt, agentId, overrides = {} },
    { getState, dispatch, rejectWithValue },
  ) => {
    if (abortController) {
      abortController.abort();
    }
    abortController = new AbortController();
    const { signal } = abortController;
    const state = getState();
    const token = state.preference.token;
    const conversationId = state.writingConversation.conversationId;
    const fallbackAgentId =
      agentId ??
      state.writingConversation.selectedAgentId ??
      state.writingConversation.pendingClarification?.agentId ??
      null;

    const payloadOverrides: Record<string, unknown> = { ...overrides };

    const aggregatedClarifications =
      state.writingConversation.clarificationResponses;
    if (aggregatedClarifications.length > 0) {
      payloadOverrides.clarification_responses = aggregatedClarifications;
    }

    const researchPrompt = state.writingConversation.pendingClarification
      ? state.writingConversation.activeTopic ?? prompt
      : prompt;

    const requestPayload: Record<string, unknown> = {
      prompt: researchPrompt,
      agent_id: fallbackAgentId ?? undefined,
      overrides: payloadOverrides,
    };
    if (conversationId) {
      requestPayload.conversation_id = conversationId;
    }

    try {
      const response = await writingService.streamMessage(
        requestPayload,
        token,
        signal,
      );
      if (!response.ok) {
        const text = await response.text();
        return rejectWithValue(text || 'Writing service error');
      }
      if (!response.body) {
        return rejectWithValue('No response body');
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');

      let buffer = '';
      let streamEnded = false;

      let conversationIdFromStream = conversationId ?? '';
      let responseText = '';
      let finalThought = '';
      let finalSources: Query['sources'] = [];
      let finalMetadata: Record<string, unknown> | null = null;
      let requiresClarification = false;
      let clarificationPayload:
        | {
            question: string;
            index: number;
            agent_id: string;
          }
        | null = null;

      const progressLogs: string[] = [];

      while (!streamEnded) {
        const { done, value } = await reader.read();
        if (done) {
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        const events = buffer.split('\n\n');
        buffer = events.pop() ?? '';

        for (const event of events) {
          const trimmed = event.trim();
          if (!trimmed.startsWith('data:')) continue;

          const dataLine = trimmed
            .split('\n')
            .map((line) => line.replace(/^data:\s?/, ''))
            .join('');

          if (!dataLine) continue;

          let data: any;
          try {
            data = JSON.parse(dataLine);
          } catch (err) {
            continue;
          }

          switch (data.type) {
            case 'log': {
              if (typeof data.message === 'string') {
                const message = data.message.trim();
                if (message) {
                  progressLogs.push(message);
                  dispatch(
                    writingConversationSlice.actions.appendStreamingThought(
                      message,
                    ),
                  );
                }
              }
              break;
            }
            case 'answer': {
              if (typeof data.answer === 'string') {
                responseText += data.answer;
              }
              break;
            }
            case 'source': {
              if (Array.isArray(data.source)) {
                finalSources = data.source;
              }
              break;
            }
            case 'thought': {
              if (typeof data.thought === 'string') {
                finalThought = data.thought;
              }
              break;
            }
            case 'metadata': {
              if (data.metadata) {
                finalMetadata = data.metadata as Record<string, unknown>;
              }
              break;
            }
            case 'cancelled': {
              try {
                await reader.cancel();
              } catch (err) {
                /* swallow cancellation errors */
              }
              return rejectWithValue('aborted');
            }
            case 'id': {
              if (typeof data.id === 'string' && data.id) {
                conversationIdFromStream = data.id;
                dispatch(
                  writingConversationSlice.actions.setConversationId(data.id),
                );
              }
              break;
            }
            case 'clarification': {
              requiresClarification = true;
              if (typeof data.question === 'string') {
                responseText = data.question;
              }
              clarificationPayload = {
                question: typeof data.question === 'string' ? data.question : '',
                index:
                  typeof data.index === 'number'
                    ? data.index
                    : Number.parseInt(data.index ?? '0', 10) || 0,
                agent_id:
                  typeof data.agent_id === 'string'
                    ? data.agent_id
                    : fallbackAgentId ?? '',
              };
              break;
            }
            case 'error': {
              const message =
                typeof data.error === 'string'
                  ? data.error
                  : 'Writing service error';
              try {
                await reader.cancel();
              } catch (err) {
                /* swallow cancellation errors */
              }
              return rejectWithValue(message);
            }
            case 'end': {
              streamEnded = true;
              break;
            }
            default:
              break;
          }
        }

        if (streamEnded) {
          break;
        }
      }

      if (!finalThought && progressLogs.length > 0) {
        finalThought = progressLogs.join('\n');
      }

      if (!conversationIdFromStream) {
        conversationIdFromStream = conversationId ?? '';
      }

      try {
        const conversations = await getConversations(token);
        dispatch(setConversations(conversations));
      } catch (error) {
        console.error(
          'Failed to refresh conversations after writing run',
          error,
        );
      }

      const normalizedResponse = responseText ? responseText.trim() : '';
      const normalizedThought = finalThought ? finalThought.trim() : finalThought;

      return {
        conversationId: conversationIdFromStream,
        response: normalizedResponse,
        thought: normalizedThought,
        sources: finalSources ?? [],
        tool_calls: [] as Query['tool_calls'],
        requiresClarification,
        clarification: clarificationPayload,
        metadata: finalMetadata,
      };
    } catch (error: any) {
      if (error?.name === 'AbortError') {
        return rejectWithValue('aborted');
      }
      return rejectWithValue(error?.message ?? 'Network error');
    } finally {
      abortController = null;
    }
  },
);

const writingConversationSlice = createSlice({
  name: 'writingConversation',
  initialState,
  reducers: {
    clearWritingHistory: (state) => {
      state.queries = [];
      state.status = 'idle';
      state.conversationId = null;
      state.error = null;
      state.pendingClarification = null;
      state.activeTopic = null;
      state.clarificationResponses = [];
    },
    setConversationId(state, action: PayloadAction<string | null>) {
      state.conversationId = action.payload;
    },
    appendPrompt(state, action: PayloadAction<string>) {
      state.queries.push({ prompt: action.payload });
    },
    setOpeningMessage(state, action: PayloadAction<string | null>) {
      if (state.queries.length === 0 && action.payload) {
        state.queries.push({ prompt: '', response: action.payload });
        state.pendingClarification = null;
        state.activeTopic = null;
        state.clarificationResponses = [];
      }
    },
    setStatus(state, action: PayloadAction<Status>) {
      state.status = action.payload;
    },
    appendStreamingThought(state, action: PayloadAction<string>) {
      const lastQuery = state.queries[state.queries.length - 1];
      if (!lastQuery) return;
      const fragment = action.payload?.trim();
      if (!fragment) return;
      if (lastQuery.thought && lastQuery.thought.length > 0) {
        lastQuery.thought = `${lastQuery.thought}\n${fragment}`;
      } else {
        lastQuery.thought = fragment;
      }
    },
    setSelectedAgentId(state, action: PayloadAction<string | null>) {
      state.selectedAgentId = action.payload;
      state.pendingClarification = null;
      state.activeTopic = null;
      state.clarificationResponses = [];
    },
    hydrateFromHistory(
      state,
      action: PayloadAction<{
        conversationId: string | null;
        queries: Query[];
      }>,
    ) {
      state.conversationId = action.payload.conversationId;
      state.queries = action.payload.queries ?? [];
      state.status = 'idle';
      state.error = null;
      state.pendingClarification = null;
      state.activeTopic = null;
      state.clarificationResponses = [];
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(sendWritingMessage.pending, (state, action) => {
        state.status = 'loading';
        state.error = null;
        if (action.meta.arg.prompt) {
          state.queries.push({
            prompt: action.meta.arg.prompt,
          });
        }

        const userInput = action.meta.arg.prompt ?? '';
        const trimmedInput = userInput.trim();
        const isClarification = Boolean(state.pendingClarification);
        if (isClarification) {
          const clarificationAnswer =
            trimmedInput.length > 0 ? trimmedInput : '（无额外信息）';
          state.clarificationResponses = [
            ...state.clarificationResponses,
            clarificationAnswer,
          ];
        } else {
          state.activeTopic = trimmedInput || null;
          state.clarificationResponses = [];
        }
      })
      .addCase(sendWritingMessage.fulfilled, (state, action) => {
        state.status = 'idle';
        state.error = null;
        state.conversationId = action.payload.conversationId;
        const lastQuery = state.queries[state.queries.length - 1];
        if (lastQuery) {
          lastQuery.response = action.payload.response;
          lastQuery.thought = action.payload.thought;
          lastQuery.sources = action.payload.sources ?? [];
          lastQuery.tool_calls = action.payload.tool_calls ?? [];
        }
        if (action.payload.requiresClarification) {
          const clarification = action.payload.clarification;
          if (clarification) {
            state.pendingClarification = {
              question: clarification.question,
              index: clarification.index,
              agentId: clarification.agent_id,
            };
          }
        } else {
          state.pendingClarification = null;
          state.clarificationResponses = [];
        }
      })
      .addCase(sendWritingMessage.rejected, (state, action) => {
        if (action.payload === 'aborted') {
          state.status = 'idle';
          state.error = null;
          return;
        }
        state.status = 'failed';
        const resolvedError =
          (action.payload as string) ?? action.error.message ?? 'Unknown error';
        state.error = resolvedError;
        const lastQuery = state.queries[state.queries.length - 1];
        if (lastQuery) {
          lastQuery.error = resolvedError;
        }
        state.pendingClarification = null;
      });
  },
});

export const {
  clearWritingHistory,
  setConversationId,
  appendPrompt,
  hydrateFromHistory,
  setSelectedAgentId,
  setOpeningMessage,
  setStatus,
} = writingConversationSlice.actions;
export default writingConversationSlice.reducer;

export const selectWritingConversation = (state: RootState) =>
  state.writingConversation;
