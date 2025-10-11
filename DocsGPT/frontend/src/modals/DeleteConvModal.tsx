/**
 * DeleteConvModal.tsx - React组件定义
 * 功能：React组件定义，处理相关前端逻辑
 * 创建时间：2024年
 * 依赖：React框架、Redux状态管理
 */

import React from 'react'; // React核心库
import { useDispatch } from 'react-redux';
import { ActiveState } from '../models/misc';
import { useMediaQuery, useOutsideAlerter } from '../hooks';
import ConfirmationModal from './ConfirmationModal';
import { useTranslation } from 'react-i18next';
import { Action } from '@reduxjs/toolkit';

// React组件：处理UI渲染和用户交互
export default function DeleteConvModal({
  modalState,
  setModalState,
  handleDeleteAllConv,
}: {
  modalState: ActiveState;
  setModalState: (val: ActiveState) => Action;
  handleDeleteAllConv: () => void;
}) {
  const modalRef = React.useRef(null);
  const dispatch = useDispatch();
  const { isMobile } = useMediaQuery();
  const { t } = useTranslation();
  useOutsideAlerter(modalRef, () => {
    if (isMobile && modalState === 'ACTIVE') {
      dispatch(setModalState('INACTIVE'));
    }
  }, [modalState]);

  function handleSubmit() {
    handleDeleteAllConv();
    dispatch(setModalState('INACTIVE'));
  }

  function handleCancel() {
    dispatch(setModalState('INACTIVE'));
  }

  return (
    <ConfirmationModal
      message={t('modals.deleteConv.confirm')}
      modalState={modalState}
      setModalState={setModalState}
      submitLabel={t('modals.deleteConv.delete')}
      handleSubmit={handleSubmit}
      handleCancel={handleCancel}
      variant="danger"
    />
  );
}
