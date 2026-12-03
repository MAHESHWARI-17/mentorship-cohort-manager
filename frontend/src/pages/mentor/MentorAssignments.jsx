import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, CalendarClock, ClipboardList, Plus, Trash2 } from 'lucide-react';
import api from '../../api/client';
import { EmptyState } from '../../components/EmptyState';
import MicrosoftDrafts from '../../components/MicrosoftDrafts';
import { Modal } from '../../components/Modal';
import { useToast } from '../../context/ToastContext';
import { requireArrayResponse, unwrapArrayResponse } from '../../utils/arrayResponse';

const localDateTimeValue = (date) => {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
};

const displayDate = (value) => value ? new Date(value).toLocaleString() : 'No deadline';

export default function MentorAssignments() {
  const [params, setParams] = useSearchParams();
  const cohortId = params.get('cohortId') || '';
  const [batchId, setBatchId] = useState(params.get('batchId') || '');
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [expandedId, setExpandedId] = useState(null);
  const [scores, setScores] = useState({});
  const [form, setForm] = useState({ title: '', instructions: '', dueAt: '' });
  const [prepareOutlook, setPrepareOutlook] = useState(false);
  const outlookWindowRef = useRef(null);
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const { data: cohortResponse = [] } = useQuery({
    queryKey: ['mentorCohorts'],
    queryFn: async () => requireArrayResponse((await api.get('/mentor/cohorts')).data, 'cohorts'),
  });
  const cohorts = unwrapArrayResponse(cohortResponse, 'cohorts') || [];
  const activeCohort = cohorts.find((cohort) => String(cohort.id) === String(cohortId));

  const { data: batches = [], isLoading: batchesLoading } = useQuery({
    queryKey: ['mentorAssignmentBatches', cohortId],
    queryFn: async () => requireArrayResponse((await api.get('/batches/', { params: { cohort_id: cohortId, limit: 100 } })).data, 'batches'),
    enabled: !!cohortId,
  });
  const selectedBatch = batches.find((batch) => String(batch.id) === String(batchId));

  useEffect(() => {
    if (batches.length && !batches.some((batch) => String(batch.id) === String(batchId))) {
      setBatchId(batches[0].id);
      const next = new URLSearchParams(params);
      next.set('batchId', batches[0].id);
      setParams(next, { replace: true });
    }
  }, [batches, batchId, params, setParams]);

  const { data: assignments = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['mentorBatchAssignments', batchId],
    queryFn: async () => requireArrayResponse((await api.get('/batch-assignments', { params: { batch_id: batchId } })).data, 'assignments'),
    enabled: !!batchId,
  });

  const { data: batchDetails } = useQuery({
    queryKey: ['mentorBatchAssignmentDetails', batchId],
    queryFn: async () => (await api.get(`/batches/${batchId}`)).data,
    enabled: !!batchId && !!expandedId,
  });
  const trainees = useMemo(() => batchDetails?.trainees || [], [batchDetails]);

  const createMutation = useMutation({
    mutationFn: async () => api.post('/batch-assignments', {
      batchId,
      title: form.title.trim(),
      instructions: form.instructions.trim(),
      dueAt: new Date(form.dueAt).toISOString(),
    }),
    onSuccess: async (response) => {
      const shouldPrepare = prepareOutlook;
      setPrepareOutlook(false);
      if (shouldPrepare) {
        try {
          const prepared = await api.post(`/integrations/prepare/assignment/${response.data.id}`);
          const rawUrl = Array.isArray(prepared.data) ? prepared.data[0]?.url : prepared.data?.url;
          const mailUrl = rawUrl ? rawUrl.replace(/\+/g, '%20') : '';
          if (mailUrl && outlookWindowRef.current && !outlookWindowRef.current.closed) {
            outlookWindowRef.current.location.href = mailUrl;
          } else if (mailUrl) {
            window.open(mailUrl, '_blank', 'noopener,noreferrer');
          } else {
            throw new Error('Outlook did not return an assignment email link');
          }
          showToast('Assignment created. Review the prefilled Outlook email and click Send manually.', 'success');
        } catch (err) {
          if (outlookWindowRef.current && !outlookWindowRef.current.closed) outlookWindowRef.current.close();
          showToast(err.response?.data?.detail || err.message || 'Assignment created, but Outlook email could not be prepared.', 'error');
        }
      } else {
        showToast('Assignment created', 'success');
      }
      await queryClient.invalidateQueries({ queryKey: ['mentorBatchAssignments', batchId] });
      setIsCreateOpen(false);
      setForm({ title: '', instructions: '', dueAt: '' });
    },
    onError: (err) => {
      if (outlookWindowRef.current && !outlookWindowRef.current.closed) outlookWindowRef.current.close();
      showToast(err.response?.data?.detail || 'Could not create assignment', 'error');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (assignmentId) => api.delete(`/batch-assignments/${assignmentId}`),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['mentorBatchAssignments', batchId] });
      showToast('Assignment deleted', 'success');
    },
    onError: (err) => showToast(err.response?.data?.detail || 'Could not delete assignment', 'error'),
  });

  const gradeMutation = useMutation({
    mutationFn: async ({ assignmentId, traineeId, score }) => api.put(`/batch-assignments/${assignmentId}/grades/${traineeId}`, { score: Number(score) }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['mentorBatchAssignments', batchId] });
      showToast('Score saved', 'success');
    },
    onError: (err) => showToast(err.response?.data?.detail || 'Could not save score', 'error'),
  });

  const uploadFileMutation = useMutation({
    mutationFn: async ({ assignmentId, traineeId, file }) => {
      const data = new FormData();
      data.append('file', file);
      return api.post(`/batch-assignments/${assignmentId}/files/${traineeId}`, data, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['mentorBatchAssignments', batchId] });
      showToast('Trainee file uploaded', 'success');
    },
    onError: (err) => showToast(err.response?.data?.detail || 'Could not upload the file', 'error'),
  });

  const removeFileMutation = useMutation({
    mutationFn: async ({ assignmentId, traineeId }) => api.delete(`/batch-assignments/${assignmentId}/files/${traineeId}`),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['mentorBatchAssignments', batchId] });
      showToast('Trainee file removed', 'success');
    },
    onError: (err) => showToast(err.response?.data?.detail || 'Could not remove the file', 'error'),
  });

  const downloadFile = async (assignmentId, traineeId, filename) => {
    try {
      const response = await api.get(`/batch-assignments/${assignmentId}/files/${traineeId}`, { responseType: 'blob' });
      const objectUrl = URL.createObjectURL(response.data);
      const anchor = document.createElement('a');
      anchor.href = objectUrl;
      anchor.download = filename || 'assignment-file';
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(objectUrl);
    } catch (err) {
      showToast(err.response?.data?.detail || 'Could not download the file', 'error');
    }
  };

  const backPath = cohortId ? `/mentor/dashboard?cohortId=${encodeURIComponent(cohortId)}` : '/mentor/dashboard';
  const minDeadline = localDateTimeValue(new Date());

  return (
    <main className="mx-auto max-w-6xl px-4 py-5 sm:px-6 lg:px-8">
      <Link to={backPath} className="mb-4 inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-slate-900"><ArrowLeft className="h-4 w-4" /> Back to cohort</Link>
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <p className="text-xs font-bold uppercase tracking-wide text-emerald-700">{activeCohort?.name || 'Mentor workspace'}</p>
          <h1 className="mt-1 text-2xl font-bold text-slate-900">Batch Assignments</h1>
          <p className="mt-1 text-sm text-slate-500">Create batch-specific work, set deadlines, and record trainee scores out of 10.</p>
        </div>
        <button type="button" onClick={() => setIsCreateOpen(true)} disabled={!batchId} className="inline-flex items-center gap-2 rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-bold text-white hover:bg-emerald-800 disabled:cursor-not-allowed disabled:opacity-50"><Plus className="h-4 w-4" />Create Assignment</button>
      </header>

      <section className="mt-5 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <label htmlFor="assignment-batch" className="block text-xs font-bold uppercase tracking-wide text-slate-500">Select batch</label>
        <select id="assignment-batch" value={batchId} onChange={(event) => { setBatchId(event.target.value); const next = new URLSearchParams(params); if (event.target.value) next.set('batchId', event.target.value); else next.delete('batchId'); setParams(next); setExpandedId(null); }} disabled={batchesLoading || batches.length === 0} className="mt-2 w-full max-w-xl rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm text-slate-800 focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-100">
          <option value="">{batchesLoading ? 'Loading batches…' : batches.length ? 'Choose a batch' : 'No batches in this cohort'}</option>
          {batches.map((batch) => <option key={batch.id} value={batch.id}>{batch.name} · {batch.traineeCount} trainees</option>)}
        </select>
      </section>

      <section className="mt-6">
        <div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-bold uppercase tracking-wide text-slate-600">Assignments</h2><span className="text-xs text-slate-500">{assignments.length} total</span></div>
        {!batchId ? (
          <EmptyState icon={ClipboardList} title="Select a batch" description="Choose a batch to view and manage its assignments." />
        ) : isLoading ? (
          <div className="rounded-2xl border border-slate-200 p-10 text-center text-sm text-slate-500">Loading assignments…</div>
        ) : isError ? (
          <div className="rounded-2xl border border-rose-200 bg-rose-50 p-8 text-center text-sm text-rose-700">{error?.response?.data?.detail || 'Could not load assignments.'}<button type="button" onClick={() => refetch()} className="ml-3 font-bold underline">Retry</button></div>
        ) : assignments.length ? (
          <div className="space-y-3">
            {assignments.map((assignment) => (
              <article key={assignment.id} className="rounded-2xl border border-slate-200 bg-white shadow-sm">
                <div className="flex flex-wrap items-start justify-between gap-4 p-4 sm:p-5">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2"><h3 className="text-base font-bold text-slate-900">{assignment.title}</h3><span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-bold text-indigo-700">10 points</span></div>
                    <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-slate-600">{assignment.instructions}</p>
                    <p className="mt-3 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500"><CalendarClock className="h-3.5 w-3.5" />Due {displayDate(assignment.dueAt)}</p>
                    <MicrosoftDrafts kind="assignment" id={assignment.id} auto={false} />
                  </div>
                  <div className="flex items-center gap-2">
                    <button type="button" onClick={() => setExpandedId(expandedId === assignment.id ? null : assignment.id)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">{expandedId === assignment.id ? 'Hide scores' : 'Score trainees'}</button>
                    <button type="button" disabled={deleteMutation.isPending} onClick={() => { if (window.confirm(`Delete “${assignment.title}” and its scores?`)) deleteMutation.mutate(assignment.id); }} className="rounded-lg p-2 text-slate-400 hover:bg-rose-50 hover:text-rose-700" title="Delete assignment"><Trash2 className="h-4 w-4" /></button>
                  </div>
                </div>
                {expandedId === assignment.id && (
                  <div className="border-t border-slate-100 bg-slate-50/70 p-4 sm:p-5">
                    <h4 className="mb-3 text-xs font-bold uppercase tracking-wide text-slate-600">Trainee scores · out of 10</h4>
                    {trainees.length ? <div className="space-y-2">{trainees.map((trainee) => {
                      const savedScore = assignment.grades?.[trainee.traineeId]?.score;
                      const scoreKey = `${assignment.id}:${trainee.traineeId}`;
                      const score = scores[scoreKey] ?? (savedScore ?? '');
                      const fileInfo = assignment.files?.[trainee.traineeId];
                      const isUploading = uploadFileMutation.isPending && uploadFileMutation.variables?.traineeId === trainee.traineeId && uploadFileMutation.variables?.assignmentId === assignment.id;
                      return <div key={trainee.traineeId} className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white p-3 sm:flex-row sm:items-center sm:justify-between">
                        <div className="min-w-0"><p className="text-sm font-semibold text-slate-800">{trainee.name}</p><p className="text-xs text-slate-500">{trainee.employeeId || trainee.email}</p>
                          {fileInfo && <div className="mt-1 flex flex-wrap items-center gap-2 text-xs"><span className="max-w-52 truncate text-emerald-800" title={fileInfo.filename}>{fileInfo.filename} · {(fileInfo.size / 1024).toFixed(0)} KB</span><button type="button" onClick={() => downloadFile(assignment.id, trainee.traineeId, fileInfo.filename)} className="font-semibold text-indigo-700 hover:text-indigo-900">Download</button><button type="button" disabled={removeFileMutation.isPending} onClick={() => removeFileMutation.mutate({ assignmentId: assignment.id, traineeId: trainee.traineeId })} className="font-semibold text-rose-700 hover:text-rose-900">Remove</button></div>}
                        </div>
                        <div className="flex flex-wrap items-center gap-2">
                          <label className="cursor-pointer rounded-lg border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50">{isUploading ? 'Uploading…' : fileInfo ? 'Replace file' : 'Upload file'}<input type="file" disabled={isUploading} className="sr-only" onChange={(event) => { const file = event.target.files?.[0]; if (!file) return; if (file.size > 10 * 1024 * 1024) { showToast('Files must be 10 MB or smaller', 'error'); event.target.value = ''; return; } uploadFileMutation.mutate({ assignmentId: assignment.id, traineeId: trainee.traineeId, file }); event.target.value = ''; }} /></label>
                          <input type="number" min="0" max="10" step="0.5" value={score} onChange={(event) => setScores((prev) => ({ ...prev, [scoreKey]: event.target.value }))} aria-label={`Score for ${trainee.name}`} className="w-24 rounded-lg border border-slate-200 px-2.5 py-2 text-sm" placeholder="0–10" /><span className="text-xs text-slate-500">/ 10</span><button type="button" disabled={score === '' || Number(score) < 0 || Number(score) > 10 || gradeMutation.isPending} onClick={() => gradeMutation.mutate({ assignmentId: assignment.id, traineeId: trainee.traineeId, score })} className="rounded-lg bg-slate-900 px-3 py-2 text-xs font-bold text-white disabled:opacity-50">Save score</button>
                        </div>
                      </div>;
                    })}</div> : <p className="text-sm text-slate-500">No trainees are currently in this batch.</p>}
                  </div>
                )}
              </article>
            ))}
          </div>
        ) : (
          <EmptyState icon={ClipboardList} title="No assignments yet" description="Create the first assignment for this batch and add a deadline." />
        )}
      </section>

      <Modal isOpen={isCreateOpen} onClose={() => { setIsCreateOpen(false); setPrepareOutlook(false); }} title="Create Batch Assignment" maxWidth="max-w-xl">
        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault();
            if (prepareOutlook) {
              outlookWindowRef.current = window.open('about:blank', '_blank');
              if (outlookWindowRef.current) {
                outlookWindowRef.current.document.title = 'Preparing Outlook email…';
                outlookWindowRef.current.document.body.innerHTML = '<p style="font-family:Arial;padding:24px">Preparing your Outlook assignment email…</p>';
              }
            }
            createMutation.mutate();
          }}
        >
          <div className="rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-600">Batch: <strong className="text-slate-800">{selectedBatch?.name || 'Select a batch'}</strong> · Maximum score: <strong className="text-slate-800">10 points</strong></div>
          <label className="block text-xs font-bold text-slate-700">Assignment title<input required maxLength={160} value={form.title} onChange={(event) => setForm((prev) => ({ ...prev, title: event.target.value }))} className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-normal focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-100" placeholder="e.g. Build a REST API" /></label>
          <label className="block text-xs font-bold text-slate-700">Instructions<textarea required maxLength={10000} rows={5} value={form.instructions} onChange={(event) => setForm((prev) => ({ ...prev, instructions: event.target.value }))} className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-normal focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-100" placeholder="Describe the task and what trainees should deliver." /></label>
          <label className="block text-xs font-bold text-slate-700">Deadline<input required type="datetime-local" min={minDeadline} value={form.dueAt} onChange={(event) => setForm((prev) => ({ ...prev, dueAt: event.target.value }))} className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm font-normal focus:border-emerald-500 focus:outline-none focus:ring-2 focus:ring-emerald-100" /></label>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={prepareOutlook}
              onChange={(event) => setPrepareOutlook(event.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-emerald-700 focus:ring-emerald-500"
            />
            Prepare Outlook assignment email (manual send)
          </label>
          <div className="flex justify-end gap-2 border-t border-slate-100 pt-4"><button type="button" onClick={() => { setIsCreateOpen(false); setPrepareOutlook(false); }} className="rounded-xl border border-slate-200 px-4 py-2.5 text-sm font-semibold text-slate-700">Cancel</button><button type="submit" disabled={createMutation.isPending} className="rounded-xl bg-emerald-700 px-4 py-2.5 text-sm font-bold text-white disabled:opacity-50">{createMutation.isPending ? 'Creating…' : 'Create Assignment'}</button></div>
        </form>
      </Modal>
    </main>
  );
}
