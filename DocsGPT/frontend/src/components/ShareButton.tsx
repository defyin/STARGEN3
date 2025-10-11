/**
 * ShareButton.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import { useState } from 'react'; // React核心库
import ShareIcon from '../assets/share.svg';
import { ShareConversationModal } from '../modals/ShareConversationModal';

type ShareButtonProps = {
  conversationId: string;
};

// React组件：处理UI渲染和用户交互
export default function ShareButton({ conversationId }: ShareButtonProps) {
  const [isShareModalOpen, setShareModalState] = useState<boolean>(false);
  return (
    <>
      <button
        title="Share"
        onClick={() => {
          setShareModalState(true);
        }}
        className="hover:bg-bright-gray absolute top-4 right-20 z-20 rounded-full dark:hover:bg-[#28292E]"
      >
        <img
          className="m-2 h-5 w-5 filter dark:invert"
          alt="share"
          src={ShareIcon}
        />
      </button>
      {isShareModalOpen && (
        <ShareConversationModal
          close={() => {
            setShareModalState(false);
          }}
          conversationId={conversationId}
        />
      )}
    </>
  );
}
