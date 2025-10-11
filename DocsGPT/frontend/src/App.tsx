/**
 * App.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、React Router路由
 */

import './locale/i18n';

import { useState } from 'react'; // React核心库
import { Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';

import Agents from './agents';
import SharedAgentGate from './agents/SharedAgentGate';
import ActionButtons from './components/ActionButtons';
import Spinner from './components/Spinner';
import Conversation from './conversation/Conversation';
import { SharedConversation } from './conversation/SharedConversation';
import { useDarkTheme, useMediaQuery } from './hooks';
import useTokenAuth from './hooks/useTokenAuth';
import Login from './auth/Login';
import Navigation from './Navigation';
import PageNotFound from './PageNotFound';
import Setting from './settings';
import WritingConversation from './writing/WritingConversation';

function AuthWrapper({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  const { authType, isAuthLoading, token, user } = useTokenAuth();

  if (isAuthLoading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }

  if (authType === 'user_login' && (!token || !user)) {
    return <Navigate to="/login" replace state={{ from: location }} />;
  }
  return <>{children}</>;
}

function AdminRoute({ children }: { children: React.ReactNode }) {
  const { authType, isAuthLoading, role } = useTokenAuth();

  if (isAuthLoading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Spinner />
      </div>
    );
  }

  if (authType === 'user_login' && role !== 'admin') {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}

function MainLayout() {
  const { isMobile, isTablet } = useMediaQuery();
  const [navOpen, setNavOpen] = useState(!(isMobile || isTablet));

  return (
    <div className="dark:bg-raisin-black relative h-screen overflow-hidden">
      <Navigation navOpen={navOpen} setNavOpen={setNavOpen} />
      <ActionButtons showNewChat={true} showShare={true} />
      <div
        className={`h-[calc(100dvh-64px)] overflow-auto lg:h-screen ${
          !(isMobile || isTablet)
            ? `ml-0 ${!navOpen ? 'lg:mx-auto' : 'lg:ml-72'}`
            : 'ml-0 lg:ml-16'
        }`}
      >
        <Outlet />
      </div>
    </div>
  );
}
// React组件：处理UI渲染和用户交互
export default function App() {
  const [, , componentMounted] = useDarkTheme();
  if (!componentMounted) {
    return <div />;
  }
  return (
    <div className="relative h-full overflow-hidden">
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route
          element={
            <AuthWrapper>
              <MainLayout />
            </AuthWrapper>
          }
        >
          <Route index element={<Conversation />} />
          <Route path="/writing" element={<WritingConversation />} />
          <Route path="/settings/*" element={<Setting />} />
          <Route
            path="/agents/*"
            element={
              <AdminRoute>
                <Agents />
              </AdminRoute>
            }
          />
        </Route>
        <Route path="/share/:identifier" element={<SharedConversation />} />
        <Route path="/shared/agent/:agentId" element={<SharedAgentGate />} />
        <Route path="/*" element={<PageNotFound />} />
      </Routes>
    </div>
  );
}
