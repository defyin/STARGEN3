/**
 * UserButton.tsx - 用户按钮组件
 * 功能：显示用户信息和登录/登出功能的固定按钮
 * 创建时间：2024年
 * 依赖：React框架、React Router路由
 */

import { useState } from 'react'; // React核心库，用于状态管理
import { useTranslation } from 'react-i18next'; // 国际化支持
import { useNavigate } from 'react-router-dom'; // 路由导航

import useTokenAuth from '../hooks/useTokenAuth'; // 认证Hook

export default function UserButton() {
  const { t } = useTranslation(); // 国际化翻译函数
  const navigate = useNavigate(); // 路由导航函数
  const { authType, user, role, logout, isAuthLoading } = useTokenAuth(); // 认证状态和方法
  const [showDropdown, setShowDropdown] = useState(false); // 下拉菜单显示状态

  // 如果正在加载认证信息，显示加载状态
  if (isAuthLoading) {
    return (
      <div className="fixed top-4 right-4 z-50">
        <div className="flex h-10 w-10 items-center justify-center rounded-full bg-gray-200 dark:bg-gray-700">
          <div className="h-4 w-4 animate-spin rounded-full border-2 border-purple-500 border-t-transparent"></div>
        </div>
      </div>
    );
  }

  // 处理登出操作
  const handleLogout = async () => {
    await logout(); // 执行登出
    setShowDropdown(false); // 关闭下拉菜单
    navigate('/login'); // 跳转到登录页面
  };

  // 处理登录操作
  const handleLogin = () => {
    navigate('/login'); // 跳转到登录页面
  };

  // 如果不是用户登录模式，不显示按钮
  if (authType !== 'user_login') {
    return null;
  }

  return (
    <div className="fixed top-4 right-4 z-50">
      {user ? (
        // 已登录状态：显示用户信息和下拉菜单
        <div className="relative">
          <button
            onClick={() => setShowDropdown(!showDropdown)} // 切换下拉菜单显示状态
            className="flex items-center gap-2 rounded-full bg-white px-4 py-2 shadow-lg transition hover:shadow-xl dark:bg-gray-800"
          >
            {/* 用户头像 */}
            <div className="flex h-8 w-8 items-center justify-center rounded-full bg-purple-500 text-sm font-semibold text-white">
              {user.username?.charAt(0).toUpperCase() || 'U'}{' '}
              {/* 显示用户名首字母 */}
            </div>
            {/* 用户名 */}
            <span className="text-sm font-medium text-gray-700 dark:text-gray-200">
              {user.username || t('auth.unknownUser', 'Unknown user')}
            </span>
            {/* 下拉箭头 */}
            <svg
              className={`h-4 w-4 text-gray-500 transition-transform ${
                showDropdown ? 'rotate-180' : ''
              }`}
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M19 9l-7 7-7-7"
              />
            </svg>
          </button>

          {/* 下拉菜单 */}
          {showDropdown && (
            <div className="absolute right-0 mt-2 w-48 rounded-lg bg-white py-2 shadow-xl dark:bg-gray-800">
              {/* 用户信息 */}
              <div className="border-b border-gray-100 px-4 py-2 dark:border-gray-700">
                <div className="text-sm font-semibold text-gray-800 dark:text-white">
                  {user.username || t('auth.unknownUser', 'Unknown user')}
                </div>
                <div className="text-xs text-gray-500 dark:text-gray-300">
                  {role === 'admin'
                    ? t('auth.roleAdmin', 'Administrator') // 管理员角色
                    : t('auth.roleUser', 'Standard user')}{' '}
                  {/* 普通用户角色 */}
                </div>
              </div>

              {/* 登出按钮 */}
              <button
                onClick={handleLogout} // 点击执行登出
                className="w-full px-4 py-2 text-left text-sm text-gray-700 transition hover:bg-gray-100 dark:text-gray-200 dark:hover:bg-gray-700"
              >
                {t('auth.logout', 'Sign out')} {/* 登出按钮文本 */}
              </button>
            </div>
          )}
        </div>
      ) : (
        // 未登录状态：显示登录按钮
        <button
          onClick={handleLogin} // 点击跳转到登录页面
          className="rounded-full bg-purple-500 px-6 py-2 font-medium text-white shadow-lg transition hover:bg-purple-600 hover:shadow-xl"
        >
          {t('auth.loginButton', 'Sign in')} {/* 登录按钮文本 */}
        </button>
      )}
    </div>
  );
}
