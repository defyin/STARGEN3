/**
 * index.ts - TypeScript类型定义
 * 功能：TypeScript类型定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：TypeScript/JavaScript标准库
 */

export type InputProps = {
  type: 'text' | 'number';
  value: string | string[] | number;
  colorVariant?: 'silver' | 'jet' | 'gray';
  borderVariant?: 'thin' | 'thick';
  textSize?: 'small' | 'medium';
  isAutoFocused?: boolean;
  id?: string;
  maxLength?: number;
  name?: string;
  placeholder?: string;
  required?: boolean;
  className?: string;
  children?: React.ReactElement;
  labelBgClassName?: string;
  disabled?: boolean;
  onChange: (
    e: React.ChangeEvent<HTMLTextAreaElement | HTMLInputElement>,
  ) => void;
  onPaste?: (
    e: React.ClipboardEvent<HTMLTextAreaElement | HTMLInputElement>,
  ) => void;
  onKeyDown?: (
    e: React.KeyboardEvent<HTMLTextAreaElement | HTMLInputElement>,
  ) => void;
};

export type MermaidRendererProps = {
  code: string;
  isLoading?: boolean;
};
