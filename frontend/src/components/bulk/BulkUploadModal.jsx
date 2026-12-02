import React, { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Upload,
} from 'lucide-react';
import { Modal } from '../Modal';
import { DataTable, PersonCell } from '../DataTable';
import { Badge } from '../Badge';
import { useBulkUpload } from './useBulkUpload';

const STEPS = [
  { id: 1, label: 'Template' },
  { id: 2, label: 'Upload' },
  { id: 3, label: 'Validating' },
  { id: 4, label: 'Results' },
  { id: 5, label: 'Confirm' },
  { id: 6, label: 'Done' },
];

export function BulkUploadModal({ kind = 'trainee', isOpen, onClose, onImported, role = 'admin' }) {
  const isMentor = kind === 'mentor';
  const pluralLabel = isMentor ? 'Mentors' : 'Trainees';
  const pluralLower = isMentor ? 'mentors' : 'trainees';
  const singularLower = isMentor ? 'mentor' : 'trainee';
  const isNominator = role === 'nominator';

  const fileInputRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);

  const {
    step,
    setStep,
    selectedFile,
    previewData,
    confirmResult,
    serverError,
    setServerError,
    filter,
    setFilter,
    isDownloadingTemplate,
    isDownloadingErrorReport,
    isValidating,
    isConfirming,
    reset,
    handleDownloadTemplate,
    selectAndValidateFile,
    startPreview,
    confirmImport,
    handleDownloadErrorReport,
  } = useBulkUpload({ kind, onImported });

  useEffect(() => {
    if (!isOpen) {
      reset();
      setIsDragging(false);
    }
  }, [isOpen, kind, reset]);

  const handleClose = () => {
    if (isValidating || isConfirming) return;
    onClose();
  };

  const summary = previewData?.summary || { total: 0, valid: 0, invalid: 0, blankSkipped: 0 };
  const allRows = previewData?.rows || [];
  const filteredRows =
    filter === 'all' ? allRows : allRows.filter((row) => row.status === filter);

  const previewColumns = [
    {
      key: 'rowNumber',
      header: 'Row #',
      render: (row) => <span className="font-mono text-xs text-slate-500">{row.rowNumber}</span>,
    },
    {
      key: 'name',
      header: 'Name & Email',
      render: (row) => <PersonCell primary={row.name || '—'} secondary={row.email || '—'} />,
    },
    {
      key: 'employeeId',
      header: 'Employee ID',
      render: (row) => (
        <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs text-slate-700">
          {row.employeeId || '—'}
        </span>
      ),
    },
    {
      key: 'location',
      header: 'Location',
      render: (row) => <span className="text-xs text-slate-700">{row.location || '—'}</span>,
    },
    {
      key: 'timezone',
      header: 'Time Zone',
      render: (row) => <span className="text-xs text-slate-500">{row.timezone || '—'}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      render: (row) => (
        <Badge variant={row.status === 'valid' ? 'active' : 'danger'}>
          {row.status === 'valid' ? 'Valid' : 'Invalid'}
        </Badge>
      ),
    },
    {
      key: 'errors',
      header: 'Errors',
      render: (row) =>
        row.errors?.length ? (
          <ul className="space-y-0.5 text-xs text-rose-700">
            {row.errors.map((err, idx) => (
              <li key={`${err.field}-${idx}`}>
                <span className="font-semibold">{err.field}:</span> {err.message}
              </li>
            ))}
          </ul>
        ) : (
          <span className="text-xs text-slate-400">—</span>
        ),
    },
  ];

  const handleDrop = (event) => {
    event.preventDefault();
    setIsDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file) selectAndValidateFile(file);
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={`Bulk Upload ${pluralLabel}`}
      maxWidth="max-w-5xl"
    >
      <div className="space-y-6">
        {/* Stepper Header */}
        <ol className="grid grid-cols-3 gap-2 sm:grid-cols-6">
          {STEPS.map((s) => {
            const isCurrent = step === s.id;
            const isCompleted = step > s.id;
            return (
              <li
                key={s.id}
                className={`flex items-center gap-2 rounded-xl border px-2.5 py-2 text-xs font-semibold transition-colors ${
                  isCurrent
                    ? 'border-emerald-500 bg-emerald-50 text-emerald-800'
                    : isCompleted
                    ? 'border-emerald-200 bg-emerald-50/40 text-emerald-700'
                    : 'border-slate-200 bg-slate-50 text-slate-400'
                }`}
              >
                <span
                  className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-[11px] font-bold ${
                    isCurrent
                      ? 'bg-emerald-600 text-white'
                      : isCompleted
                      ? 'bg-emerald-200 text-emerald-800'
                      : 'bg-slate-200 text-slate-600'
                  }`}
                >
                  {s.id}
                </span>
                <span className="truncate">{s.label}</span>
              </li>
            );
          })}
        </ol>

        {serverError && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <div className="flex-1">{serverError}</div>
          </div>
        )}

        {/* Step 1: Download Template */}
        {step === 1 && (
          <div className="space-y-4 rounded-2xl border border-slate-200 bg-slate-50/60 p-5">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-emerald-100 p-2.5 text-emerald-700">
                <FileSpreadsheet className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h4 className="text-sm font-bold text-slate-900">
                  Step 1: Download the {pluralLabel} Excel Template
                </h4>
                <p className="text-xs leading-relaxed text-slate-600">
                  Fill in up to 500 {pluralLower} using the official .xlsx template. Employee IDs must be
                  7 digits (formatted as text so leading zeros are preserved) and emails must end with{' '}
                  <code className="rounded bg-white px-1 py-0.5 font-mono text-[11px]">@mphasis.com</code>.
                  {isMentor
                    ? ' Location is optional for mentors; time zone fills automatically when a location is selected.'
                    : ' Location is required and time zone fills automatically.'}
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <button
                type="button"
                onClick={handleDownloadTemplate}
                disabled={isDownloadingTemplate}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <Download className="h-4 w-4 text-emerald-600" />
                {isDownloadingTemplate ? 'Downloading…' : `Download ${pluralLabel} Template`}
              </button>
              <button
                type="button"
                onClick={() => {
                  setServerError('');
                  setStep(2);
                }}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700"
              >
                Continue to Upload <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* Step 2: Upload File */}
        {step === 2 && (
          <div className="space-y-4">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={handleDrop}
              onClick={() => fileInputRef.current?.click()}
              className={`cursor-pointer rounded-2xl border-2 border-dashed p-8 text-center transition-colors ${
                isDragging
                  ? 'border-emerald-500 bg-emerald-50/70'
                  : 'border-slate-300 bg-slate-50/60 hover:border-emerald-400 hover:bg-slate-50'
              }`}
            >
              <input
                ref={fileInputRef}
                type="file"
                accept=".xlsx"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) selectAndValidateFile(file);
                  e.target.value = '';
                }}
              />
              <Upload className="mx-auto mb-3 h-8 w-8 text-emerald-600" />
              <p className="text-sm font-bold text-slate-800">
                Drop your completed .xlsx file here, or click to browse
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Accepted format: .xlsx only · Max size: 2 MB · Max rows: 500
              </p>
              {selectedFile && (
                <div className="mx-auto mt-4 inline-flex items-center gap-2 rounded-xl border border-emerald-200 bg-white px-3.5 py-2 text-xs font-semibold text-emerald-800">
                  <FileSpreadsheet className="h-4 w-4 text-emerald-600" />
                  <span>{selectedFile.name}</span>
                  <span className="text-slate-400">
                    ({(selectedFile.size / 1024).toFixed(1)} KB)
                  </span>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={() => {
                  setServerError('');
                  setStep(1);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100"
              >
                <ArrowLeft className="h-4 w-4" /> Back
              </button>
              <button
                type="button"
                onClick={startPreview}
                disabled={!selectedFile || isValidating}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-50"
              >
                Validate File <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          </div>
        )}

        {/* Step 3: Validating */}
        {step === 3 && (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-200 bg-slate-50/50 py-14 text-center">
            <Loader2 className="mb-3 h-8 w-8 animate-spin text-emerald-600" />
            <p className="text-sm font-bold text-slate-800">Validating {selectedFile?.name}…</p>
            <p className="mt-1 text-xs text-slate-500">
              Checking headers, row values, duplicates, and existing records.
            </p>
          </div>
        )}

        {/* Step 4: Results / Preview */}
        {step === 4 && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-white p-4">
                <p className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Total Rows</p>
                <p className="mt-1 text-2xl font-extrabold text-slate-900">{summary.total}</p>
                {summary.blankSkipped > 0 && (
                  <p className="mt-0.5 text-[11px] text-slate-400">
                    {summary.blankSkipped} blank row{summary.blankSkipped === 1 ? '' : 's'} skipped
                  </p>
                )}
              </div>
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-4">
                <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">Valid</p>
                <p className="mt-1 text-2xl font-extrabold text-emerald-700">{summary.valid}</p>
              </div>
              <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-4">
                <p className="text-[11px] font-bold uppercase tracking-wider text-rose-700">Invalid</p>
                <p className="mt-1 text-2xl font-extrabold text-rose-700">{summary.invalid}</p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-1">
                {[
                  { key: 'all', label: `All (${summary.total})` },
                  { key: 'valid', label: `Valid (${summary.valid})` },
                  { key: 'invalid', label: `Invalid (${summary.invalid})` },
                ].map((opt) => (
                  <button
                    key={opt.key}
                    type="button"
                    onClick={() => setFilter(opt.key)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-bold transition-colors ${
                      filter === opt.key
                        ? 'bg-white text-slate-900 shadow-sm'
                        : 'text-slate-500 hover:text-slate-800'
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {summary.invalid > 0 && (
                  <button
                    type="button"
                    onClick={handleDownloadErrorReport}
                    disabled={isDownloadingErrorReport}
                    className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-white px-3.5 py-2 text-xs font-bold text-rose-700 hover:bg-rose-50 disabled:opacity-50"
                  >
                    <Download className="h-3.5 w-3.5" />
                    {isDownloadingErrorReport ? 'Downloading…' : 'Download error report'}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => {
                    setServerError('');
                    setStep(2);
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50"
                >
                  <Upload className="h-3.5 w-3.5" /> Upload a corrected file
                </button>
              </div>
            </div>

            <DataTable
              columns={previewColumns}
              rows={filteredRows}
              rowKey={(row) => String(row.rowNumber)}
              emptyMessage="No rows match this filter."
              pageSize={10}
            />

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <p className="text-xs text-slate-500">
                {summary.invalid > 0
                  ? `${summary.invalid} invalid row${summary.invalid === 1 ? '' : 's'} will be skipped on import.`
                  : 'All rows passed validation.'}
              </p>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleClose}
                  className="rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setServerError('');
                    setStep(5);
                  }}
                  disabled={summary.valid === 0}
                  className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-50"
                >
                  Continue to Confirm ({summary.valid}) <ArrowRight className="h-4 w-4" />
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 5: Confirm */}
        {step === 5 && (
          <div className="space-y-5 rounded-2xl border border-slate-200 bg-slate-50/50 p-6">
            <div className="space-y-2">
              <h4 className="text-base font-bold text-slate-900">
                Confirm Bulk Import
              </h4>
              <p className="text-xs leading-relaxed text-slate-600">
                You are about to import{' '}
                <span className="font-bold text-emerald-700">
                  {summary.valid} valid {summary.valid === 1 ? singularLower : pluralLower}
                </span>{' '}
                from <span className="font-semibold text-slate-800">{previewData?.fileName}</span>.
              </p>
              {summary.invalid > 0 && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <span>
                    {summary.invalid} invalid row{summary.invalid === 1 ? '' : 's'} will be skipped.
                    You can download the error report on the previous step to fix and re-upload them later.
                  </span>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 pt-4">
              <button
                type="button"
                onClick={() => setStep(4)}
                disabled={isConfirming}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100 disabled:opacity-50"
              >
                <ArrowLeft className="h-4 w-4" /> Back to Results
              </button>
              <button
                type="button"
                onClick={confirmImport}
                disabled={isConfirming || summary.valid === 0}
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-50"
              >
                {isConfirming && <Loader2 className="h-4 w-4 animate-spin" />}
                {isConfirming
                  ? 'Importing…'
                  : `Import ${summary.valid} valid record${summary.valid === 1 ? '' : 's'}`}
              </button>
            </div>
          </div>
        )}

        {/* Step 6: Success Summary */}
        {step === 6 && confirmResult && (
          <div className="space-y-5 rounded-2xl border border-emerald-200 bg-emerald-50/40 p-6 text-center">
            <CheckCircle2 className="mx-auto h-10 w-10 text-emerald-600" />
            <div className="space-y-1">
              <h4 className="text-base font-extrabold text-slate-900">
                Bulk Import Complete
              </h4>
              <p className="text-xs text-slate-600">
                {confirmResult.imported} {confirmResult.imported === 1 ? singularLower : pluralLower} imported
                {confirmResult.skipped > 0 ? ` · ${confirmResult.skipped} invalid rows skipped` : ''}.
              </p>
            </div>

            <div className="mx-auto max-w-lg rounded-xl border border-slate-200 bg-white p-4 text-xs leading-relaxed text-slate-600">
              {isNominator ? (
                <span>
                  {confirmResult.imported}{' '}
                  {confirmResult.imported === 1 ? singularLower : pluralLower}{' '}
                  {confirmResult.imported === 1 ? 'was' : 'were'} nominated. Your administrator will
                  review them and decide where they join.
                </span>
              ) : isMentor ? (
                <span>
                  Imported mentors are currently marked as &ldquo;Unassigned&rdquo; and can be added
                  to cohorts using &ldquo;Edit cohorts&rdquo;.
                </span>
              ) : (
                <span>
                  Imported trainees are marked as &ldquo;Not in a cohort&rdquo; and can be added to
                  cohorts using &ldquo;Add to cohort&rdquo; or &ldquo;Bulk Assign to Cohort&rdquo;.
                </span>
              )}
            </div>

            <div className="flex justify-center pt-1">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl bg-emerald-600 px-6 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700"
              >
                Done
              </button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
