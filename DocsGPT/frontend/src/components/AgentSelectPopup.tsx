/**
 * AgentSelectPopup.tsx - agent picker for writing workspace
 */

import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type RefObject,
} from 'react';
import { useTranslation } from 'react-i18next';

import { Agent } from '../agents/types';
import RobotIcon from '../assets/robot.svg';
import Input from './Input';

interface AgentSelectPopupProps {
  isOpen: boolean;
  onClose: () => void;
  agents: Agent[];
  selectedAgentId: string | null;
  anchorRef: RefObject<HTMLButtonElement | null>;
  onSelect: (agent: Agent | null) => void;
}

const MAX_WIDTH = 420;

export default function AgentSelectPopup({
  isOpen,
  onClose,
  agents,
  selectedAgentId,
  anchorRef,
  onSelect,
}: AgentSelectPopupProps) {
  const { t } = useTranslation();
  const popupRef = useRef<HTMLDivElement>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [position, setPosition] = useState({
    top: 0,
    left: 0,
    showAbove: false,
    maxHeight: 0,
  });

  useLayoutEffect(() => {
    if (!isOpen || !anchorRef.current) {
      return;
    }

    const updatePosition = () => {
      if (!anchorRef.current) {
        return;
      }
      const rect = anchorRef.current.getBoundingClientRect();
      const viewportHeight = window.innerHeight;
      const viewportWidth = window.innerWidth;
      const spaceAbove = rect.top;
      const spaceBelow = viewportHeight - rect.bottom;
      const showAbove = spaceAbove > spaceBelow && spaceAbove >= 300;
      const maxHeight = showAbove ? spaceAbove - 16 : spaceBelow - 16;
      const left = Math.min(
        rect.left,
        viewportWidth - Math.min(MAX_WIDTH, viewportWidth * 0.95) - 10,
      );

      setPosition({
        top: showAbove ? rect.top - 8 : rect.bottom + 8,
        left,
        showAbove,
        maxHeight: Math.min(500, maxHeight),
      });
    };

    updatePosition();
    window.addEventListener('resize', updatePosition);
    return () => window.removeEventListener('resize', updatePosition);
  }, [anchorRef, isOpen]);

  useEffect(() => {
    if (!isOpen) {
      setSearchTerm('');
      return;
    }

    const handleClickOutside = (event: MouseEvent) => {
      const target = event.target as Node;
      if (popupRef.current?.contains(target)) {
        return;
      }
      if (anchorRef.current?.contains(target)) {
        return;
      }
      onClose();
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [anchorRef, isOpen, onClose]);

  const filteredAgents = useMemo(() => {
    if (!searchTerm.trim()) {
      return agents;
    }
    const term = searchTerm.toLowerCase();
    return agents.filter(
      (agent) =>
        agent.name?.toLowerCase().includes(term) ||
        agent.description?.toLowerCase().includes(term),
    );
  }, [agents, searchTerm]);

  if (!isOpen) {
    return null;
  }

  return (
    <div
      ref={popupRef}
      className="bg-lotion dark:bg-charleston-green-2 fixed z-50 flex w-full max-w-[420px] flex-col rounded-xl shadow-[0px_9px_46px_8px_#0000001F,0px_24px_38px_3px_#00000024,0px_11px_15px_-7px_#00000033]"
      style={{
        top: position.showAbove ? position.top : undefined,
        bottom: position.showAbove
          ? undefined
          : window.innerHeight - position.top,
        left: position.left,
        maxHeight: position.maxHeight,
        transform: position.showAbove ? 'translateY(-100%)' : 'none',
      }}
    >
      <div className="flex flex-col">
        <div className="px-4 py-4 md:px-6">
          <h2 className="dark:text-bright-gray mb-4 text-lg font-bold text-[#141414]">
            {t('writing.agentPopupTitle', 'Select an agent')}
          </h2>
          <Input
            id="agent-search"
            name="agent-search"
            type="text"
            value={searchTerm}
            onChange={(event) => setSearchTerm(event.target.value)}
            placeholder={t('writing.agentSearchPlaceholder', 'Search agents')}
            borderVariant="thin"
            className="mb-4"
            labelBgClassName="bg-lotion dark:bg-charleston-green-2"
          />
        </div>
        <div className="dark:border-dim-gray mx-4 mb-3 grow rounded-md border border-[#D9D9D9]">
          {filteredAgents.length === 0 ? (
            <p className="p-4 text-center text-sm text-gray-500 dark:text-gray-300">
              {t('writing.noAgents', 'No agents available')}
            </p>
          ) : (
            <div className="max-h-[360px] overflow-y-auto pr-1 [&::-webkit-scrollbar]:w-2 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-gray-400/70 hover:[&::-webkit-scrollbar-thumb]:bg-gray-500 dark:[&::-webkit-scrollbar-thumb]:bg-[#4B4D63] dark:hover:[&::-webkit-scrollbar-thumb]:bg-[#6E7090] [&::-webkit-scrollbar-track]:bg-transparent">
              {filteredAgents.map((agent) => {
                const isSelected = selectedAgentId === agent.id;
                return (
                  <button
                    key={agent.id}
                    type="button"
                    role="checkbox"
                    aria-checked={isSelected}
                    className="dark:border-[#2F3142] dark:hover:bg-[#2C2E3C] flex w-full items-center justify-between gap-4 border-b border-[#D9D9D9] px-4 py-4 text-left text-sm transition-colors last:border-b-0 hover:bg-gray-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500/70"
                    onClick={() => onSelect(agent)}
                  >
                    <div className="flex flex-1 items-start gap-3 overflow-hidden">
                      <img
                        src={RobotIcon}
                        alt="Agent"
                        className="mt-1 h-6 w-6 shrink-0"
                      />
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium text-[#2D2D2D] dark:text-[#E5E7F1]">
                          {agent.name}
                        </p>
                        {agent.description ? (
                          <p className="mt-1 max-h-16 overflow-y-auto pr-1 text-xs leading-relaxed text-[#6B7280] dark:text-[#9CA3AF] [&::-webkit-scrollbar]:w-1.5 [&::-webkit-scrollbar-thumb]:rounded-full [&::-webkit-scrollbar-thumb]:bg-gray-300 dark:[&::-webkit-scrollbar-thumb]:bg-[#4B4D63] [&::-webkit-scrollbar-track]:bg-transparent">
                            {agent.description}
                          </p>
                        ) : null}
                      </div>
                    </div>
                    <div
                      className={`flex h-6 w-11 shrink-0 items-center rounded-full border-2 px-1 transition-all duration-200 ${
                        isSelected
                          ? 'justify-end border-[#6D5DD3] bg-[#6D5DD3]/30 dark:border-[#9EA1FF]'
                          : 'justify-start border-[#C6C6C6] bg-white dark:border-[#757783] dark:bg-transparent'
                      }`}
                      aria-hidden="true"
                    >
                      <span
                        className={`h-4 w-4 rounded-full transition-colors duration-200 ${
                          isSelected
                            ? 'bg-[#6D5DD3] shadow-[0_0_0_4px_rgba(109,93,211,0.15)] dark:bg-[#9EA1FF]'
                            : 'bg-[#C6C6C6] dark:bg-[#757783]'
                        }`}
                      />
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>
        <div className="flex items-center justify-between px-4 py-3 md:px-6">
          <button
            type="button"
            className="text-xs font-medium text-gray-500 hover:underline dark:text-gray-300"
            onClick={() => onSelect(null)}
          >
            {t('writing.clearAgent', 'Use default')}
          </button>
          <button
            type="button"
            className="text-xs font-medium text-gray-500 hover:underline dark:text-gray-300"
            onClick={onClose}
          >
            {t('writing.closeAgentPopup', 'Close')}
          </button>
        </div>
      </div>
    </div>
  );
}
