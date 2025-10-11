/**
 * PageNotFound.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、React Router路由
 */

import { Link } from 'react-router-dom';

// React组件：处理UI渲染和用户交互
export default function PageNotFound() {
  return (
    <div className="dark:bg-raisin-black grid min-h-screen">
      <div className="text-jet dark:bg-outer-space mx-auto my-auto mt-20 flex w-full max-w-6xl flex-col place-items-center gap-6 rounded-3xl bg-gray-100 p-6 lg:p-10 xl:p-16 dark:text-gray-100">
        <h1 className="text-5xl font-bold">404</h1>
        <p className="text-center text-lg">
          The page you are looking for does not exist.
        </p>
        <Link
          to="/"
          className="pointer-cursor bg-blue-1000 hover:bg-blue-3000 mr-4 inline-flex items-center justify-center rounded-full px-4 py-2 text-white transition-colors duration-100"
        >
          Go Back Home
        </Link>
      </div>
    </div>
  );
}
