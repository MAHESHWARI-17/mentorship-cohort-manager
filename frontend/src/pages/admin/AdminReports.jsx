import AssignmentFolderPreview from "../../components/AssignmentFolderPreview";
import React, { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { BarChart3, FileText, LoaderCircle, Printer, RefreshCw } from 'lucide-react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { Card, CardBody } from '../../components/Card';
import '../../styles/AdminReports.css';

const REPORT_SECTIONS = [
  { id: 'overview', label: 'Summary numbers and charts', description: 'Cohorts, mentors, trainees, progress and attendance totals.' },
  { id: 'cohorts', label: 'Cohort performance', description: 'Status, dates, mentor and trainee counts, average progress.' },
  { id: 'mentors', label: 'Mentor details', description: 'Mentor contact, employee ID, assigned trainees, account state, and cohort access.' },
  { id: 'trainees', label: 'Trainee details', description: 'Seven-digit employee ID, Mphasis email, location, mentor, progress, and status.' },
  { id: 'batches', label: 'Training groups and progress', description: 'Batch membership, progress, completion and status.' },
  { id: 'assignments', label: 'Batch assignments and scores', description: 'Assignment deadlines, per-trainee files, and grades out of 10.' },
  { id: 'leadership', label: 'Leadership evaluations', description: 'Competency and behavior ratings, attendance, total scores, feedback, and recommendations.' },
  { id: 'mentorshipSkills', label: 'Mentorship skills', description: 'Ready-now trainees recognized by mentors as having mentorship skills.' },
  { id: 'sessions', label: 'Sessions and attendance', description: 'Session schedule and each trainee’s recorded attendance.' },
];

const number = (value, digits = 0) => Number(value || 0).toLocaleString(undefined, {
  minimumFractionDigits: digits,
  maximumFractionDigits: digits,
});

function reportRequestError(error) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (typeof error?.message === 'string' && error.message.trim()) return error.message;
  return 'Unknown request error';
}

// Cohort member endpoints are paginated; load every page before building the
// report so larger cohorts are not silently truncated.
async function fetchAllPages(path) {
  let page = 1;
  let pages = 1;
  const items = [];
  do {
    const response = await api.get(path, { params: { limit: 100, page } });
    const pageItems = response.data?.items;
    if (!Array.isArray(pageItems)) {
      throw new Error(`Unexpected paginated response from ${path}`);
    }
    items.push(...pageItems);
    pages = Number(response.data.pages) || 1;
    page += 1;
  } while (page <= pages);
  return { items };
}

function HorizontalMetricChart({ title, rows, valueKey, colorClass = 'bg-indigo-500' }) {
  return (
    <div className="rounded-xl border border-slate-200 p-4">
      <h4 className="font-bold text-slate-800 mb-4">{title}</h4>
      {rows.length ? (
        <div className="space-y-3">
          {rows.map((row) => {
            const value = Math.max(0, Math.min(100, Number(row[valueKey] || 0)));
            return (
              <div key={row.id}>
                <div className="flex justify-between gap-3 text-xs mb-1.5">
                  <span className="font-medium text-slate-600 truncate">{row.name}</span>
                  <span className="font-bold text-slate-800 shrink-0">{number(value, 1)}%</span>
                </div>
                <div className="h-2.5 rounded-full bg-slate-100 overflow-hidden">
                  <div className={`h-full rounded-full ${colorClass}`} style={{ width: `${value}%` }} />
                </div>
              </div>
            );
          })}
        </div>
      ) : <p className="text-sm text-slate-400">No cohort data for this chart.</p>}
    </div>
  );
}

