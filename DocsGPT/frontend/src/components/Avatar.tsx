/**
 * Avatar.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import { ReactNode } from 'react'; // React核心库

// React组件：处理UI渲染和用户交互
export default function Avatar({
  avatar,
  size,
  className,
}: {
  avatar: ReactNode;
  size?: 'SMALL' | 'MEDIUM' | 'LARGE';
  className: string;
}) {
  return <div className={`${className} shrink-0`}>{avatar}</div>;
}
