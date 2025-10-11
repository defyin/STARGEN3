/**
 * index.ts - TypeScript类型定义
 * 功能：TypeScript类型定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

export type AvailableToolType = {
  name: string;
  displayName: string;
  description: string;
  configRequirements: object;
  actions: {
    name: string;
    description: string;
    parameters: object;
  }[];
};

export type WrapperModalPropsType = {
  children?: React.ReactNode;
  isPerformingTask?: boolean;
  close: () => void;
  className?: string;
};
