/**
 * authService.ts - 用户认证相关API封装
 * 功能：封装登录、退出以及用户管理接口
 * 创建时间：2025年
 * 依赖：TypeScript/JavaScript标准库
 */

import apiClient from '../client';

const authService = {
  login: (username: string, password: string): Promise<Response> =>
    apiClient.post('/api/auth/login', { username, password }, null),
  logout: (token?: string): Promise<Response> =>
    apiClient.post('/api/auth/logout', {}, token ?? null),
  getCurrentUser: (token: string): Promise<Response> =>
    apiClient.get('/api/auth/me', token),
  listUsers: (token: string | null): Promise<Response> =>
    apiClient.get('/api/auth/users', token),
  createUser: (
    data: { username: string; password: string; role: string },
    token: string | null,
  ): Promise<Response> => apiClient.post('/api/auth/users', data, token),
  updateUser: (
    userId: string,
    data: { password?: string; role?: string },
    token: string | null,
  ): Promise<Response> =>
    apiClient.patch(`/api/auth/users/${userId}`, data, token),
  deleteUser: (userId: string, token: string | null): Promise<Response> =>
    apiClient.delete(`/api/auth/users/${userId}`, token),
};

export default authService;
