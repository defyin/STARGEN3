/**
 * App.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架
 */

import React from "react"  // React核心库
import {DocsGPTWidget} from "./components/DocsGPTWidget"
import {SearchBar} from "./components/SearchBar"
export const App = () => {
  return (
    <div>
      <SearchBar/>
      <DocsGPTWidget/>
    </div>
  )
}