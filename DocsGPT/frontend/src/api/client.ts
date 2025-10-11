/**
 * client.ts - API接口调用
 * 功能：API接口调用，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

const isHttpUrl = (value: string): boolean => /^https?:\/\//i.test(value);

const normalizeBase = (value?: string | null): string | null => {
  if (!value) return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (trimmed === '/') {
    return '';
  }
  if (isHttpUrl(trimmed)) {
    return trimmed.replace(/\/+$/, '');
  }
  if (typeof window === 'undefined') {
    return trimmed.replace(/\/+$/, '');
  }
  const prefix = window.location.origin.replace(/\/+$/, '');
  const suffix = trimmed.startsWith('/') ? trimmed : `/${trimmed}`;
  return `${prefix}${suffix}`.replace(/\/+$/, '');
};

const detectRuntimeOverrides = (): string | null => {
  if (typeof window === 'undefined') {
    return null;
  }
  const searchParams = new URLSearchParams(window.location.search);
  const fromQuery = searchParams.get('api_base');
  if (fromQuery) {
    return fromQuery;
  }
  const meta = document.querySelector('meta[name="docsgpt-api-host"]');
  if (meta?.getAttribute('content')) {
    return meta.getAttribute('content');
  }
  return null;
};

const guessDevBackend = (): string | null => {
  if (typeof window === 'undefined') {
    return null;
  }
  const { protocol, hostname, port } = window.location;
  const devPorts = new Set(['5173', '5174', '4173', '4174']);
  if (devPorts.has(port || '')) {
    return `${protocol}//${hostname}:7091`;
  }
  return null;
};

const runtimeOverride = normalizeBase(detectRuntimeOverrides());
const envBase = normalizeBase(import.meta.env.VITE_API_HOST);
const originBase = normalizeBase(
  typeof window !== 'undefined' ? window.location.origin : null,
);
const devGuess = normalizeBase(guessDevBackend());

let resolvedBaseURL =
  runtimeOverride ||
  envBase ||
  (import.meta.env.DEV ? devGuess : null) ||
  originBase ||
  devGuess ||
  'https://docsapi.arc53.com';

const buildURL = (path: string): string => {
  if (!path) {
    return resolvedBaseURL;
  }
  if (isHttpUrl(path)) {
    return path;
  }
  const base = resolvedBaseURL?.replace(/\/+$/, '') ?? '';
  if (!base) {
    return path;
  }
  if (path.startsWith('/')) {
    return `${base}${path}`;
  }
  return `${base}/${path}`;
};

export const setBaseURL = (next?: string | null): void => {
  const normalized = normalizeBase(next);
  if (normalized === null || normalized === resolvedBaseURL) {
    return;
  }
  resolvedBaseURL = normalized || resolvedBaseURL;
};

export const getBaseURL = (): string => resolvedBaseURL;

const getHeaders = (
  token: string | null,
  customHeaders = {},
  isFormData = false,
): HeadersInit => {
  const headers: HeadersInit = {
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...customHeaders,
  };

  if (!isFormData) {
    headers['Content-Type'] = 'application/json';
  }

  return headers;
};

const apiClient = {
  get: (
    url: string,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<any> =>
    fetch(buildURL(url), {
      method: 'GET',
      headers: getHeaders(token, headers),
      signal,
    }).then((response) => {
      return response;
    }),

  post: (
    url: string,
    data: any,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<any> =>
    fetch(buildURL(url), {
      method: 'POST',
      headers: getHeaders(token, headers),
      body: JSON.stringify(data),
      signal,
    }).then((response) => {
      return response;
    }),

  postFormData: (
    url: string,
    formData: FormData,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<Response> => {
    return fetch(buildURL(url), {
      method: 'POST',
      headers: getHeaders(token, headers, true),
      body: formData,
      signal,
    });
  },

  put: (
    url: string,
    data: any,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<any> =>
    fetch(buildURL(url), {
      method: 'PUT',
      headers: getHeaders(token, headers),
      body: JSON.stringify(data),
      signal,
    }).then((response) => {
      return response;
    }),

  putFormData: (
    url: string,
    formData: FormData,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<Response> => {
    return fetch(buildURL(url), {
      method: 'PUT',
      headers: getHeaders(token, headers, true),
      body: formData,
      signal,
    });
  },

  delete: (
    url: string,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<any> =>
    fetch(buildURL(url), {
      method: 'DELETE',
      headers: getHeaders(token, headers),
      signal,
    }).then((response) => {
      return response;
    }),

  patch: (
    url: string,
    data: any,
    token: string | null,
    headers = {},
    signal?: AbortSignal,
  ): Promise<any> =>
    fetch(buildURL(url), {
      method: 'PATCH',
      headers: getHeaders(token, headers),
      body: JSON.stringify(data),
      signal,
    }).then((response) => {
      return response;
    }),
};

export default apiClient;
