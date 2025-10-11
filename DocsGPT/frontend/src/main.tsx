/**
 * main.tsx - 业务逻辑处理
 * 功能：业务逻辑处理，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、Redux状态管理、React Router路由
 */

import React from 'react'; // React核心库
import ReactDOM from 'react-dom/client'; // React DOM操作
import App from './App';
import { BrowserRouter } from 'react-router-dom';
import { Provider } from 'react-redux';
import store from './store';
import './index.css';

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <BrowserRouter>
      <Provider store={store}>
        <App />
      </Provider>
    </BrowserRouter>
  </React.StrictMode>,
);
