import { useCallback, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';

export const MAX_BULK_FILE_BYTES = 2 * 1024 * 1024; // 2 MB

export function triggerBlobDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

export function getBulkEndpointBase(kind) {
  const endpointKind = kind === 'mentor' ? 'mentors' : 'trainees';
  return `/nominations/bulk/${endpointKind}`;
}

export async function downloadBulkTemplate(kind) {
  const endpointKind = kind === 'mentor' ? 'mentors' : 'trainees';
  const res = await api.get(`${getBulkEndpointBase(kind)}/template`, {
    responseType: 'blob',
  });
  triggerBlobDownload(res.data, `${endpointKind}-bulk-upload-template.xlsx`);
}

export function useBulkUpload({ kind, onImported }) {
  const { showToast } = useToast();
  const basePath = getBulkEndpointBase(kind);
  const label = kind === 'mentor' ? 'mentors' : 'trainees';

  // Steps: 1 template, 2 upload, 3 validating, 4 preview, 5 confirm, 6 done
  const [step, setStep] = useState(1);
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewData, setPreviewData] = useState(null);
  const [confirmResult, setConfirmResult] = useState(null);
  const [serverError, setServerError] = useState('');
  const [filter, setFilter] = useState('all'); // 'all' | 'valid' | 'invalid'
  const [isDownloadingTemplate, setIsDownloadingTemplate] = useState(false);
  const [isDownloadingErrorReport, setIsDownloadingErrorReport] = useState(false);

  const reset = useCallback(() => {
    setStep(1);
    setSelectedFile(null);
    setPreviewData(null);
    setConfirmResult(null);
    setServerError('');
    setFilter('all');
  }, []);

  const handleDownloadTemplate = useCallback(async () => {
    setIsDownloadingTemplate(true);
    setServerError('');
    try {
      await downloadBulkTemplate(kind);
      showToast('Template downloaded');
    } catch (err) {
      const msg = err.response?.data?.detail || 'Could not download template';
      setServerError(msg);
      showToast(msg, 'error');
    } finally {
      setIsDownloadingTemplate(false);
    }
  }, [kind, showToast]);

  const previewMutation = useMutation({
    mutationFn: async (file) => {
      const formData = new FormData();
      formData.append('file', file);
      const res = await api.post(`${basePath}/preview`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      return res.data;
    },
    onMutate: () => {
      setServerError('');
      setStep(3);
    },
    onSuccess: (data) => {
      setPreviewData(data);
      setFilter('all');
      setStep(4);
    },
    onError: (err) => {
      const msg = err.response?.data?.detail || 'Could not validate file';
      setServerError(msg);
      setStep(2);
      showToast(msg, 'error');
    },
  });

  const confirmMutation = useMutation({
    mutationFn: async (uploadId) => {
      const res = await api.post(`${basePath}/confirm`, { uploadId });
      return res.data;
    },
    onMutate: () => {
      setServerError('');
    },
    onSuccess: (data) => {
      setConfirmResult(data);
      setStep(6);
      showToast(`Imported ${data.imported} ${label}`);
      onImported?.(data);
    },
    onError: (err) => {
      const payload = err.response?.data;
      if (err.response?.status === 409 && payload?.code === 'BULK_REVALIDATION_FAILED' && payload?.rows) {
        setPreviewData((prev) => ({
          ...(prev || {}),
          summary: payload.summary,
          rows: payload.rows,
        }));
        setFilter('invalid');
        setStep(4);
        const msg = 'Some rows conflicted with existing records before confirmation. Review the updated errors.';
        setServerError(msg);
        showToast(msg, 'warning');
        return;
      }
      const msg = payload?.detail || 'Failed to confirm bulk import';
      setServerError(msg);
      showToast(msg, 'error');
    },
  });

  const handleDownloadErrorReport = useCallback(async () => {
    if (!previewData?.uploadId) return;
    setIsDownloadingErrorReport(true);
    try {
      const res = await api.get(`${basePath}/uploads/${previewData.uploadId}/error-report`, {
        responseType: 'blob',
      });
      const endpointKind = kind === 'mentor' ? 'mentors' : 'trainees';
      triggerBlobDownload(res.data, `${endpointKind}-bulk-upload-errors.xlsx`);
      showToast('Error report downloaded');
    } catch (err) {
      const msg = err.response?.data?.detail || 'Could not download error report';
      setServerError(msg);
      showToast(msg, 'error');
    } finally {
      setIsDownloadingErrorReport(false);
    }
  }, [basePath, kind, previewData?.uploadId, showToast]);

  const selectAndValidateFile = useCallback((file) => {
    if (!file) return;
    setServerError('');
    if (!file.name.toLowerCase().endsWith('.xlsx')) {
      const msg = 'Only .xlsx Excel files are supported.';
      setServerError(msg);
      showToast(msg, 'error');
      return;
    }
    if (file.size > MAX_BULK_FILE_BYTES) {
      const msg = 'File size exceeds the 2 MB limit.';
      setServerError(msg);
      showToast(msg, 'error');
      return;
    }
    setSelectedFile(file);
  }, [showToast]);

  return {
    step,
    setStep,
    selectedFile,
    setSelectedFile,
    previewData,
    confirmResult,
    serverError,
    setServerError,
    filter,
    setFilter,
    isDownloadingTemplate,
    isDownloadingErrorReport,
    isValidating: previewMutation.isPending,
    isConfirming: confirmMutation.isPending,
    reset,
    handleDownloadTemplate,
    selectAndValidateFile,
    startPreview: () => selectedFile && previewMutation.mutate(selectedFile),
    confirmImport: () => previewData?.uploadId && confirmMutation.mutate(previewData.uploadId),
    handleDownloadErrorReport,
  };
}