function buildReportDataset(cohorts, records) {
  const cohortIds = new Set(cohorts.map((cohort) => String(cohort.id)));
  const mentors = records.flatMap((record) => (record.mentors || []).map((mentor) => ({ ...mentor, reportCohort: record.cohort })));
  const trainees = records.flatMap((record) => (record.trainees || []).map((trainee) => ({ ...trainee, reportCohort: record.cohort })));
  const batches = records.flatMap((record) => (record.groups || []).flatMap((group) => (
    (group.batches || []).map((batch) => ({
      ...batch,
      mentorName: group.mentorName,
      reportCohort: record.cohort,
      analytics: record.batchAnalytics?.[batch.id] || null,
    }))
  )));
  const sessions = batches.flatMap((batch) => (batch.sessions || []).map((session) => ({
    ...session,
    batchName: batch.name,
    mentorName: batch.mentorName,
    reportCohort: batch.reportCohort,
    attendance: session.attendance || [],
  })));
  const assignments = records.flatMap((record) => (record.assignments || []).map((assignment) => ({ ...assignment, reportCohort: record.cohort })));
  const leadershipEvaluations = records.flatMap((record) => (record.leadershipEvaluations || []).map((evaluation) => ({ ...evaluation, reportCohort: record.cohort })));
  const mentorshipSkills = leadershipEvaluations.filter((evaluation) => evaluation.mentorshipSkill && evaluation.recommendation === 'ready_now');

  const cohortRows = cohorts.map((cohort) => {
    const cohortTrainees = trainees.filter((trainee) => String(trainee.cohortId) === String(cohort.id));
    const droppedOutTrainees = cohortTrainees.filter((trainee) => trainee.status === 'dropped_out').length;
    const activeCohortTrainees = cohortTrainees.filter((trainee) => trainee.status !== 'dropped_out');
    const cohortMentors = mentors.filter((mentor) => String(mentor.cohortId) === String(cohort.id));
    const cohortSessions = sessions.filter((session) => String(session.reportCohort?.id) === String(cohort.id));
    const marked = cohortSessions.flatMap((session) => session.attendance).filter((entry) => entry.status !== 'not_marked');
    const attended = marked.filter((entry) => ['present', 'late'].includes(entry.status)).length;
    const averageProgress = activeCohortTrainees.length
      ? activeCohortTrainees.reduce((sum, trainee) => sum + Number(trainee.percentComplete || 0), 0) / activeCohortTrainees.length
      : Number(cohort.avgProgress || 0);
    return {
      id: cohort.id,
      name: cohort.name,
      status: cohort.status,
      startDate: cohort.startDate,
      endDate: cohort.endDate,
      mentors: cohortMentors.length || Number(cohort.mentorCount || 0),
      trainees: activeCohortTrainees.length || Number(cohort.activeTraineeCount || 0),
      droppedOutTrainees,
      assignedTrainees: activeCohortTrainees.filter((trainee) => trainee.mentorId || trainee.mentorName).length,
      averageProgress,
      sessions: cohortSessions.length,
      assignments: new Set(assignments.filter((assignment) => String(assignment.reportCohort?.id) === String(cohort.id)).map((assignment) => assignment.assignmentId)).size,
      evaluations: leadershipEvaluations.filter((evaluation) => String(evaluation.reportCohort?.id) === String(cohort.id)).length,
      mentorshipSkills: mentorshipSkills.filter((evaluation) => String(evaluation.reportCohort?.id) === String(cohort.id)).length,
      attendanceRate: marked.length ? (attended / marked.length) * 100 : 0,
    };
  });

  const markedAttendance = sessions.flatMap((session) => session.attendance).filter((entry) => entry.status !== 'not_marked');
  const presentCount = markedAttendance.filter((entry) => entry.status === 'present').length;
  const lateCount = markedAttendance.filter((entry) => entry.status === 'late').length;
  const excusedCount = markedAttendance.filter((entry) => entry.status === 'excused').length;
  const attendedCount = presentCount + lateCount;
  const batchAnalyticsById = Object.fromEntries(batches.map((batch) => [batch.id, batch.analytics]));

  return {
    cohorts: cohortRows,
    mentors,
    trainees,
    batches,
    assignments,
    leadershipEvaluations,
    mentorshipSkills,
    sessions,
    totals: {
      cohortCount: cohortIds.size,
      mentorCount: mentors.length,
      traineeCount: trainees.length,
      activeTrainees: trainees.filter((trainee) => trainee.status !== 'dropped_out').length,
      droppedOutTrainees: trainees.filter((trainee) => trainee.status === 'dropped_out').length,
      assignedTrainees: trainees.filter((trainee) => trainee.status !== 'dropped_out' && (trainee.mentorId || trainee.mentorName)).length,
      batchCount: batches.length,
      sessionCount: sessions.length,
      assignmentCount: new Set(assignments.map((assignment) => assignment.assignmentId)).size,
      assignmentGradeCount: assignments.filter((assignment) => assignment.score !== null && assignment.score !== undefined).length,
      averageAssignmentScore: assignments.some((assignment) => assignment.score !== null && assignment.score !== undefined)
        ? assignments.filter((assignment) => assignment.score !== null && assignment.score !== undefined).reduce((sum, assignment) => sum + Number(assignment.score), 0) / assignments.filter((assignment) => assignment.score !== null && assignment.score !== undefined).length
        : 0,
      leadershipEvaluationCount: leadershipEvaluations.length,
      mentorshipSkillsCount: mentorshipSkills.length,
      averageProgress: trainees.filter((trainee) => trainee.status !== 'dropped_out').length
        ? trainees.filter((trainee) => trainee.status !== 'dropped_out').reduce((sum, trainee) => sum + Number(trainee.percentComplete || 0), 0) / trainees.filter((trainee) => trainee.status !== 'dropped_out').length
        : 0,
      attendanceCount: markedAttendance.length,
      presentCount,
      lateCount,
      absentCount: markedAttendance.filter((entry) => entry.status === 'absent').length,
      excusedCount,
      attendanceRate: markedAttendance.length ? (attendedCount / markedAttendance.length) * 100 : 0,
      completedSessions: sessions.filter((session) => session.status === 'completed').length,
    },
    batchAnalyticsById,
  };
}

