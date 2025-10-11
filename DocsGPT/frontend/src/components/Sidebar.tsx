/**
 * Sidebar.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import React from 'react'; // React核心库

import Exit from '../assets/exit.svg';

type SidebarProps = {
  isOpen: boolean;
  toggleState: (arg0: boolean) => void;
  children: React.ReactNode;
};

// React组件：处理UI渲染和用户交互
export default function Sidebar({
  isOpen,
  toggleState,
  children,
}: SidebarProps) {
  const sidebarRef = React.useRef<HTMLDivElement>(null);

  const handleClickOutside = (event: MouseEvent) => {
    if (
      sidebarRef.current &&
      !sidebarRef.current.contains(event.target as Node)
    ) {
      toggleState(false);
    }
  };

  React.useEffect(() => {
    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, []);
  return (
    <div ref={sidebarRef} className="h-vh relative">
      <div
        className={`dark:bg-chinese-black fixed top-0 right-0 z-50 h-full w-72 transform bg-white shadow-xl transition-all duration-300 sm:w-96 ${
          isOpen ? 'translate-x-[10px]' : 'translate-x-full'
        } border-l border-[#9ca3af]/10`}
      >
        <div className="flex w-full flex-row items-end justify-end px-4 pt-3">
          <button
            className="hover:bg-gray-1000 dark:hover:bg-gun-metal w-7 rounded-full p-2"
            onClick={() => toggleState(!isOpen)}
          >
            <img className="filter dark:invert" src={Exit} />
          </button>
        </div>
        <div className="flex h-full flex-col items-center gap-2 px-6 py-4 text-center">
          {children}
        </div>
      </div>
    </div>
  );
}
