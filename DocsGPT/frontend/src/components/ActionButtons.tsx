/**
 * ActionButtons.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、Redux状态管理、React Router路由
 */

import { useTranslation } from 'react-i18next';
import { useSelector } from 'react-redux';
import newChatIcon from '../assets/openNewChat.svg';
import ShareIcon from '../assets/share.svg';
import { ShareConversationModal } from '../modals/ShareConversationModal';
import { useState } from 'react'; // React核心库
import { selectConversationId } from '../preferences/preferenceSlice';
import { useDispatch } from 'react-redux';
import { AppDispatch } from '../store';
import UserButton from './UserButton';
import {
  setConversation,
  updateConversationId,
} from '../conversation/conversationSlice';

interface ActionButtonsProps {
  className?: string;
  showNewChat?: boolean;
  showShare?: boolean;
}

import { useNavigate } from 'react-router-dom';

// React组件：处理UI渲染和用户交互
export default function ActionButtons({
  className = '',
  showNewChat = true,
  showShare = true,
}: ActionButtonsProps) {
  const { t } = useTranslation();
  const dispatch = useDispatch<AppDispatch>();
  const conversationId = useSelector(selectConversationId);
  const [isShareModalOpen, setShareModalState] = useState<boolean>(false);
  const navigate = useNavigate();

  const newChat = () => {
    dispatch(setConversation([]));
    dispatch(
      updateConversationId({
        query: { conversationId: null },
      }),
    );
    navigate('/');
  };
  return (
    <div className="fixed top-0 right-4 z-10 flex h-16 flex-col justify-center">
      <div className={`flex items-center gap-2 sm:gap-4 ${className}`}>
        {showNewChat && (
          <button
            title="Open New Chat"
            onClick={newChat}
            className="hover:bg-bright-gray flex items-center gap-1 rounded-full p-2 lg:hidden dark:hover:bg-[#28292E]"
          >
            <img
              className="filter dark:invert"
              alt="NewChat"
              width={21}
              height={21}
              src={newChatIcon}
            />
          </button>
        )}

        {showShare && conversationId && (
          <>
            <button
              title="Share"
              onClick={() => setShareModalState(true)}
              className="hover:bg-bright-gray rounded-full p-2 dark:hover:bg-[#28292E]"
            >
              <img
                className="filter dark:invert"
                alt="share"
                width={16}
                height={16}
                src={ShareIcon}
              />
            </button>
            {isShareModalOpen && (
              <ShareConversationModal
                close={() => setShareModalState(false)}
                conversationId={conversationId}
              />
            )}
          </>
        )}
        <UserButton />
      </div>
    </div>
  );
}
