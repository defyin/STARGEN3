/**
 * searchAPI.ts - API接口调用
 * 功能：API接口调用，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

import { Result } from "@/types";

async function getSearchResults(question: string, apiKey: string, apiHost: string, signal: AbortSignal): Promise<Result[]> {

  const payload = {
    question,
    api_key: apiKey
  };

  try {
    const response = await fetch(`${apiHost}/api/search`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      signal: signal
    });

    if (!response.ok) {
      throw new Error(`Error: ${response.status}`);
    }

    const data: Result[] = await response.json();
    return data;

  } catch (error) {
    if (!(error instanceof DOMException && error.name == "AbortError")) {
      console.error("Failed to fetch documents:", error);
    }
    throw error;
  }
}

export {
  getSearchResults
}