/**
 * index.ts - TypeScript类型定义
 * 功能：TypeScript类型定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

export type ToolCallsType = {
  tool_name: string;
  action_name: string;
  call_id: string;
  arguments: Record<string, any>;
  result?: Record<string, any>;
  error?: string;
  status?: 'pending' | 'completed' | 'error';
};
