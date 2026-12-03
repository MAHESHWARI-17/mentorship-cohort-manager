import React, { useEffect, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Award, Download, Pencil, Search, Trash2, Upload, Users } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { Card, CardHeader, CardTitle, CardBody } from '../../components/Card';
import { DataTable, PersonCell } from '../../components/DataTable';
import { Modal } from '../../components/Modal';
import { NomineeForm } from '../../components/NomineeForm';
import { BulkUploadModal } from '../../components/bulk/BulkUploadModal';
import { downloadBulkTemplate } from '../../components/bulk/useBulkUpload';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';

const formatDate = (value) => (value ? new Date(value).toLocaleDateString() : '—');

/**
 * Nominator workspace. Nominators are independent of cohorts: they only nominate
 * trainees and mentors and see the people they nominated. An admin decides which
 * cohort each nominee joins.
 */
export default function NominatorDashboard() {
  const [activeTab, setActiveTab] = useState('trainees'); // 'trainees' | 'mentors'
  const kind = activeTab === 'trainees' ? 'trainee' : 'mentor';
  const queryClient = useQueryClient();
  const { showToast } = useToast();

  const [search, setSearch] = useState('');
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(10);
  const [editingNominee, setEditingNominee] = useState(null);
  const [deletingNominee, setDeletingNominee] = useState(null);
  const [isBulkOpen, setIsBulkOpen] = useState(false);
  const [isDownloadingTemplate, setIsDownloadingTemplate] = useState(false);
  const debouncedSearch = useDebouncedValue(search);

  useEffect(() => {
    setSearch('');
    setPage(1);
    setEditingNominee(null);
    setDeletingNominee(null);
    setIsBulkOpen(false);
  }, [activeTab]);
  useEffect(() => setPage(1), [debouncedSearch, limit]);

  const { data: dashboard } = useQuery({
    queryKey: ['nominatorDashboard'],
    queryFn: async () => (await api.get('/nominator/dashboard')).data,
  });

  const { data: nominees, isLoading } = useQuery({
    queryKey: ['myNominees', kind, debouncedSearch, page, limit],
    queryFn: async () => {
      const res = await api.get(`/nominations/mine/${kind}s`, {
        params: { search: debouncedSearch || undefined, page, limit },
      });
      return res.data;
    },
    placeholderData: (previous) => previous,
  });

  const nominateMutation = useMutation({
    mutationFn: async (payload) => (await api.post(`/nominations/${kind}s`, payload)).data,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['myNominees'] });
      queryClient.invalidateQueries({ queryKey: ['nominatorDashboard'] });
      showToast(`${kind === 'trainee' ? 'Trainee' : 'Mentor'} nominated successfully`);
    },
    onError: (err) => showToast(err.response?.data?.detail || `Failed to nominate ${kind}`, 'error'),
  });

  const updateMutation = useMutation({
    mutationFn: async ({ id, payload }) => (await api.put(`/nominations/mine/${kind}s/${id}`, payload)).data,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['myNominees'] });
      queryClient.invalidateQueries({ queryKey: ['nominatorDashboard'] });
      showToast(`${kind === 'trainee' ? 'Trainee' : 'Mentor'} details updated`);
      setEditingNominee(null);
    },
    onError: (err) => {
      const detail = err.response?.data?.detail;
      showToast(typeof detail === 'string' ? detail : `Failed to update ${kind}`, 'error');
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (nominee) => (await api.delete(`/nominations/mine/${kind}s/${nominee.id}`)).data,
    onSuccess: () => {
      setDeletingNominee(null);
      if ((nominees?.items?.length || 0) <= 1 && page > 1) {
        setPage((current) => Math.max(1, current - 1));
      }
      queryClient.invalidateQueries({ queryKey: ['myNominees'] });
      queryClient.invalidateQueries({ queryKey: ['nominatorDashboard'] });
      showToast(`${kind === 'trainee' ? 'Trainee' : 'Mentor'} deleted successfully`);
    },
    onError: (err) => {
      const detail = err.response?.data?.detail;
      showToast(typeof detail === 'string' ? detail : `Failed to delete ${kind}`, 'error');
    },
  });

  const columns = [
    { key: 'name', header: kind === 'trainee' ? 'Trainee' : 'Mentor', render: (row) => <PersonCell primary={row.name} secondary={row.email} /> },
    { key: 'employeeId', header: 'Employee ID', render: (row) => <span className="font-mono text-xs bg-slate-100 px-2 py-0.5 rounded">{row.employeeId || '—'}</span> },
    { key: 'location', header: 'Location', render: (row) => row.location || '—' },
    { key: 'timezone', header: 'Time zone', render: (row) => <span className="text-xs text-slate-500">{row.timezone || '—'}</span> },
    { key: 'createdAt', header: 'Nominated on', render: (row) => formatDate(row.createdAt) },
    {
      key: 'actions',
      header: 'Actions',
      render: (row) => (
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setEditingNominee(row)}
            aria-label={`Edit ${row.name}`}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-2 text-xs font-bold text-indigo-700 hover:bg-indigo-50"
          >
            <Pencil className="h-3.5 w-3.5" />Edit
          </button>
          <button
            type="button"
            onClick={() => setDeletingNominee(row)}
            aria-label={`Delete ${row.name}`}
            className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-lg px-2.5 py-2 text-xs font-bold text-rose-700 hover:bg-rose-50"
          >
            <Trash2 className="h-3.5 w-3.5" />Delete
          </button>
        </div>
      ),
    },
  ];

  const tabs = [
    { key: 'trainees', label: `Nominate Trainees (${dashboard?.totalTraineesNominated ?? 0})`, icon: Users },
    { key: 'mentors', label: `Nominate Mentors (${dashboard?.totalMentorsNominated ?? 0})`, icon: Award },
  ];

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-extrabold text-slate-900 tracking-tight">Nominations</h1>
        <p className="text-sm text-slate-500 mt-1">
          Nominate trainees and mentors. Your administrator reviews every nomination and decides where each person joins.
        </p>
      </div>

      <div className="flex items-center gap-2 border-b border-slate-200">
        {tabs.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            onClick={() => setActiveTab(key)}
            className={`pb-3 px-4 text-xs font-bold flex items-center gap-2 border-b-2 transition-all ${
              activeTab === key
                ? 'border-emerald-600 text-emerald-700'
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Icon className="w-4 h-4" />
            <span>{label}</span>
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 items-start">
        <Card className="lg:col-span-1 border-emerald-100">
          <CardHeader>
            <CardTitle subtitle="Nominations are reviewed by your administrator">
              Nominate {kind === 'trainee' ? 'Trainee' : 'Mentor'}
            </CardTitle>
          </CardHeader>
          <CardBody className="p-6">
            <NomineeForm
              key={kind}
              kind={kind}
              isPending={nominateMutation.isPending}
              onSubmit={(payload) => nominateMutation.mutateAsync(payload)}
            />
          </CardBody>
        </Card>

        <div className="lg:col-span-2 space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
            <h3 className="text-sm font-bold text-slate-800">
              Your Nominated {kind === 'trainee' ? 'Trainees' : 'Mentors'}
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <div className="relative w-full sm:w-64">
                <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search name, email, ID, location…"
                  className="w-full pl-10 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
              </div>
              <button
                type="button"
                onClick={async () => {
                  setIsDownloadingTemplate(true);
                  try {
                    await downloadBulkTemplate(kind);
                    showToast(`${kind === 'trainee' ? 'Trainee' : 'Mentor'} bulk upload template downloaded`);
                  } catch (err) {
                    showToast(err.response?.data?.detail || 'Failed to download template', 'error');
                  } finally {
                    setIsDownloadingTemplate(false);
                  }
                }}
                disabled={isDownloadingTemplate}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-bold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
              >
                <Download className="w-4 h-4 text-slate-600" />
                {isDownloadingTemplate ? 'Downloading…' : 'Download Template'}
              </button>
              <button
                type="button"
                onClick={() => setIsBulkOpen(true)}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-bold text-white shadow-sm hover:bg-emerald-700"
              >
                <Upload className="w-4 h-4" />
                Bulk Upload {kind === 'trainee' ? 'Trainees' : 'Mentors'}
              </button>
            </div>
          </div>

          <DataTable
            columns={columns}
            rows={nominees?.items || []}
            loading={isLoading}
            emptyMessage={
              debouncedSearch
                ? 'No nominations match your search.'
                : `You have not nominated any ${kind}s yet. Use the form to add one.`
            }
            pagination={{
              page,
              limit,
              total: nominees?.total || 0,
              onPageChange: setPage,
              onLimitChange: setLimit,
            }}
          />
        </div>
      </div>

      <Modal
        isOpen={!!editingNominee}
        onClose={() => { if (!updateMutation.isPending) setEditingNominee(null); }}
        title={`Edit ${kind === 'trainee' ? 'trainee' : 'mentor'} · ${editingNominee?.name || ''}`}
        maxWidth="max-w-lg"
      >
        {editingNominee && (
          <NomineeForm
            key={editingNominee.id}
            kind={kind}
            initialValues={editingNominee}
            isPending={updateMutation.isPending}
            onCancel={() => setEditingNominee(null)}
            onSubmit={(payload) => updateMutation.mutateAsync({ id: editingNominee.id, payload })}
          />
        )}
      </Modal>

      <BulkUploadModal
        kind={kind}
        role="nominator"
        isOpen={isBulkOpen}
        onClose={() => setIsBulkOpen(false)}
        onImported={() => {
          queryClient.invalidateQueries({ queryKey: ['myNominees'] });
          queryClient.invalidateQueries({ queryKey: ['nominatorDashboard'] });
        }}
      />

      <Modal
        isOpen={!!deletingNominee}
        onClose={() => { if (!deleteMutation.isPending) setDeletingNominee(null); }}
        title={`Delete ${kind === 'trainee' ? 'Trainee' : 'Mentor'}`}
        maxWidth="max-w-md"
      >
        {deletingNominee && (
          <div className="space-y-4">
            <p className="text-sm text-slate-600">
              Are you sure you want to delete <strong className="text-slate-900">{deletingNominee.name}</strong> ({deletingNominee.email}) from your nominations?
            </p>
            <div className="flex justify-end gap-2 border-t border-slate-100 pt-4">
              <button
                type="button"
                disabled={deleteMutation.isPending}
                onClick={() => setDeletingNominee(null)}
                className="rounded-xl px-4 py-2 text-xs font-bold text-slate-600 hover:bg-slate-100"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleteMutation.isPending}
                onClick={() => deleteMutation.mutate(deletingNominee)}
                className="rounded-xl bg-rose-600 px-5 py-2.5 text-xs font-bold text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {deleteMutation.isPending ? 'Deleting…' : `Delete ${kind === 'trainee' ? 'Trainee' : 'Mentor'}`}
              </button>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
