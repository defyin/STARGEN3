/**
 * vite.config.ts - 配置文件
 * 功能：配置文件，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import svgr from 'vite-plugin-svgr';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react(), svgr()],
});
