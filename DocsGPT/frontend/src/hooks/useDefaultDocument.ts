/**
 * useDefaultDocument.ts - React自定义Hook
 * 功能：React自定义Hook，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、Redux状态管理
 */

import React from 'react'; // React核心库
import { useDispatch, useSelector } from 'react-redux';

import { Doc } from '../models/misc';
import { getDocs } from '../preferences/preferenceApi';
import {
  selectSelectedDocs,
  selectToken,
  setSelectedDocs,
  setSourceDocs,
} from '../preferences/preferenceSlice';

export default function useDefaultDocument() {
  const dispatch = useDispatch();
  const token = useSelector(selectToken);
  const selectedDoc = useSelector(selectSelectedDocs);

  const fetchDocs = () => {
    getDocs(token).then((data) => {
      dispatch(setSourceDocs(data));
      if (
        !selectedDoc ||
        (Array.isArray(selectedDoc) && selectedDoc.length === 0)
      )
        Array.isArray(data) &&
          data?.forEach((doc: Doc) => {
            if (doc.model && doc.name === 'default') {
              dispatch(setSelectedDocs([doc]));
            }
          });
    });
  };

  React.useEffect(() => {
    fetchDocs();
  }, []);
}
