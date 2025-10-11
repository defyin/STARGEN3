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
import CheckIcon from '../assets/checkmark.svg';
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
        <div className="dark:border-dim-gray mx-4 mb-3 grow overflow-y-auto rounded-md border border-[#D9D9D9]">
          {filteredAgents.length === 0 ? (
            <p className="p-4 text-center text-sm text-gray-500 dark:text-gray-300">
              {t('writing.noAgents', 'No agents available')}
            </p>
          ) : (
            filteredAgents.map((agent) => {
              const isSelected = selectedAgentId === agent.id;
              return (
                <button
                  key={agent.id}
                  type="button"
                  className="flex w-full items-start gap-3 border-b border-[#D9D9D9] px-4 py-3 text-left text-sm last:border-b-0 hover:bg-gray-100 dark:border-[#2F3142] dark:hover:bg-[#2C2E3C]"
                  onClick={() => onSelect(agent)}
                >
                  <img src={RobotIcon} alt="Agent" className="mt-0.5 h-5 w-5" />
                  <div className="flex-1 overflow-hidden">
                    <p className="truncate font-medium text-[#2D2D2D] dark:text-[#E5E7F1]">
                      {agent.name}
                    </p>
                    {agent.description ? (
                      <p className="mt-1 line-clamp-2 text-xs text-[#6B7280] dark:text-[#9CA3AF]">
                        {agent.description}
                      </p>
                    ) : null}
                  </div>
                  <span className="flex h-4 w-4 items-center justify-center rounded-xs border-2 border-[#C6C6C6] p-[0.5px] dark:border-[#757783]">
                    {isSelected ? (
                      <img src={CheckIcon} alt="Selected" className="h-3 w-3" />
                    ) : null}
                  </span>
                </button>
              );
            })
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