export function AdminReports() {
  const { showToast } = useToast();
  const [reportName, setReportName] = useState('Cohort performance report');
  const [description, setDescription] = useState('');
  const [cohortScope, setCohortScope] = useState('all');
  const [selectedCohortId, setSelectedCohortId] = useState('');
  const [selectedSections, setSelectedSections] = useState(REPORT_SECTIONS.map((section) => section.id));
  const [report, setReport] = useState(null);
  const [isGenerating, setIsGenerating] = useState(false);

  const { data: cohortResponse, isLoading: cohortsLoading } = useQuery({
    queryKey: ['cohorts'],
    queryFn: async () => (await api.get('/cohorts?limit=100')).data,
  });
  const cohorts = cohortResponse?.items || [];

  const reportCohorts = useMemo(() => {
    if (cohortScope === 'one' && selectedCohortId) return cohorts.filter((cohort) => cohort.id === selectedCohortId);
    return cohorts;
  }, [cohorts, cohortScope, selectedCohortId]);

  const handleSectionChange = (sectionId) => {
    setSelectedSections((current) => current.includes(sectionId)
      ? current.filter((section) => section !== sectionId)
      : [...current, sectionId]);
  };

  const generateReport = async (event) => {
    event.preventDefault();
    if (!reportName.trim()) return showToast('Enter a report name.', 'error');
    if (selectedSections.length === 0) return showToast('Choose at least one report section.', 'error');
    if (cohortScope === 'one' && !selectedCohortId) return showToast('Choose a cohort for this report.', 'error');
    if (!reportCohorts.length) return showToast('There are no cohorts available to report on.', 'error');

    setIsGenerating(true);
    try {
      const includeAssignmentData = selectedSections.includes('overview') || selectedSections.includes('assignments');
      const includeLeadershipData = selectedSections.includes('overview') || selectedSections.includes('leadership') || selectedSections.includes('mentorshipSkills');
      const records = await Promise.all(reportCohorts.map(async (cohort) => {
        const coreResults = await Promise.allSettled([
          fetchAllPages(`/cohorts/${cohort.id}/mentors`),
          fetchAllPages(`/cohorts/${cohort.id}/trainees`),
          api.get(`/sessions/cohort/${cohort.id}/overview`),
        ]);
        const coreLabels = ['mentor list', 'trainee list', 'session and batch data'];
        const failedCoreIndex = coreResults.findIndex((result) => result.status === 'rejected');
        if (failedCoreIndex >= 0) {
          throw new Error(`Could not load ${coreLabels[failedCoreIndex]} for ${cohort.name}: ${reportRequestError(coreResults[failedCoreIndex].reason)}`);
        }
        const [mentorResult, traineeResult, groupsResponse] = coreResults.map((result) => result.value);
        const optionalRequests = await Promise.all([
          includeAssignmentData
            ? api.get(`/batch-assignments/admin/cohorts/${cohort.id}`).then((response) => ({ key: 'assignments', data: response.data || [] })).catch((error) => ({ key: 'assignments', data: [], error }))
            : Promise.resolve({ key: 'assignments', data: [] }),
          includeLeadershipData
            ? api.get(`/cohorts/${cohort.id}/leadership-evaluations`).then((response) => ({ key: 'leadership evaluations', data: response.data || [] })).catch((error) => ({ key: 'leadership evaluations', data: [], error }))
            : Promise.resolve({ key: 'leadership evaluations', data: [] }),
        ]);
        const warnings = optionalRequests.filter((result) => result.error).map((result) => `${result.key} for ${cohort.name}: ${reportRequestError(result.error)}`);
        const groups = groupsResponse.data || [];
        const cohortBatches = groups.flatMap((group) => group.batches || []);
        const analyticsEntries = await Promise.all(cohortBatches.map(async (batch) => {
          try {
            const response = await api.get(`/batches/${batch.id}/analytics`);
            return [batch.id, response.data];
          } catch {
            return [batch.id, null];
          }
        }));
        return {
          cohort,
          mentors: mentorResult.items,
          trainees: traineeResult.items,
          groups,
          assignments: optionalRequests.find((result) => result.key === 'assignments')?.data || [],
          leadershipEvaluations: optionalRequests.find((result) => result.key === 'leadership evaluations')?.data || [],
          warnings,
          batchAnalytics: Object.fromEntries(analyticsEntries),
        };
      }));

      const data = buildReportDataset(reportCohorts, records);
      setReport({
        name: reportName.trim(),
        description: description.trim(),
        generatedAt: new Date(),
        sections: [...selectedSections],
        data,
        warnings: [...new Set(records.flatMap((record) => record.warnings || []))],
      });
      showToast(records.some((record) => record.warnings?.length)
        ? 'Report generated with unavailable sections noted below.'
        : 'Report generated and ready to view.', records.some((record) => record.warnings?.length) ? 'error' : 'success');
    } catch (error) {
      showToast(`Could not generate report: ${reportRequestError(error)}`, 'error');
    } finally {
      setIsGenerating(false);
    }
  };

  const downloadReport = () => window.print();

  const sectionEnabled = (id) => report?.sections.includes(id);

  return (
    <main className="admin-reports-page max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-7">
      <div className="report-builder flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold text-slate-900">Reports</h1>
          <p className="text-slate-500 mt-1">Build a cohort report, choose what it contains, then preview or save it.</p>
        </div>
        {report && (
          <button type="button" onClick={downloadReport} className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-bold text-white hover:bg-emerald-700">
            <Printer className="w-4 h-4" /> Print / Save as PDF
          </button>
        )}
      </div>

      <Card className="report-builder">
        <CardBody className="p-5 sm:p-6">
          <form onSubmit={generateReport} className="space-y-6">
            <div className="grid md:grid-cols-2 gap-4">
              <label className="block">
                <span className="text-sm font-bold text-slate-700">Report name</span>
                <input value={reportName} onChange={(event) => setReportName(event.target.value)} maxLength={120} required className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100" placeholder="e.g. Q4 Mentorship Summary" />
              </label>
              <label className="block">
                <span className="text-sm font-bold text-slate-700">Description</span>
                <input value={description} onChange={(event) => setDescription(event.target.value)} maxLength={240} className="mt-1.5 w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm outline-none focus:border-emerald-500 focus:ring-2 focus:ring-emerald-100" placeholder="What is this report for? (optional)" />
              </label>
            </div>

            <div className="grid sm:grid-cols-2 gap-4">
              <label className="block">
                <span className="text-sm font-bold text-slate-700">Cohort scope</span>
                <select value={cohortScope} onChange={(event) => setCohortScope(event.target.value)} className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm">
                  <option value="all">All cohorts</option>
                  <option value="one">One cohort</option>
                </select>
              </label>
              {cohortScope === 'one' && (
                <label className="block">
                  <span className="text-sm font-bold text-slate-700">Select cohort</span>
                  <select value={selectedCohortId} onChange={(event) => setSelectedCohortId(event.target.value)} className="mt-1.5 w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm">
                    <option value="">Choose a cohort…</option>
                    {cohorts.map((cohort) => <option key={cohort.id} value={cohort.id}>{cohort.name}</option>)}
                  </select>
                </label>
              )}
            </div>

            <fieldset>
              <legend className="text-sm font-bold text-slate-700 mb-2">Choose report details</legend>
              <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
                {REPORT_SECTIONS.map((section) => (
                  <label key={section.id} className={`flex items-start gap-3 rounded-xl border p-3 cursor-pointer transition-colors ${selectedSections.includes(section.id) ? 'border-emerald-300 bg-emerald-50/60' : 'border-slate-200 hover:bg-slate-50'}`}>
                    <input type="checkbox" checked={selectedSections.includes(section.id)} onChange={() => handleSectionChange(section.id)} className="mt-0.5 accent-emerald-600" />
                    <span><span className="block text-sm font-semibold text-slate-800">{section.label}</span><span className="block text-xs text-slate-500 mt-0.5">{section.description}</span></span>
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-100 pt-4">
              <p className="text-xs text-slate-500">{cohortsLoading ? 'Loading cohorts…' : `${reportCohorts.length} cohort${reportCohorts.length === 1 ? '' : 's'} selected`}</p>
              <button type="submit" disabled={isGenerating || cohortsLoading} className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-bold text-white hover:bg-indigo-700 disabled:cursor-wait disabled:opacity-60">
                {isGenerating ? <LoaderCircle className="w-4 h-4 animate-spin" /> : report ? <RefreshCw className="w-4 h-4" /> : <FileText className="w-4 h-4" />}
                {isGenerating ? 'Generating…' : report ? 'Regenerate report' : 'Generate report'}
              </button>
            </div>
          </form>
        </CardBody>
      </Card>

      {report && (
        <article className="report-preview space-y-6 bg-white rounded-2xl border border-slate-200 shadow-sm p-5 sm:p-8">
          <header className="border-b border-slate-200 pb-5 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-700 mb-2"><BarChart3 className="w-4 h-4" /> Cohort Manager Report</div>
              <h2 className="text-2xl sm:text-3xl font-extrabold text-slate-900">{report.name}</h2>
              {report.description && <p className="mt-2 text-sm text-slate-600">{report.description}</p>}
            </div>
            <p className="text-xs text-slate-500 shrink-0">Generated {report.generatedAt.toLocaleString()}</p>
          </header>

          {report.warnings?.length > 0 && (
            <aside className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900" role="status">
              <h3 className="font-bold">Some report data could not be loaded</h3>
              <p className="mt-1 text-xs">The other report sections are ready. Deploy or restore the related backend endpoint, then regenerate to include this data.</p>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">{report.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
            </aside>
          )}

          {sectionEnabled('overview') && (
            <section className="space-y-4">
              <h3 className="text-lg font-bold text-slate-800">Program overview</h3>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                {[
                  ['Cohorts', report.data.totals.cohortCount],
                  ['Mentors', report.data.totals.mentorCount],
                  ['Trainees', report.data.totals.traineeCount],
                  ['Active trainees', report.data.totals.activeTrainees],
                  ['Dropped out', report.data.totals.droppedOutTrainees],
                  ['Assigned trainees', report.data.totals.assignedTrainees],
                  ['Training groups', report.data.totals.batchCount],
                  ['Sessions', report.data.totals.sessionCount],
                  ['Assignments', report.data.totals.assignmentCount],
                  ['Assignments graded', report.data.totals.assignmentGradeCount],
                  ['Average assignment score', `${number(report.data.totals.averageAssignmentScore, 1)} / 10`],
                  ['Leadership evaluations', report.data.totals.leadershipEvaluationCount],
                  ['Mentorship skills recognized', report.data.totals.mentorshipSkillsCount],
                  ['Average progress', `${number(report.data.totals.averageProgress, 1)}%`],
                  ['Attendance rate', `${number(report.data.totals.attendanceRate, 1)}%`],
                  ['Present', report.data.totals.presentCount],
                  ['Late', report.data.totals.lateCount],
                  ['Absent', report.data.totals.absentCount],
                  ['Excused', report.data.totals.excusedCount],
                  ['Completed sessions', report.data.totals.completedSessions],
                  ['Attendance marked', report.data.totals.attendanceCount],
                ].map(([label, value]) => (
                  <div key={label} className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
                    <p className="text-[11px] font-bold uppercase tracking-wide text-slate-500">{label}</p>
                    <p className="mt-1 text-2xl font-extrabold text-slate-900">{value}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {sectionEnabled('cohorts') && (
            <section className="space-y-4">
              <h3 className="text-lg font-bold text-slate-800">Cohort performance</h3>
              <div className="grid lg:grid-cols-2 gap-4">
                <HorizontalMetricChart title="Average trainee progress" rows={report.data.cohorts} valueKey="averageProgress" colorClass="bg-indigo-500" />
                <HorizontalMetricChart title="Session attendance rate" rows={report.data.cohorts} valueKey="attendanceRate" colorClass="bg-emerald-500" />
              </div>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-sm">
                  <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Cohort</th><th className="p-3">Status</th><th className="p-3">Dates</th><th className="p-3">Mentors</th><th className="p-3">Active trainees</th><th className="p-3">Dropped out</th><th className="p-3">Avg progress</th><th className="p-3">Attendance</th><th className="p-3">Assignments</th><th className="p-3">Evaluations</th><th className="p-3">Mentorship skills</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{report.data.cohorts.map((cohort) => <tr key={cohort.id}><td className="p-3 font-semibold text-slate-800">{cohort.name}</td><td className="p-3 capitalize">{cohort.status}</td><td className="p-3">{cohort.startDate || '—'} – {cohort.endDate || '—'}</td><td className="p-3">{cohort.mentors}</td><td className="p-3">{cohort.trainees}</td><td className="p-3 font-semibold text-rose-700">{cohort.droppedOutTrainees}</td><td className="p-3">{number(cohort.averageProgress, 1)}%</td><td className="p-3">{number(cohort.attendanceRate, 1)}%</td><td className="p-3">{cohort.assignments}</td><td className="p-3">{cohort.evaluations}</td><td className="p-3">{cohort.mentorshipSkills}</td></tr>)}</tbody>
                </table>
              </div>
            </section>
          )}

          {sectionEnabled('mentors') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Mentor details</h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-sm"><thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Mentor</th><th className="p-3">Employee ID</th><th className="p-3">Department</th><th className="p-3">Cohort</th><th className="p-3">Assigned trainees</th><th className="p-3">Login</th><th className="p-3">Global account</th><th className="p-3">Cohort access</th></tr></thead><tbody className="divide-y divide-slate-100">{report.data.mentors.map((mentor) => <tr key={`${mentor.cohortId}-${mentor.id}`}><td className="p-3"><span className="block font-semibold text-slate-800">{mentor.name}</span><span className="text-xs text-slate-500">{mentor.email}</span></td><td className="p-3">{mentor.employeeId || '—'}</td><td className="p-3">{mentor.department || '—'}</td><td className="p-3">{mentor.reportCohort.name}</td><td className="p-3">{mentor.assignedTraineesCount ?? mentor.assignedTrainees?.length ?? 0}</td><td className="p-3">{mentor.isLoginActive ? 'Activated' : 'Not activated'}</td><td className="p-3">{mentor.isAccountActive === false ? 'Inactive' : 'Active'}</td><td className="p-3">{mentor.isCohortAccessActive === false ? 'Inactive' : 'Active'}</td></tr>)}</tbody></table>
              </div>
            </section>
          )}

          {sectionEnabled('trainees') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Trainee details</h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-sm"><thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Trainee</th><th className="p-3">Employee ID</th><th className="p-3">Department</th><th className="p-3">Location</th><th className="p-3">Mentor</th><th className="p-3">Cohort</th><th className="p-3">Progress</th><th className="p-3">Status</th></tr></thead><tbody className="divide-y divide-slate-100">{report.data.trainees.map((trainee) => <tr key={`${trainee.cohortId}-${trainee.id}`}><td className="p-3"><span className="block font-semibold text-slate-800">{trainee.name}</span><span className="text-xs text-slate-500">{trainee.email}</span></td><td className="p-3">{trainee.employeeId || '—'}</td><td className="p-3">{trainee.department || '—'}</td><td className="p-3">{trainee.location || '—'}</td><td className="p-3">{trainee.mentorName || 'Unassigned'}</td><td className="p-3">{trainee.reportCohort.name}</td><td className="p-3">{number(trainee.percentComplete, 1)}%</td><td className={`p-3 font-semibold ${trainee.status === 'dropped_out' ? 'text-rose-700' : 'text-slate-600'}`}>{trainee.status === 'dropped_out' ? <><span className="block">Dropped Out</span><span className="block text-xs font-normal">{trainee.droppedOutAt ? new Date(trainee.droppedOutAt).toLocaleDateString() : ''}{trainee.dropoutReason ? ` · ${trainee.dropoutReason}` : ''}</span></> : 'Active'}</td></tr>)}</tbody></table>
              </div>
            </section>
          )}

          {sectionEnabled('batches') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Training groups and progress</h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-sm"><thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Group</th><th className="p-3">Cohort</th><th className="p-3">Mentor</th><th className="p-3">Active trainees</th><th className="p-3">Dropped out</th><th className="p-3">Avg progress</th><th className="p-3">Completed</th><th className="p-3">Status</th></tr></thead><tbody className="divide-y divide-slate-100">{report.data.batches.map((batch) => <tr key={batch.id}><td className="p-3 font-semibold text-slate-800">{batch.name}</td><td className="p-3">{batch.reportCohort.name}</td><td className="p-3">{batch.mentorName}</td><td className="p-3">{batch.analytics?.totalTrainees ?? batch.traineeCount}</td><td className="p-3 font-semibold text-rose-700">{batch.analytics?.droppedOutTrainees ?? batch.trainees.filter((trainee) => trainee.status === 'dropped_out').length}</td><td className="p-3">{number(batch.analytics?.averageProgress, 1)}%</td><td className="p-3">{batch.analytics?.completedTrainees ?? '—'}</td><td className="p-3 capitalize">{batch.status}</td></tr>)}</tbody></table>
              </div>
            </section>
          )}

          {sectionEnabled('assignments') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Batch assignments and scores</h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full min-w-[1250px] text-sm">
                  <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Assignment</th><th className="p-3">Instructions</th><th className="p-3">Cohort / batch</th><th className="p-3">Mentor</th><th className="p-3">Trainee</th><th className="p-3">Deadline</th><th className="p-3">Uploaded file</th><th className="p-3">Score</th><th className="p-3">Graded</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{report.data.assignments.map((assignment, index) => <tr key={`${assignment.assignmentId}-${assignment.traineeId || index}`}><td className="p-3 font-semibold text-slate-800">{assignment.title}<AssignmentFolderPreview id={assignment.assignmentId} /></td><td className="max-w-xs whitespace-pre-wrap p-3 text-xs text-slate-600">{assignment.instructions || '—'}</td><td className="p-3">{assignment.reportCohort?.name}<span className="block text-xs text-slate-500">{assignment.batchName}</span></td><td className="p-3">{assignment.mentorName || '—'}</td><td className="p-3">{assignment.traineeName || 'No trainee'}<span className="block text-xs text-slate-500">{assignment.traineeEmployeeId}</span></td><td className="p-3">{assignment.dueAt ? new Date(assignment.dueAt).toLocaleString() : '—'}</td><td className="p-3">{assignment.fileName || 'No file'}{assignment.fileName && <span className="block text-xs text-slate-500">{assignment.fileUploadedAt ? new Date(assignment.fileUploadedAt).toLocaleDateString() : ''} · {number(Number(assignment.fileSize || 0) / 1024, 1)} KB</span>}</td><td className="p-3 font-semibold">{assignment.score === null || assignment.score === undefined ? 'Not graded' : `${number(assignment.score, 1)} / ${number(assignment.maxScore || 10)}`}</td><td className="p-3">{assignment.gradedAt ? new Date(assignment.gradedAt).toLocaleDateString() : '—'}</td></tr>)}</tbody>
                </table>
                {!report.data.assignments.length && <p className="p-6 text-center text-sm text-slate-500">No batch assignments were found for the selected cohorts.</p>}
              </div>
            </section>
          )}

          {sectionEnabled('leadership') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Leadership evaluations</h3>
              <p className="text-xs text-slate-500">Competency points = ((competency average − 1) ÷ 4) × 60; behavior points = ((behavior average − 1) ÷ 4) × 30; attendance points = ((present + late) ÷ marked sessions) × 10. Final score = the three point values added together, out of 100.</p>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full min-w-[1500px] text-sm">
                  <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Trainee</th><th className="p-3">Mentor</th><th className="p-3">Attendance</th><th className="p-3">Competencies</th><th className="p-3">Behavior</th><th className="p-3">Total score</th><th className="p-3">Recommendation</th><th className="p-3">Mentorship skill</th><th className="p-3">Strengths</th><th className="p-3">Growth areas</th><th className="p-3">Submitted</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{report.data.leadershipEvaluations.map((evaluation) => <tr key={evaluation.id}><td className="p-3 font-semibold">{evaluation.traineeName}<span className="block text-xs font-normal text-slate-500">{evaluation.traineeEmployeeId}</span></td><td className="p-3">{evaluation.mentorName}<span className="block text-xs text-slate-500">{evaluation.mentorEmail}</span></td><td className="p-3">{number(evaluation.attendance?.attendanceRate, 1)}%<span className="block text-xs text-slate-500">{evaluation.attendance?.sessionsAttended ?? 0}/{evaluation.attendance?.sessionsMarked ?? 0} sessions</span></td><td className="p-3">{number(evaluation.competencyAverage, 2)} / 5<span className="block text-xs text-slate-500">{number(evaluation.scoreSummary?.competencyPoints, 1)} / 60</span></td><td className="p-3">{number(evaluation.behaviorAverage, 2)} / 5<span className="block text-xs text-slate-500">{number(evaluation.scoreSummary?.behaviorPoints, 1)} / 30</span></td><td className="p-3 font-bold text-emerald-800">{number(evaluation.scoreSummary?.totalScore, 2)} / 100</td><td className="p-3">{{ ready_now: 'Ready now', ready_with_coaching: 'Ready with coaching', not_yet_ready: 'Not yet ready' }[evaluation.recommendation] || evaluation.recommendation || '—'}</td><td className="p-3">{evaluation.mentorshipSkill ? 'Yes' : 'No'}</td><td className="max-w-xs whitespace-pre-wrap p-3">{evaluation.strengths || '—'}</td><td className="max-w-xs whitespace-pre-wrap p-3">{evaluation.growthAreas || '—'}</td><td className="p-3">{evaluation.submittedAt ? new Date(evaluation.submittedAt).toLocaleDateString() : '—'}</td></tr>)}</tbody>
                </table>
                {!report.data.leadershipEvaluations.length && <p className="p-6 text-center text-sm text-slate-500">No leadership evaluations were found for the selected cohorts.</p>}
              </div>
            </section>
          )}

          {sectionEnabled('mentorshipSkills') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Mentorship skills</h3>
              <p className="text-xs text-slate-500">Trainees marked ready now and recognized by their mentor for mentorship skills.</p>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full min-w-[900px] text-sm">
                  <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Trainee</th><th className="p-3">Employee ID</th><th className="p-3">Mentor</th><th className="p-3">Cohort</th><th className="p-3">Score</th><th className="p-3">Attendance</th><th className="p-3">Recognized</th></tr></thead>
                  <tbody className="divide-y divide-slate-100">{report.data.mentorshipSkills.map((evaluation) => <tr key={evaluation.id}><td className="p-3 font-semibold">{evaluation.traineeName}</td><td className="p-3">{evaluation.traineeEmployeeId || '—'}</td><td className="p-3">{evaluation.mentorName}<span className="block text-xs text-slate-500">{evaluation.mentorEmail}</span></td><td className="p-3">{evaluation.reportCohort?.name || '—'}</td><td className="p-3 font-bold text-emerald-800">{number(evaluation.scoreSummary?.totalScore, 2)} / 100</td><td className="p-3">{number(evaluation.attendance?.attendanceRate, 1)}%</td><td className="p-3">{evaluation.submittedAt ? new Date(evaluation.submittedAt).toLocaleDateString() : '—'}</td></tr>)}</tbody>
                </table>
                {!report.data.mentorshipSkills.length && <p className="p-6 text-center text-sm text-slate-500">No trainees have been recognized with mentorship skills in the selected cohorts.</p>}
              </div>
            </section>
          )}

          {sectionEnabled('sessions') && (
            <section className="space-y-3">
              <h3 className="text-lg font-bold text-slate-800">Sessions and attendance</h3>
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-sm"><thead className="bg-slate-50 text-left text-xs uppercase text-slate-500"><tr><th className="p-3">Session</th><th className="p-3">Date / Time</th><th className="p-3">Group</th><th className="p-3">Mentor</th><th className="p-3">Status</th><th className="p-3">Present</th><th className="p-3">Late</th><th className="p-3">Absent</th><th className="p-3">Excused</th><th className="p-3">Roster</th></tr></thead><tbody className="divide-y divide-slate-100">{report.data.sessions.map((session) => <tr key={session.id}><td className="p-3 font-semibold text-slate-800">{session.title}</td><td className="p-3">{session.sessionDate ? new Date(session.sessionDate).toLocaleDateString() : '—'}<span className="block text-xs text-slate-500">{session.startTime}–{session.endTime}</span></td><td className="p-3">{session.batchName}</td><td className="p-3">{session.mentorName}</td><td className="p-3 capitalize">{session.status?.replace('_', ' ')}</td><td className="p-3 text-emerald-700 font-semibold">{session.attendance.filter((entry) => entry.status === 'present').length}</td><td className="p-3">{session.attendance.filter((entry) => entry.status === 'late').length}</td><td className="p-3 text-rose-700 font-semibold">{session.attendance.filter((entry) => entry.status === 'absent').length}</td><td className="p-3">{session.attendance.filter((entry) => entry.status === 'excused').length}</td><td className="p-3">{session.attendance.length}</td></tr>)}</tbody></table>
              </div>
              {report.data.sessions.length > 0 && (
                <div className="space-y-2 pt-2">
                  {report.data.sessions.map((session) => (
                    <details key={`${session.id}-attendance`} className="rounded-xl border border-slate-200 px-4 py-3">
                      <summary className="cursor-pointer text-sm font-semibold text-slate-700">{session.title} · {session.batchName} — view trainee attendance</summary>
                      <div className="mt-3 grid sm:grid-cols-2 lg:grid-cols-3 gap-2">
                        {session.attendance.map((record) => <div key={record.traineeId} className="flex justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2 text-xs"><span className="text-slate-700">{record.name}{record.location ? ` · ${record.location}` : ''}{record.traineeStatus === 'dropped_out' ? ' · Dropped out' : ''}</span><span className={`font-bold capitalize ${record.status === 'present' ? 'text-emerald-700' : record.status === 'absent' ? 'text-rose-700' : 'text-slate-400'}`}>{record.status.replace('_', ' ')}</span></div>)}
                      </div>
                    </details>
                  ))}
                </div>
              )}
            </section>
          )}

          <footer className="border-t border-slate-200 pt-4 text-xs text-slate-400">Cohort Manager · Report generated {report.generatedAt.toLocaleString()}</footer>
        </article>
      )}
    </main>
  );
}
