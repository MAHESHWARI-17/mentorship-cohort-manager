import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, AlertTriangle, ArrowLeft, CheckCircle2, Users } from 'lucide-react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { Modal } from './Modal';
import { Badge } from './Badge';

/**
 * Bulk assign selected nominees (trainees or mentors) to one or more open (non-closed) cohorts.
 * - Trainees: assigned to single cohort (pool trainees only, those already in cohort are excluded)
 * - Mentors: can be assigned to multiple cohorts (shows existing assignments and allows adding more)
 */
export function BulkAssignCohortModal({ kind = 'trainee', isOpen, onClose, selectedRows = [], onDone }) {
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [step, setStep] = useState('select'); // 'select' | 'confirm' | 'result'
  const [selectedCohortId, setSelectedCohortId] = useState('');
  const [resultData, setResultData] = useState(null);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (isOpen) {
      setStep('select');
      setSelectedCohortId('');
      setResultData(null);
      setErrorMsg('');
    }
  }, [isOpen]);

  const { data: cohortsData, isLoading: cohortsLoading } = useQuery({
    queryKey: ['cohorts', 'forAllocation'],
    queryFn: async () => (await api.get('/cohorts?limit=100')).data,
    enabled: isOpen,
  });

  const openCohorts = useMemo(
    () => (cohortsData?.items || []).filter((c) => c.status !== 'closed'),
    [cohortsData]
  );

  const selectedCohort = useMemo(
    () => openCohorts.find((c) => c.id === selectedCohortId) || null,
    [openCohorts, selectedCohortId]
  );

  const eligibleRows = useMemo(
    () => kind === 'mentor' 
      ? selectedRows 
      : selectedRows.filter((row) => !row.cohortId),
    [selectedRows, kind]
  );
  const alreadyAssignedRows = useMemo(
    () => kind === 'mentor'
      ? [] 
      : selectedRows.filter((row) => !!row.cohortId),
    [selectedRows, kind]
  );

  const assignMutation = useMutation({
    mutationFn: async () => {
      const ids = kind === 'mentor' 
        ? selectedRows.map((row) => row.id) 
        : eligibleRows.map((row) => row.id);
      const res = await api.post(`/cohorts/${selectedCohortId}/${kind}s/allocate`, { ids });
      return res.data;
    },
    onMutate: () => {
      setErrorMsg('');
    },
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['adminNominees'] });
      queryClient.invalidateQueries({ queryKey: ['nomineePool'] });
      queryClient.invalidateQueries({ queryKey: ['cohorts'] });
      queryClient.invalidateQueries({ queryKey: ['cohort', selectedCohortId] });
      kind === 'trainee' && queryClient.invalidateQueries({ queryKey: ['cohortTrainees', selectedCohortId] });
      kind === 'mentor' && queryClient.invalidateQueries({ queryKey: ['cohortMentors', selectedCohortId] });
      setResultData(data);
      setStep('result');
      const count = data.allocated ?? data.summary?.assigned ?? 0;
      const pluralKind = kind === 'mentor' ? 'mentor' : 'trainee';
      showToast(
        `${count} ${pluralKind}${count === 1 ? '' : 's'} assigned to ${data.cohortName || selectedCohort?.name || 'cohort'}`
      );
    },
    onError: (err) => {
      const msg = err.response?.data?.detail || 'Failed to assign trainees to cohort';
      setErrorMsg(msg);
      showToast(msg, 'error');
    },
  });

  const handleClose = () => {
    if (assignMutation.isPending) return;
    if (step === 'result') {
      onDone?.();
    } else {
      onClose();
    }
  };

  const nonAssignedResults = useMemo(() => {
    if (!resultData) return [];
    return [
      ...(resultData.skipped || []).map((item) => ({ ...item, outcome: 'skipped' })),
      ...(resultData.failed || []).map((item) => ({ ...item, outcome: 'failed' })),
    ];
  }, [resultData]);

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={`Bulk Assign ${kind === 'mentor' ? 'Mentors' : 'Trainees'} to Cohort`}
      maxWidth="max-w-3xl"
    >
      <div className="space-y-5">
        {errorMsg && (
          <div className="flex items-start gap-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3.5 text-xs text-rose-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
            <div className="flex-1">{errorMsg}</div>
          </div>
        )}

        {/* Step 1: Select cohort */}
        {step === 'select' && (
          <div className="space-y-5">
            {alreadyAssignedRows.length > 0 && (
              <div className="flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-900">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div className="space-y-1">
                  <p className="font-bold">
                    These {alreadyAssignedRows.length} trainee{alreadyAssignedRows.length === 1 ? ' is' : 's are'} already in a cohort and will NOT be moved:
                  </p>
                  <p className="text-amber-800">
                    Use &ldquo;Edit cohort&rdquo; on an individual row if you need to move someone between cohorts.
                  </p>
                  <ul className="mt-1 list-disc pl-4 space-y-0.5">
                    {alreadyAssignedRows.map((row) => (
                      <li key={row.id}>
                        <span className="font-semibold">{row.name}</span> ({row.employeeId || 'No ID'}) —{' '}
                        {selectedCohortId && row.cohortId === selectedCohortId
                          ? 'already in this cohort'
                          : row.cohortName || 'Already in a cohort'}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            )}

            <div className="space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Selected Trainees ({selectedRows.length})
              </h4>
              <div className="max-h-48 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200 bg-white">
                {selectedRows.map((row) => {
                  const isSameCohort = selectedCohortId && row.cohortId === selectedCohortId;
                  return (
                    <div key={row.id} className="flex items-center justify-between gap-3 px-3.5 py-2.5 text-xs">
                      <div className="min-w-0">
                        <span className="font-semibold text-slate-800">{row.name}</span>{' '}
                        <span className="font-mono text-[11px] text-slate-500">
                          ({row.employeeId || '—'})
                        </span>
                      </div>
                      <div className="shrink-0">
                        {row.cohortId ? (
                          <Badge variant={isSameCohort ? 'draft' : 'active'}>
                            {isSameCohort ? 'already in this cohort' : row.cohortName || 'In a cohort'}
                          </Badge>
                        ) : (
                          <Badge variant="draft">Not in a cohort</Badge>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="space-y-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                Select Target Cohort
              </h4>
              <div className="max-h-56 space-y-2 overflow-y-auto rounded-xl border border-slate-200 p-3">
                {cohortsLoading ? (
                  <p className="p-3 text-center text-xs text-slate-500">Loading cohorts…</p>
                ) : openCohorts.length === 0 ? (
                  <p className="p-3 text-center text-xs text-slate-500">
                    No open cohorts available. Create a cohort first on the Cohorts page.
                  </p>
                ) : (
                  openCohorts.map((cohort) => {
                    const checked = selectedCohortId === cohort.id;
                    return (
                      <label
                        key={cohort.id}
                        className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-2.5 transition-colors ${
                          checked
                            ? 'border-emerald-500 bg-emerald-50/60'
                            : 'border-transparent hover:bg-slate-50'
                        }`}
                      >
                        <input
                          type="radio"
                          name="bulk-assign-cohort"
                          checked={checked}
                          onChange={() => setSelectedCohortId(cohort.id)}
                          className="h-4 w-4 accent-emerald-600"
                        />
                        <span className="text-sm font-semibold text-slate-800">{cohort.name}</span>
                        <span className="ml-auto">
                          <Badge variant={cohort.status === 'active' ? 'active' : 'draft'}>
                            {cohort.status}
                          </Badge>
                        </span>
                      </label>
                    );
                  })
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <span className="text-xs text-slate-500">
                {eligibleRows.length} eligible {kind}{eligibleRows.length === 1 ? '' : 's'}
                {alreadyAssignedRows.length > 0 ? ` · ${alreadyAssignedRows.length} excluded` : ''}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg('');
                    setStep('confirm');
                  }}
                  disabled={!selectedCohort || eligibleRows.length === 0}
                  className="rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white hover:bg-emerald-700 disabled:opacity-50"
                >
                  Continue
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Step 2: Confirm */}
        {step === 'confirm' && selectedCohort && (
          <div className="space-y-5 rounded-2xl border border-slate-200 bg-slate-50/50 p-6">
            <div className="flex items-start gap-3">
              <div className="rounded-xl bg-emerald-100 p-2.5 text-emerald-700">
                <Users className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <h4 className="text-base font-bold text-slate-900">
                  Assign {eligibleRows.length} {kind}{eligibleRows.length === 1 ? '' : 's'} to{' '}
                  {selectedCohort.name}?
                </h4>
                <p className="text-xs text-slate-600">
                  {eligibleRows.length} eligible {kind}{eligibleRows.length === 1 ? '' : 's'} will be added.
                  {alreadyAssignedRows.length > 0 &&
                    ` ${alreadyAssignedRows.length} already-assigned ${kind}${alreadyAssignedRows.length === 1 ? '' : 's'} will be skipped.`}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/80 pt-4">
              <button
                type="button"
                onClick={() => setStep('select')}
                disabled={assignMutation.isPending}
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100 disabled:opacity-50"
              >
                <ArrowLeft className="h-4 w-4" /> Back
              </button>
              <button
                type="button"
                onClick={() => assignMutation.mutate()}
                disabled={assignMutation.isPending || eligibleRows.length === 0}
                className="rounded-xl bg-emerald-600 px-5 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-emerald-700 disabled:opacity-50"
              >
                {assignMutation.isPending ? 'Assigning…' : 'Confirm assignment'}
              </button>
            </div>
          </div>
        )}

        {/* Step 3: Result */}
        {step === 'result' && resultData && (
          <div className="space-y-5">
            <div className="flex items-center gap-3 rounded-2xl border border-emerald-200 bg-emerald-50/50 p-4">
              <CheckCircle2 className="h-7 w-7 shrink-0 text-emerald-600" />
              <div>
                <h4 className="text-sm font-extrabold text-slate-900">
                  Bulk Assignment Complete — {resultData.cohortName || selectedCohort?.name}
                </h4>
                <p className="text-xs text-slate-600">
                  Batch ID: <span className="font-mono">{resultData.batchId}</span>
                </p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-3">
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-emerald-700">Assigned</p>
                <p className="mt-1 text-2xl font-extrabold text-emerald-700">
                  {resultData.summary?.assigned ?? resultData.allocated ?? 0}
                </p>
              </div>
              <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-amber-700">Skipped</p>
                <p className="mt-1 text-2xl font-extrabold text-amber-700">
                  {resultData.summary?.skipped ?? resultData.skipped?.length ?? 0}
                </p>
              </div>
              <div className="rounded-xl border border-rose-200 bg-rose-50/60 p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wider text-rose-700">Failed</p>
                <p className="mt-1 text-2xl font-extrabold text-rose-700">
                  {resultData.summary?.failed ?? resultData.failed?.length ?? 0}
                </p>
              </div>
            </div>

            {nonAssignedResults.length > 0 && (
              <div className="space-y-2">
                <h5 className="text-xs font-bold uppercase tracking-wider text-slate-600">
                  Skipped &amp; Failed Records
                </h5>
                <div className="overflow-x-auto rounded-xl border border-slate-200">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] uppercase text-slate-500">
                      <tr>
                        <th className="px-3.5 py-2.5">{kind === 'mentor' ? 'Mentor' : 'Trainee'}</th>
                        <th className="px-3.5 py-2.5">Code</th>
                        <th className="px-3.5 py-2.5">Reason</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 bg-white">
                      {nonAssignedResults.map((item, idx) => (
                        <tr key={`${item.id}-${idx}`}>
                          <td className="px-3.5 py-2.5">
                            <div className="font-semibold text-slate-800">{item.name || item.id}</div>
                            {item.employeeId && (
                              <div className="font-mono text-[11px] text-slate-500">{item.employeeId}</div>
                            )}
                          </td>
                          <td className="px-3.5 py-2.5">
                            <Badge variant={item.outcome === 'failed' ? 'danger' : 'draft'}>
                              {item.code || item.outcome}
                            </Badge>
                          </td>
                          <td className="px-3.5 py-2.5 text-slate-600">{item.reason}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="flex justify-end border-t border-slate-100 pt-4">
              <button
                type="button"
                onClick={onDone}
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
