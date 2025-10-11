/**
 * index.ts - TypeScript类型定义
 * 功能：TypeScript类型定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

export type ConversationSummary = {
  id: string;
  name: string;
  agent_id: string | null;
};

export type GetConversationsResult = {
  data: ConversationSummary[] | null;
  loading: boolean;
};
