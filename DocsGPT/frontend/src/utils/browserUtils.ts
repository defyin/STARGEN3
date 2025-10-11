/**
 * browserUtils.ts - 工具函数库
 * 功能：工具函数库，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

export function getOS() {
  const userAgent = window.navigator.userAgent;
  if (userAgent.indexOf('Mac') !== -1) return 'mac';
  if (userAgent.indexOf('Win') !== -1) return 'win';
  return 'linux';
}

export function isTouchDevice() {
  return 'ontouchstart' in window || navigator.maxTouchPoints > 0;
}
