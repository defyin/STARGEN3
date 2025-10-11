/**
 * useTokenAuth.ts - React自定义Hook
 * 功能：处理STARGEN的认证逻辑，兼容多种认证模式
 * 创建时间：2024年
 * 依赖：React框架、Redux状态管理
 */

import { useCallback, useEffect, useRef, useState } from 'react'; // React核心库
import { useDispatch, useSelector } from 'react-redux';

import authService from '../api/services/authService';
import { setBaseURL } from '../api/client';
import userService from '../api/services/userService';
import {
  clearAuthState,
  selectToken,
  selectUser,
  selectUserRole,
  setEmbeddingsName,
  setToken,
  setUser,
} from '../preferences/preferenceSlice';

type LoginResult = {
  success: boolean;
  message?: string;
};

type AuthType = 'simple_jwt' | 'session_jwt' | 'user_login' | 'None' | null;

export default function useAuth() {
  const dispatch = useDispatch();
  const token = useSelector(selectToken);
  const user = useSelector(selectUser);
  const role = useSelector(selectUserRole);
  const [authType, setAuthType] = useState<AuthType>(null);
  const [showTokenModal, setShowTokenModal] = useState(false);
  const [isAuthLoading, setIsAuthLoading] = useState(true);
  const isGeneratingToken = useRef(false);

  const resetAuthState = useCallback(() => {
    dispatch(clearAuthState());
    setShowTokenModal(false);
  }, [dispatch]);

  const generateNewToken = useCallback(async () => {
    if (isGeneratingToken.current) return null;
    isGeneratingToken.current = true;
    try {
      const response = await userService.getNewToken();
      if (!response.ok) {
        throw new Error('Failed to generate session token');
      }
      const { token: newToken } = await response.json();
      dispatch(setToken(newToken));
      return newToken;
    } finally {
      isGeneratingToken.current = false;
      setIsAuthLoading(false);
    }
  }, [dispatch]);

  useEffect(() => {
    const initializeAuth = async () => {
      setIsAuthLoading(true);
      try {
        const configRes = await userService.getConfig();
        if (!configRes.ok) {
          throw new Error('Failed to fetch auth config');
        }
        const config = await configRes.json();
        setAuthType(config.auth_type ?? null);
        if (config.api_url) {
          setBaseURL(config.api_url);
        }
        if (config.embeddings_name) {
          dispatch(setEmbeddingsName(config.embeddings_name));
        }

        if (config.auth_type === 'session_jwt') {
          dispatch(setUser(null));
          if (!token) {
            await generateNewToken();
          } else {
            setIsAuthLoading(false);
          }
        } else if (config.auth_type === 'simple_jwt') {
          dispatch(setUser(null));
          if (!token) {
            setShowTokenModal(true);
          }
          setIsAuthLoading(false);
        } else if (config.auth_type === 'user_login') {
          if (token) {
            try {
              const meRes = await authService.getCurrentUser(token);
              if (!meRes.ok) {
                resetAuthState();
              } else {
                const payload = await meRes.json();
                if (payload?.user) {
                  dispatch(setUser(payload.user));
                } else {
                  resetAuthState();
                }
              }
            } catch (error) {
              console.error('Failed to validate session token:', error);
              resetAuthState();
            }
          } else {
            resetAuthState();
          }
          setIsAuthLoading(false);
        } else {
          // No authentication
          dispatch(setUser(null));
          setIsAuthLoading(false);
        }
      } catch (error) {
        console.error('Auth initialization failed:', error);
        setIsAuthLoading(false);
      }
    };

    initializeAuth();
  }, [dispatch, generateNewToken, resetAuthState, token]);

  const handleTokenSubmit = useCallback(
    (enteredToken: string) => {
      dispatch(setToken(enteredToken));
      setShowTokenModal(false);
    },
    [dispatch],
  );

  const login = useCallback(
    async (username: string, password: string): Promise<LoginResult> => {
      if (authType !== 'user_login') {
        return {
          success: false,
          message: 'Login is disabled in current auth mode',
        };
      }
      setIsAuthLoading(true);
      try {
        const response = await authService.login(username, password);
        const payload = await response.json().catch(() => null);

        if (!response.ok) {
          const message = payload?.message || 'Invalid credentials';
          return { success: false, message };
        }

        dispatch(setToken(payload.token));
        dispatch(setUser(payload.user));
        return { success: true };
      } catch (error) {
        console.error('Login failed:', error);
        return { success: false, message: 'Network error, please try again' };
      } finally {
        setIsAuthLoading(false);
      }
    },
    [authType, dispatch],
  );

  const logout = useCallback(async () => {
    if (authType === 'user_login') {
      try {
        await authService.logout(token ?? undefined);
      } catch (error) {
        console.warn(
          'Logout request failed, clearing local state anyway:',
          error,
        );
      }
    }
    resetAuthState();
  }, [authType, resetAuthState, token]);

  return {
    authType,
    showTokenModal,
    isAuthLoading,
    token,
    user,
    role,
    handleTokenSubmit,
    login,
    logout,
  };
}
