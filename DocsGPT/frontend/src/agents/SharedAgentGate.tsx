/**
 * SharedAgentGate.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、React Router路由
 */

import { Navigate, useParams } from 'react-router-dom';

// React组件：处理UI渲染和用户交互
export default function SharedAgentGate() {
  const { agentId } = useParams();

  return <Navigate to={`/agents/shared/${agentId}`} replace />;
}
