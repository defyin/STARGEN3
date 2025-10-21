/**
 * WritingConversation.tsx - LangGraph writing workspace reusing primary chat UI
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useDispatch, useSelector } from 'react-redux';
import { useTranslation } from 'react-i18next';

import writingService from '../api/services/writingService';
import RobotIcon from '../assets/robot.svg';
import AgentSelectPopup from '../components/AgentSelectPopup';
import MessageInput from '../components/MessageInput';
import ConversationMessages from '../conversation/ConversationMessages';
import SharedAgentCard from '../agents/SharedAgentCard';
import type { Agent } from '../agents/types';
import {
  sendWritingMessage,
  selectWritingConversation,
  setSelectedAgentId,
  setOpeningMessage,
  setStatus,
  abortWritingRun,
} from './writingConversationSlice';
import { AppDispatch } from '../store';
import { selectToken } from '../preferences/preferenceSlice';

type WritingAgentDescriptor = {
  id: string;
  name: string;
  description?: string;
  tags?: string[];
  metadata?: Record<string, unknown> | null;
};

const WritingConversation = () => {
  const { t } = useTranslation();
  const dispatch = useDispatch<AppDispatch>();

  const { queries, status, selectedAgentId, pendingClarification } = useSelector(
    selectWritingConversation,
  );
  const token = useSelector(selectToken);

  const [isAgentsPopupOpen, setIsAgentsPopupOpen] = useState(false);
  const [agentLoading, setAgentLoading] = useState(false);
  const [agents, setAgents] = useState<Agent[]>([]);
  const agentButtonRef = useRef<HTMLButtonElement | null>(null);
  const hasAppliedOpening = useRef(false);
  const [openingMessage, setOpeningMessageState] = useState<string | null>(null);
  const handleStop = useCallback(() => {
    abortWritingRun();
    dispatch(setStatus('idle'));
  }, [dispatch]);

  const fetchAgents = useCallback(async () => {
    if (!token) {
      return;
    }
    try {
      setAgentLoading(true);
      const response = await writingService.getAgents(token);
      if (!response.ok) {
        throw new Error('Failed to fetch agents');
      }
      const data: WritingAgentDescriptor[] = await response.json();
      const mapped: Agent[] = data.map((agent) => ({
        id: agent.id,
        name: agent.name,
        description: agent.description ?? '',
        image: '',
        source: 'writing',
        sources: [],
        chunks: '0',
        retriever: '',
        prompt_id: '',
        tools: [],
        tool_details: [],
        agent_type: 'writing',
        status: 'published',
        key: undefined,
        incoming_webhook_token: undefined,
        pinned: false,
        shared: false,
        shared_token: undefined,
        shared_metadata: agent.metadata ?? null,
        created_at: undefined,
        updated_at: undefined,
        last_used_at: undefined,
        json_schema: undefined,
      }));
      setAgents(mapped);
    } catch (err) {
      console.error('Failed to load agents for writing workspace', err);
    } finally {
      setAgentLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void fetchAgents();
  }, [fetchAgents]);

  useEffect(() => () => {
    abortWritingRun();
  }, []);

  useEffect(() => {
    if (!isAgentsPopupOpen) {
      return;
    }
    void fetchAgents();
  }, [fetchAgents, isAgentsPopupOpen]);

  useEffect(() => {
    const fetchConfig = async () => {
      if (!token) {
        return;
      }
      try {
        const response = await writingService.getConfig(token);
        if (!response.ok) {
          throw new Error('Failed to fetch writing config');
        }
        const payload = await response.json();
        const config = payload?.config ?? {};
        const openingMessage =
          config.opening_message ?? config.openingMessage ?? '';
        setOpeningMessageState(openingMessage || null);
      } catch (error) {
        console.error('Failed to load writing config', error);
      }
    };

    void fetchConfig();
  }, [token]);

  useEffect(() => {
    if (!openingMessage) {
      return;
    }
    if (queries.length === 0) {
      hasAppliedOpening.current = false;
      if (!hasAppliedOpening.current) {
        dispatch(setOpeningMessage(openingMessage));
        hasAppliedOpening.current = true;
      }
    } else {
      hasAppliedOpening.current = true;
    }
  }, [dispatch, openingMessage, queries.length]);

  const selectedAgent = useMemo(() => {
    if (!selectedAgentId) {
      return null;
    }
    return agents.find((agent) => agent.id === selectedAgentId) ?? null;
  }, [agents, selectedAgentId]);

  useEffect(() => {
    if (!selectedAgentId && agents.length === 1) {
      const defaultAgentId = agents[0]?.id ?? null;
      if (defaultAgentId) {
        dispatch(setSelectedAgentId(defaultAgentId));
      }
    }
  }, [dispatch, agents, selectedAgentId]);

  const sendPrompt = async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed || status === 'loading') {
      return;
    }

    try {
      await dispatch(
        sendWritingMessage({
          prompt: trimmed,
          agentId: selectedAgentId ?? undefined,
        }),
      ).unwrap();
    } catch (err) {
      console.error('Writing message failed', err);
    }
  };

  const handleQuestion = ({ question }: { question: string }) => {
    void sendPrompt(question);
  };

  const handleQuestionSubmission = (text?: string) => {
    void sendPrompt(text ?? '');
  };

  return (
    <div className="flex h-full flex-col justify-end gap-1">
      <ConversationMessages
        handleQuestion={handleQuestion}
        handleQuestionSubmission={handleQuestionSubmission}
        queries={queries}
        status={status}
        showHeroOnEmpty={false}
        headerContent={
          selectedAgent ? (
            <div className="flex w-full items-center justify-center py-4">
              <SharedAgentCard agent={selectedAgent} />
            </div>
          ) : undefined
        }
      />

      <div className="bg-opacity-0 z-3 flex h-auto w-full max-w-[1300px] flex-col items-end self-center rounded-2xl py-1 md:w-9/12 lg:w-8/12 xl:w-8/12 2xl:w-6/12">
        <div className="flex w-full items-center rounded-[40px]">
          <MessageInput
            onSubmit={(text) => handleQuestionSubmission(text)}
            loading={status === 'loading'}
            showSourceButton={false}
            showToolButton={false}
            showAttachmentButton={false}
            leftExtensions={
              <>
                <button
                  type="button"
                  ref={agentButtonRef}
                  className="xs:px-3 xs:py-1.5 dark:border-purple-taupe flex items-center gap-2 rounded-[32px] border border-[#AAAAAA] px-2 py-1 text-xs font-medium text-[#5D5D5D] transition-colors hover:bg-gray-100 dark:text-gray-200 dark:hover:bg-[#2C2E3C]"
                  onClick={() => setIsAgentsPopupOpen(true)}
                >
                  <img
                    src={RobotIcon}
                    alt={t('writing.selectAgent', 'Select agent')}
                    className="h-3.5 w-3.5 sm:h-4 sm:w-4"
                  />
                  <span className="truncate">
                    {selectedAgent?.name ??
                      t('writing.selectAgent', 'Select agent')}
                  </span>
                </button>
                {agentLoading ? (
                  <span className="text-xs text-gray-400">
                    {t('writing.loadingAgents', 'Loading agents...')}
                  </span>
                ) : null}
              </>
            }
            onStop={status === 'loading' ? handleStop : null}
            stopLabel={t('writing.stop', 'Stop')}
          />
        </div>
        {pendingClarification ? (
          <p className="mt-2 w-full text-left text-xs text-gray-500 dark:text-gray-400">
            {t('writing.pendingClarificationNotice', {
              defaultValue: '需要澄清：{{question}}',
              question: pendingClarification.question,
            })}
          </p>
        ) : null}

        <p className="text-gray-4000 dark:text-sonic-silver hidden w-screen self-center bg-transparent py-2 text-center text-xs md:inline md:w-full">
          {t('tagline')}
        </p>
      </div>

      <AgentSelectPopup
        isOpen={isAgentsPopupOpen}
        onClose={() => setIsAgentsPopupOpen(false)}
        agents={agents}
        selectedAgentId={selectedAgentId}
        anchorRef={agentButtonRef}
        onSelect={(agent) => {
          dispatch(setSelectedAgentId(agent?.id ?? null));
          setIsAgentsPopupOpen(false);
        }}
      />
    </div>
  );
};

export default WritingConversation;
