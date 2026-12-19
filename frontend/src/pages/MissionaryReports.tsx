import { useCallback, useEffect, useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import {
  ALL_MANDATORY_KEYS,
  ALL_NARRATIVE_KEYS,
  ALL_OPTIONAL_KEYS,
  MANDATORY_GROUPS,
  NARRATIVE_INDICATORS,
  OPTIONAL_GROUPS,
  formatReportingPeriod,
  getCurrentYearMonth,
  getReviewPeriodPresets,
} from '../discipleshipIndicators';
import type { ReviewPeriodPreset } from '../discipleshipIndicators';
import {
  acknowledgeReviewReport,
  createMyReport,
  downloadReviewReportsCsv,
  extractApiError,
  fetchAuthSession,
  getMyReport,
  getReviewCompliance,
  getReviewReport,
  listMyReports,
  listReviewReports,
  signIn,
  signOut,
  updateMyReport,
} from '../reportingApi';
import type {
  AuthUser,
  DiscipleshipReportDetail,
  DiscipleshipReportSummary,
  DiscipleshipReviewCompliance,
  DiscipleshipReviewSummary,
  ReportWritePayload,
} from '../reportingApi';
import './MissionaryReports.css';

type PortalTab = 'form' | 'my-reports' | 'review';

interface FormState {
  id: number | null;
  status: 'draft' | 'submitted' | 'reviewed';
  reportingPeriod: string;
  missionaryName: string;
  churchContext: string;
  mandatory: Record<string, string>;
  optional: Record<string, string>;
  narrative: Record<string, string>;
  submittedAt: string | null;
  reviewedAt: string | null;
  reviewedByName: string | null;
  reviewerNotes: string;
}

const buildBlankForm = (user: AuthUser): FormState => {
  const mandatory: Record<string, string> = {};
  const optional: Record<string, string> = {};
  const narrative: Record<string, string> = {};
  for (const key of ALL_MANDATORY_KEYS) mandatory[key] = '';
  for (const key of ALL_OPTIONAL_KEYS) optional[key] = '';
  for (const key of ALL_NARRATIVE_KEYS) narrative[key] = '';

  return {
    id: null,
    status: 'draft',
    reportingPeriod: getCurrentYearMonth(),
    missionaryName: user.full_name,
    churchContext: user.default_ministry_context || '',
    mandatory,
    optional,
    narrative,
    submittedAt: null,
    reviewedAt: null,
    reviewedByName: null,
    reviewerNotes: '',
  };
};

const detailToFormState = (report: DiscipleshipReportDetail): FormState => {
  const mandatory: Record<string, string> = {};
  const optional: Record<string, string> = {};
  const narrative: Record<string, string> = {};

  for (const key of ALL_MANDATORY_KEYS) {
    const val = report.mandatory[key];
    mandatory[key] = val === null || val === undefined ? '' : String(val);
  }
  for (const key of ALL_OPTIONAL_KEYS) {
    const val = report.optional[key];
    optional[key] = val === null || val === undefined ? '' : String(val);
  }
  for (const key of ALL_NARRATIVE_KEYS) {
    narrative[key] = report.narrative[key] ?? '';
  }

  return {
    id: report.id,
    status: report.status,
    reportingPeriod: report.reporting_period,
    missionaryName: report.missionary_name,
    churchContext: report.church_context,
    mandatory,
    optional,
    narrative,
    submittedAt: report.submitted_at,
    reviewedAt: report.reviewed_at,
    reviewedByName: report.reviewed_by_name,
    reviewerNotes: report.reviewer_notes,
  };
};

const parseInputCount = (raw: string): number | null => {
  const trimmed = raw.trim();
  if (trimmed === '') return null;
  if (!/^\d+$/.test(trimmed)) return Number.NaN;
  return Number.parseInt(trimmed, 10);
};

const formatDateTime = (iso: string | null): string => {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-US', {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
};

const MissionaryReports = () => {
  const [authLoading, setAuthLoading] = useState(true);
  const [user, setUser] = useState<AuthUser | null>(null);

  // Sign-in form state
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loginSubmitting, setLoginSubmitting] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);

  // Navigation tab
  const [activeTab, setActiveTab] = useState<PortalTab>('form');
  const [activeSection, setActiveSection] = useState('period');

  // Missionary reports state
  const [myReports, setMyReports] = useState<DiscipleshipReportSummary[]>([]);
  const [myReportsLoading, setMyReportsLoading] = useState(false);
  const [formState, setFormState] = useState<FormState | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [formMessage, setFormMessage] = useState<{
    type: 'success' | 'error' | 'warning';
    text: string;
    existingReportId?: number;
  } | null>(null);
  const [savingAction, setSavingAction] = useState<'draft' | 'submit' | null>(null);

  // Reviewer state
  const [reviewReports, setReviewReports] = useState<DiscipleshipReportSummary[]>([]);
  const [reviewSummary, setReviewSummary] = useState<DiscipleshipReviewSummary | null>(null);
  const [reviewCompliance, setReviewCompliance] = useState<DiscipleshipReviewCompliance | null>(null);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [reviewExporting, setReviewExporting] = useState<'reports' | 'summary' | null>(null);
  const [showSummaryDetails, setShowSummaryDetails] = useState(true);
  const [showMissingMissionaries, setShowMissingMissionaries] = useState(true);
  const [reviewFilterFromPeriod, setReviewFilterFromPeriod] = useState('');
  const [reviewFilterToPeriod, setReviewFilterToPeriod] = useState('');
  const [reviewFilterStatus, setReviewFilterStatus] = useState('');
  const [reviewFilterQuery, setReviewFilterQuery] = useState('');
  const [selectedReviewReport, setSelectedReviewReport] = useState<DiscipleshipReportDetail | null>(null);
  const [reviewerNotesInput, setReviewerNotesInput] = useState('');
  const [reviewSaving, setReviewSaving] = useState(false);
  const [reviewBanner, setReviewBanner] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  const currentYearMonth = useMemo(() => getCurrentYearMonth(), []);
  const reviewPeriodPresets = useMemo(() => getReviewPeriodPresets(), []);

  const loadMyReports = useCallback(async () => {
    setMyReportsLoading(true);
    try {
      const list = await listMyReports();
      setMyReports(list);
    } catch {
      // Errors handled via session state
    } finally {
      setMyReportsLoading(false);
    }
  }, []);

  const loadReviewQueue = useCallback(
    async (
      filters?: {
        from_period?: string;
        to_period?: string;
        status?: string;
        q?: string;
      },
      options?: { clearBanner?: boolean },
    ) => {
      if (filters?.from_period && filters?.to_period && filters.from_period > filters.to_period) {
        setReviewBanner({
          type: 'error',
          text: 'Start month (From) cannot be later than end month (To).',
        });
        return;
      }
      setReviewLoading(true);
      if (options?.clearBanner !== false) {
        setReviewBanner(null);
      }
      const singlePeriod =
        filters?.from_period && filters?.to_period && filters.from_period === filters.to_period
          ? filters.from_period
          : null;
      try {
        if (singlePeriod) {
          const [result, compliance] = await Promise.all([
            listReviewReports(filters ?? {}),
            getReviewCompliance(singlePeriod),
          ]);
          setReviewReports(result.reports);
          setReviewSummary(result.summary);
          setReviewCompliance(compliance);
        } else {
          const result = await listReviewReports(filters ?? {});
          setReviewReports(result.reports);
          setReviewSummary(result.summary);
          setReviewCompliance(null);
        }
      } catch (err) {
        setReviewCompliance(null);
        const { data } = extractApiError(err);
        setReviewBanner({
          type: 'error',
          text: data.error || 'Could not load submitted reports for review.',
        });
      } finally {
        setReviewLoading(false);
      }
    },
    [],
  );

  const handleApplyReviewPreset = (preset: ReviewPeriodPreset) => {
    setReviewFilterFromPeriod(preset.fromPeriod);
    setReviewFilterToPeriod(preset.toPeriod);
    void loadReviewQueue({
      from_period: preset.fromPeriod,
      to_period: preset.toPeriod,
      status: reviewFilterStatus,
      q: reviewFilterQuery,
    });
  };

  const handleExportCsv = async (mode: 'reports' | 'summary') => {
    if (
      reviewFilterFromPeriod &&
      reviewFilterToPeriod &&
      reviewFilterFromPeriod > reviewFilterToPeriod
    ) {
      setReviewBanner({
        type: 'error',
        text: 'Start month (From) cannot be later than end month (To).',
      });
      return;
    }
    setReviewExporting(mode);
    setReviewBanner(null);
    try {
      const filename = await downloadReviewReportsCsv(
        {
          from_period: reviewFilterFromPeriod,
          to_period: reviewFilterToPeriod,
          status: reviewFilterStatus,
          q: reviewFilterQuery,
        },
        mode,
      );
      setReviewBanner({
        type: 'success',
        text: `Downloaded ${filename}. Blank optional indicators are kept empty (not coerced to 0).`,
      });
    } catch (err) {
      const { status, data } = extractApiError(err);
      if (status === 401) {
        setUser(null);
        setLoginError('Your session expired. Please sign in again.');
        return;
      }
      setReviewBanner({
        type: 'error',
        text: data.error || 'Could not export CSV for the selected filters.',
      });
    } finally {
      setReviewExporting(null);
    }
  };

  const bootstrapForUser = useCallback(
    async (signedInUser: AuthUser | null) => {
      setUser(signedInUser);
      if (!signedInUser || signedInUser.must_change_password) {
        setFormState(null);
        setMyReports([]);
        setReviewReports([]);
        setReviewSummary(null);
        setReviewCompliance(null);
        setSelectedReviewReport(null);
        return;
      }

      if (signedInUser.can_submit_reports) {
        setFormState(buildBlankForm(signedInUser));
        setActiveTab('form');
        await loadMyReports();
      } else if (signedInUser.can_review_reports) {
        setActiveTab('review');
      }

      if (signedInUser.can_review_reports) {
        await loadReviewQueue();
      }
    },
    [loadMyReports, loadReviewQueue],
  );

  useEffect(() => {
    let mounted = true;
    fetchAuthSession()
      .then(async session => {
        if (!mounted) return;
        await bootstrapForUser(session.authenticated ? session.user : null);
      })
      .catch(() => {
        if (mounted) setUser(null);
      })
      .finally(() => {
        if (mounted) setAuthLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [bootstrapForUser]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setLoginError(null);
    setLoginSubmitting(true);
    try {
      const session = await signIn(username.trim(), password);
      setPassword('');
      await bootstrapForUser(session.authenticated ? session.user : null);
    } catch (err) {
      const { data } = extractApiError(err);
      setLoginError(data.error || 'Sign-in failed. Please check your credentials.');
    } finally {
      setLoginSubmitting(false);
    }
  };

  const handleLogout = async () => {
    try {
      await signOut();
    } finally {
      setUser(null);
      setFormState(null);
      setMyReports([]);
      setReviewReports([]);
      setReviewSummary(null);
      setReviewCompliance(null);
      setSelectedReviewReport(null);
      setFieldErrors({});
      setFormMessage(null);
    }
  };

  const openExistingReport = async (reportId: number) => {
    setFormMessage(null);
    setFieldErrors({});
    try {
      const detail = await getMyReport(reportId);
      setFormState(detailToFormState(detail));
      setActiveTab('form');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      const { data } = extractApiError(err);
      setFormMessage({
        type: 'error',
        text: data.error || 'Could not open the selected report.',
      });
    }
  };

  const startNewReport = () => {
    if (!user) return;
    setFormState(buildBlankForm(user));
    setFieldErrors({});
    setFormMessage(null);
    setActiveTab('form');
  };

  const handleSaveOrSubmit = async (action: 'draft' | 'submit') => {
    if (!formState || !user) return;
    setFormMessage(null);

    const nextErrors: Record<string, string> = {};
    if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(formState.reportingPeriod)) {
      nextErrors.reporting_period = 'Select a valid reporting month (YYYY-MM).';
    } else if (formState.reportingPeriod > currentYearMonth) {
      nextErrors.reporting_period = 'Reporting period cannot be in the future.';
    }

    if (action === 'submit' && !formState.churchContext.trim()) {
      nextErrors.church_context = 'Church / ministry context is required before submission.';
    }

    const mandatoryPayload: Record<string, number | null> = {};
    for (const key of ALL_MANDATORY_KEYS) {
      const parsed = parseInputCount(formState.mandatory[key] ?? '');
      if (Number.isNaN(parsed)) {
        nextErrors[key] = 'Enter a whole number (0 or greater).';
      } else if (action === 'submit' && parsed === null) {
        nextErrors[key] = 'Required before submission. Enter 0 if none occurred; blank is not treated as zero.';
      } else {
        mandatoryPayload[key] = parsed;
      }
    }

    const optionalPayload: Record<string, number | null> = {};
    for (const key of ALL_OPTIONAL_KEYS) {
      const parsed = parseInputCount(formState.optional[key] ?? '');
      if (Number.isNaN(parsed)) {
        nextErrors[key] = 'Enter a whole number (0 or greater), or leave blank when not applicable.';
      } else {
        optionalPayload[key] = parsed;
      }
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      setFormMessage({
        type: 'error',
        text:
          action === 'submit'
            ? 'Please complete all 14 mandatory indicators and fix the highlighted fields. Enter 0 where none occurred — blank fields are not treated as zero.'
            : 'Please fix the highlighted fields before saving your draft.',
      });
      return;
    }

    setFieldErrors({});
    setSavingAction(action);

    const payload: ReportWritePayload = {
      action,
      reporting_period: formState.reportingPeriod,
      missionary_name: formState.missionaryName.trim() || user.full_name,
      church_context: formState.churchContext.trim(),
      mandatory: mandatoryPayload,
      optional: optionalPayload,
      narrative: { ...formState.narrative },
    };

    try {
      const saved =
        formState.id === null
          ? await createMyReport(payload)
          : await updateMyReport(formState.id, payload);
      setFormState(detailToFormState(saved));
      await loadMyReports();
      if (user.can_review_reports) {
        await loadReviewQueue({
          from_period: reviewFilterFromPeriod,
          to_period: reviewFilterToPeriod,
          status: reviewFilterStatus,
          q: reviewFilterQuery,
        });
      }
      setFormMessage({
        type: 'success',
        text:
          action === 'submit'
            ? `Report for ${formatReportingPeriod(saved.reporting_period)} submitted securely. It is now locked for mission leadership review.`
            : `Draft for ${formatReportingPeriod(saved.reporting_period)} saved securely.`,
      });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      const { status, data } = extractApiError(err);
      if (status === 401) {
        setUser(null);
        setLoginError('Your session expired. Please sign in again.');
        return;
      }
      if (data.field_errors) {
        setFieldErrors(data.field_errors);
      }
      setFormMessage({
        type: data.code === 'duplicate_period' ? 'warning' : 'error',
        text: data.error || 'Could not save report. Please try again.',
        existingReportId: data.existing_report_id,
      });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } finally {
      setSavingAction(null);
    }
  };

  const openReviewDetail = async (reportId: number) => {
    setReviewBanner(null);
    try {
      const detail = await getReviewReport(reportId);
      setSelectedReviewReport(detail);
      setReviewerNotesInput(detail.reviewer_notes || '');
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      const { data } = extractApiError(err);
      setReviewBanner({
        type: 'error',
        text: data.error || 'Could not open this submitted report.',
      });
    }
  };

  const handleAcknowledgeReview = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedReviewReport) return;
    setReviewSaving(true);
    setReviewBanner(null);
    try {
      const updated = await acknowledgeReviewReport(selectedReviewReport.id, reviewerNotesInput);
      setSelectedReviewReport(updated);
      setReviewBanner({
        type: 'success',
        text: 'Report marked as reviewed and review notes saved.',
      });
      await loadReviewQueue(
        {
          from_period: reviewFilterFromPeriod,
          to_period: reviewFilterToPeriod,
          status: reviewFilterStatus,
          q: reviewFilterQuery,
        },
        { clearBanner: false },
      );
    } catch (err) {
      const { data } = extractApiError(err);
      setReviewBanner({
        type: 'error',
        text: data.error || 'Could not save review status.',
      });
    } finally {
      setReviewSaving(false);
    }
  };

  const existingReportForSelectedPeriod = useMemo(() => {
    if (!formState || formState.id !== null) return null;
    return myReports.find(r => r.reporting_period === formState.reportingPeriod) ?? null;
  }, [formState, myReports]);

  const mandatoryFilledCount = useMemo(() => {
    if (!formState) return 0;
    return ALL_MANDATORY_KEYS.filter(key => {
      const val = (formState.mandatory[key] ?? '').trim();
      return val !== '' && /^\d+$/.test(val);
    }).length;
  }, [formState]);

  const isLocked = formState ? formState.status !== 'draft' : false;

  if (authLoading) {
    return (
      <div className="dr-root">
        <div className="dr-topline" />
        <div className="dr-gate-wrap">
          <div className="dr-gate-card" role="status">
            Checking missionary session…
          </div>
        </div>
      </div>
    );
  }

  // 1. Unauthenticated Sign-In Gate
  if (!user) {
    return (
      <div className="dr-root">
        <div className="dr-topline" />
        <div className="dr-gate-wrap">
          <div className="dr-gate-card">
            <div className="dr-eyebrow">Private ministry reporting</div>
            <h1>Missionary sign-in</h1>
            <p>
              Sign in with your Torchbearers Mission account to open the monthly discipleship
              reporting form or review submitted reports.
            </p>
            {loginError && (
              <div className="dr-banner error" role="alert">
                {loginError}
              </div>
            )}
            <form onSubmit={handleLogin}>
              <div className="dr-field" style={{ marginBottom: 14 }}>
                <label htmlFor="dr-username">Username</label>
                <input
                  id="dr-username"
                  type="text"
                  autoComplete="username"
                  value={username}
                  onChange={e => setUsername(e.target.value)}
                  required
                />
              </div>
              <div className="dr-field" style={{ marginBottom: 20 }}>
                <label htmlFor="dr-password">Password</label>
                <input
                  id="dr-password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  required
                />
              </div>
              <button
                type="submit"
                className="dr-btn primary"
                disabled={loginSubmitting}
                style={{ width: '100%' }}
              >
                {loginSubmitting ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
          </div>
        </div>
      </div>
    );
  }

  // 2. Forced Password Change Gate
  if (user.must_change_password) {
    return (
      <div className="dr-root">
        <div className="dr-topline" />
        <div className="dr-gate-wrap">
          <div className="dr-gate-card">
            <div className="dr-eyebrow">Account security</div>
            <h1>Password update required</h1>
            <p>
              Before accessing private missionary reports, you must update your temporary password.
            </p>
            <div className="dr-actions">
              <a
                href={user.password_change_url || '/accounts/password_change/'}
                className="dr-btn primary"
              >
                Change password
              </a>
              <button type="button" className="dr-btn" onClick={handleLogout}>
                Sign out
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  // 3. No Missionary / Reviewer Permission Gate
  if (!user.can_submit_reports && !user.can_review_reports) {
    return (
      <div className="dr-root">
        <div className="dr-topline" />
        <div className="dr-gate-wrap">
          <div className="dr-gate-card">
            <div className="dr-eyebrow">Access restricted</div>
            <h1>Missionary permission required</h1>
            <p>
              You are signed in as <strong>{user.full_name}</strong> ({user.username}), but your
              account does not currently have permission to submit or review private discipleship
              reports. Please contact a Torchbearers administrator to enable reporting access.
            </p>
            <button type="button" className="dr-btn" onClick={handleLogout}>
              Sign out
            </button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="dr-root">
      <div className="dr-topline" />
      <div className="dr-bar">
        <div className="dr-bar-inner">
          <div className="dr-portal-title">
            <div className="dr-badge-icon" aria-hidden="true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2">
                <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
                <path d="M7 11V7a5 5 0 0 1 10 0v4" />
              </svg>
            </div>
            <div>
              <div className="dr-portal-name">Discipleship Reporting Portal</div>
              <div className="dr-portal-sub">
                Private missionary submissions &amp; authorized mission review
              </div>
            </div>
          </div>
          <div className="dr-user-controls">
            <span className="dr-user-pill">
              {user.full_name}
              {user.can_review_reports && !user.can_submit_reports
                ? ' · Reviewer'
                : user.can_review_reports && user.can_submit_reports
                  ? ' · Missionary & Reviewer'
                  : ' · Missionary'}
            </span>
            <button type="button" className="dr-btn" onClick={handleLogout}>
              Sign out
            </button>
          </div>
        </div>

        <div className="dr-tabs" role="tablist">
          {user.can_submit_reports && (
            <>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'form'}
                className={`dr-tab ${activeTab === 'form' ? 'active' : ''}`}
                onClick={() => setActiveTab('form')}
              >
                {formState?.id ? `Report (${formState.reportingPeriod})` : 'New Report'}
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === 'my-reports'}
                className={`dr-tab ${activeTab === 'my-reports' ? 'active' : ''}`}
                onClick={() => {
                  setActiveTab('my-reports');
                  void loadMyReports();
                }}
              >
                My Reports ({myReports.length})
              </button>
            </>
          )}
          {user.can_review_reports && (
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'review'}
              className={`dr-tab ${activeTab === 'review' ? 'active' : ''}`}
              onClick={() => {
                setActiveTab('review');
                setSelectedReviewReport(null);
                void loadReviewQueue({
                  from_period: reviewFilterFromPeriod,
                  to_period: reviewFilterToPeriod,
                  status: reviewFilterStatus,
                  q: reviewFilterQuery,
                });
              }}
            >
              Mission Review ({reviewReports.length})
            </button>
          )}
        </div>
      </div>

      {/* TAB 1: MISSIONARY REPORTING FORM */}
      {activeTab === 'form' && user.can_submit_reports && formState && (
        <div className="dr-shell">
          <aside className="dr-rail">
            <div className={`dr-status-box ${isLocked ? 'submitted' : ''}`}>
              <strong>
                {formState.status === 'reviewed'
                  ? 'Reviewed report (read-only)'
                  : formState.status === 'submitted'
                    ? 'Submitted report (read-only)'
                    : formState.id
                      ? 'Saved draft'
                      : 'New monthly report'}
              </strong>
              {isLocked ? (
                <>Submitted {formatDateTime(formState.submittedAt)}.</>
              ) : (
                <>
                  {mandatoryFilledCount} of {ALL_MANDATORY_KEYS.length} mandatory indicators entered.
                </>
              )}
            </div>

            <nav className="dr-nav" aria-label="Form sections">
              <div className="dr-nav-label">This report</div>
              {[
                ['period', 'Reporting context', ''],
                ['mandatory', 'Mandatory indicators', `${mandatoryFilledCount}/14`],
                ['optional', 'Optional indicators', '14'],
                ['narrative', 'Narrative indicators', '4'],
              ].map(([id, label, count]) => (
                <a
                  key={id}
                  href={`#${id}`}
                  className={`dr-nav-item ${activeSection === id ? 'active' : ''}`}
                  onClick={() => setActiveSection(id)}
                >
                  <span className="dr-dot" />
                  {label}
                  {count && <span className="dr-nav-count">{count}</span>}
                </a>
              ))}
            </nav>

            {formState.id !== null && (
              <button
                type="button"
                className="dr-btn"
                onClick={startNewReport}
                style={{ width: '100%', marginTop: 14 }}
              >
                + Start another period
              </button>
            )}
          </aside>

          <div className="dr-content">
            <div className="dr-heading">
              <div className="dr-eyebrow">Private ministry reporting</div>
              <h1>Monthly discipleship report</h1>
              <p>
                A clear record of the people, ministry activities, and spiritual growth entrusted
                to your care. Complete one report for each reporting period.
              </p>
            </div>

            {formMessage && (
              <div className={`dr-banner ${formMessage.type}`} role="alert">
                <span>{formMessage.text}</span>
                {formMessage.existingReportId && (
                  <button
                    type="button"
                    className="dr-btn"
                    onClick={() => void openExistingReport(formMessage.existingReportId!)}
                  >
                    Open existing report
                  </button>
                )}
              </div>
            )}

            {existingReportForSelectedPeriod && (
              <div className="dr-banner warning" role="status">
                <span>
                  You already have a <strong>{existingReportForSelectedPeriod.status}</strong>{' '}
                  report for{' '}
                  <strong>{formatReportingPeriod(existingReportForSelectedPeriod.reporting_period)}</strong>.
                  Open that report instead of creating a duplicate.
                </span>
                <button
                  type="button"
                  className="dr-btn"
                  onClick={() => void openExistingReport(existingReportForSelectedPeriod.id)}
                >
                  Open existing report
                </button>
              </div>
            )}

            {formState.status === 'reviewed' && (
              <div className="dr-banner success">
                <div>
                  <strong>Reviewed by {formState.reviewedByName || 'Mission Leadership'}</strong> on{' '}
                  {formatDateTime(formState.reviewedAt)}.
                  {formState.reviewerNotes && (
                    <div style={{ marginTop: 6 }}>Notes: {formState.reviewerNotes}</div>
                  )}
                </div>
              </div>
            )}

            {/* Section 01: Reporting Context */}
            <section className="dr-card" id="period">
              <div className="dr-card-head">
                <div className="dr-card-title">
                  <span className="dr-step">01</span>
                  <div>
                    <h2>Reporting context</h2>
                    <div className="dr-card-desc">
                      Identify the reporting month and ministry context for this report.
                    </div>
                  </div>
                </div>
                <span className={`dr-pill ${formState.status}`}>{formState.status}</span>
              </div>
              <div className="dr-fields">
                <div className="dr-grid" style={{ paddingTop: 16 }}>
                  <div className={`dr-field ${fieldErrors.reporting_period ? 'has-error' : ''}`}>
                    <label htmlFor="reporting-period">Reporting period</label>
                    <input
                      id="reporting-period"
                      type="month"
                      min="2020-01"
                      max={currentYearMonth}
                      value={formState.reportingPeriod}
                      disabled={isLocked}
                      onChange={e =>
                        setFormState(prev =>
                          prev ? { ...prev, reportingPeriod: e.target.value } : prev,
                        )
                      }
                    />
                    {fieldErrors.reporting_period ? (
                      <p className="dr-field-error">{fieldErrors.reporting_period}</p>
                    ) : (
                      <p className="dr-field-note">
                        One report per missionary per month. Future months cannot be submitted.
                      </p>
                    )}
                  </div>

                  <div className={`dr-field ${fieldErrors.missionary_name ? 'has-error' : ''}`}>
                    <label htmlFor="missionary-name">Missionary / designated leader</label>
                    <input
                      id="missionary-name"
                      type="text"
                      value={formState.missionaryName}
                      disabled={isLocked}
                      onChange={e =>
                        setFormState(prev =>
                          prev ? { ...prev, missionaryName: e.target.value } : prev,
                        )
                      }
                    />
                    {fieldErrors.missionary_name && (
                      <p className="dr-field-error">{fieldErrors.missionary_name}</p>
                    )}
                  </div>

                  <div
                    className={`dr-field ${fieldErrors.church_context ? 'has-error' : ''}`}
                    style={{ gridColumn: '1 / -1' }}
                  >
                    <label htmlFor="church-context">Church / ministry context</label>
                    <input
                      id="church-context"
                      type="text"
                      placeholder="e.g. Accra Central Fellowship, Northern Region Outreach"
                      value={formState.churchContext}
                      disabled={isLocked}
                      onChange={e =>
                        setFormState(prev =>
                          prev ? { ...prev, churchContext: e.target.value } : prev,
                        )
                      }
                    />
                    {fieldErrors.church_context && (
                      <p className="dr-field-error">{fieldErrors.church_context}</p>
                    )}
                  </div>
                </div>
              </div>
            </section>

            {/* Section 02: Mandatory Indicators */}
            <section className="dr-card" id="mandatory">
              <div className="dr-card-head">
                <div className="dr-card-title">
                  <span className="dr-step">02</span>
                  <div>
                    <h2>Mandatory indicators</h2>
                    <div className="dr-card-desc">
                      Complete all 14 numerical indicators. Enter 0 where none occurred — a blank
                      field is not treated as zero.
                    </div>
                  </div>
                </div>
                <span className="dr-tag">Required · {mandatoryFilledCount}/14</span>
              </div>
              <div className="dr-fields">
                {MANDATORY_GROUPS.map(group => (
                  <div className="dr-subgroup" key={group.title}>
                    <h3 className="dr-subtitle">{group.title}</h3>
                    <div className="dr-grid">
                      {group.indicators.map(item => {
                        const definitionId = item.definition ? `m-${item.key}-def` : undefined;
                        return (
                          <div
                            className={`dr-field ${fieldErrors[item.key] ? 'has-error' : ''}`}
                            key={item.key}
                          >
                            <label htmlFor={`m-${item.key}`}>{item.label}</label>
                            <input
                              id={`m-${item.key}`}
                              type="number"
                              min="0"
                              step="1"
                              inputMode="numeric"
                              placeholder="Enter whole number (0 if none)"
                              aria-describedby={definitionId}
                              value={formState.mandatory[item.key] ?? ''}
                              disabled={isLocked}
                              onChange={e => {
                                const value = e.target.value;
                                setFormState(prev =>
                                  prev
                                    ? {
                                        ...prev,
                                        mandatory: { ...prev.mandatory, [item.key]: value },
                                      }
                                    : prev,
                                );
                              }}
                            />
                            {fieldErrors[item.key] && (
                              <p className="dr-field-error">{fieldErrors[item.key]}</p>
                            )}
                            {item.definition && (
                              <p id={definitionId} className="dr-field-definition">
                                {item.definition}
                              </p>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
              <div className="dr-rules">
                <div className="dr-rules-title">Reporting guidance</div>
                <ul>
                  <li>
                    <strong>Zero differs from blank:</strong> Mandatory numerical fields accept 0
                    where no activity occurred. A blank field means unreported and will block
                    submission.
                  </li>
                  <li>
                    <strong>Avoid double counting:</strong> Count each person once per reporting
                    period for people-based indicators, even if they participate in several
                    activities.
                  </li>
                  <li>
                    <strong>Reached vs. heard the Gospel:</strong> &ldquo;Number of people
                    reached&rdquo; includes all unique outreach contacts, whereas &ldquo;Number of
                    people who heard the Gospel&rdquo; counts those who received a clear Gospel
                    presentation. Overlap between the two is expected; count each person once per
                    month.
                  </li>
                </ul>
              </div>
            </section>

            {/* Section 03: Optional Indicators */}
            <section className="dr-card" id="optional">
              <div className="dr-card-head">
                <div className="dr-card-title">
                  <span className="dr-step">03</span>
                  <div>
                    <h2>Optional indicators</h2>
                    <div className="dr-card-desc">
                      Report these 14 indicators when applicable. Enter 0 if applicable with zero
                      count, or leave blank when not applicable.
                    </div>
                  </div>
                </div>
                <span className="dr-tag optional">Optional · 14</span>
              </div>
              <div className="dr-fields">
                {OPTIONAL_GROUPS.map(group => (
                  <div className="dr-subgroup" key={group.title}>
                    <h3 className="dr-subtitle">{group.title}</h3>
                    <div className="dr-grid">
                      {group.indicators.map(item => (
                        <div
                          className={`dr-field ${fieldErrors[item.key] ? 'has-error' : ''}`}
                          key={item.key}
                        >
                          <label htmlFor={`o-${item.key}`}>{item.label}</label>
                          <input
                            id={`o-${item.key}`}
                            type="number"
                            min="0"
                            step="1"
                            inputMode="numeric"
                            placeholder="Leave blank if not applicable"
                            value={formState.optional[item.key] ?? ''}
                            disabled={isLocked}
                            onChange={e => {
                              const value = e.target.value;
                              setFormState(prev =>
                                prev
                                  ? {
                                      ...prev,
                                      optional: { ...prev.optional, [item.key]: value },
                                    }
                                  : prev,
                              );
                            }}
                          />
                          {fieldErrors[item.key] ? (
                            <p className="dr-field-error">{fieldErrors[item.key]}</p>
                          ) : (
                            <p className="dr-field-note">
                              Blank = not applicable; 0 = applicable with zero count.
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
              <div className="dr-rules">
                <div className="dr-rules-title">Evidence-based reporting</div>
                <ul>
                  <li>
                    Spiritual-growth indicators should be based on reasonable observations, not
                    assumptions or pressure to produce impressive numbers.
                  </li>
                  <li>
                    Leave an optional field blank when it does not apply to this month&rsquo;s
                    ministry activities.
                  </li>
                </ul>
              </div>
            </section>

            {/* Section 04: Narrative Indicators */}
            <section className="dr-card" id="narrative">
              <div className="dr-card-head">
                <div className="dr-card-title">
                  <span className="dr-step">04</span>
                  <div>
                    <h2>Narrative indicators</h2>
                    <div className="dr-card-desc">
                      Short descriptions provide context behind the numbers.
                    </div>
                  </div>
                </div>
                <span className="dr-tag optional">Written response · 4</span>
              </div>
              <div className="dr-narrative-fields">
                {NARRATIVE_INDICATORS.map(item => (
                  <div
                    className={`dr-field ${fieldErrors[item.key] ? 'has-error' : ''}`}
                    key={item.key}
                  >
                    <label htmlFor={`n-${item.key}`}>{item.label}</label>
                    {item.sensitiveWarning && (
                      <div className="dr-sensitive">{item.sensitiveWarning}</div>
                    )}
                    <textarea
                      id={`n-${item.key}`}
                      value={formState.narrative[item.key] ?? ''}
                      disabled={isLocked}
                      onChange={e => {
                        const value = e.target.value;
                        setFormState(prev =>
                          prev
                            ? {
                                ...prev,
                                narrative: { ...prev.narrative, [item.key]: value },
                              }
                            : prev,
                        );
                      }}
                    />
                    {fieldErrors[item.key] ? (
                      <p className="dr-field-error">{fieldErrors[item.key]}</p>
                    ) : (
                      <p className="dr-field-note">{item.hint}</p>
                    )}
                  </div>
                ))}
              </div>
            </section>

            <div className="dr-bottom">
              <div className="dr-bottom-note">
                {isLocked
                  ? 'This report has been submitted and is locked against changes.'
                  : 'Drafts remain private to you until submitted. Submitting locks the report for mission leadership review.'}
              </div>
              {!isLocked && (
                <div className="dr-actions">
                  <button
                    type="button"
                    className="dr-btn"
                    disabled={savingAction !== null}
                    onClick={() => void handleSaveOrSubmit('draft')}
                  >
                    {savingAction === 'draft' ? 'Saving draft…' : 'Save draft'}
                  </button>
                  <button
                    type="button"
                    className="dr-btn primary"
                    disabled={savingAction !== null}
                    onClick={() => void handleSaveOrSubmit('submit')}
                  >
                    {savingAction === 'submit' ? 'Submitting…' : 'Submit report'}
                  </button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: MY REPORTS LIST */}
      {activeTab === 'my-reports' && user.can_submit_reports && (
        <div className="dr-container">
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              marginBottom: 18,
              gap: 12,
              flexWrap: 'wrap',
            }}
          >
            <div>
              <div className="dr-eyebrow">Your reporting history</div>
              <h1 style={{ margin: 0, fontSize: '1.6rem', color: '#203650' }}>My reports</h1>
            </div>
            <button type="button" className="dr-btn primary" onClick={startNewReport}>
              + New monthly report
            </button>
          </div>

          <div className="dr-table-wrap">
            {myReportsLoading ? (
              <div style={{ padding: 24, color: '#617287' }}>Loading your reports…</div>
            ) : myReports.length === 0 ? (
              <div style={{ padding: 28, color: '#617287' }}>
                You have not saved or submitted any discipleship reports yet.
              </div>
            ) : (
              <table className="dr-table">
                <thead>
                  <tr>
                    <th>Period</th>
                    <th>Church / Ministry Context</th>
                    <th>Mandatory</th>
                    <th>Status</th>
                    <th>Updated</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {myReports.map(report => (
                    <tr key={report.id}>
                      <td>
                        <strong>{formatReportingPeriod(report.reporting_period)}</strong>
                      </td>
                      <td>{report.church_context || '—'}</td>
                      <td>
                        {report.mandatory_completed_count} / {report.mandatory_total_count}
                      </td>
                      <td>
                        <span className={`dr-pill ${report.status}`}>{report.status}</span>
                      </td>
                      <td>{formatDateTime(report.updated_at)}</td>
                      <td>
                        <button
                          type="button"
                          className="dr-btn"
                          onClick={() => void openExistingReport(report.id)}
                        >
                          {report.status === 'draft' ? 'Continue draft' : 'View'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: AUTHORIZED MISSION REVIEW */}
      {activeTab === 'review' && user.can_review_reports && (
        <div className="dr-container">
          {reviewBanner && (
            <div className={`dr-banner ${reviewBanner.type}`} role="alert">
              {reviewBanner.text}
            </div>
          )}

          {selectedReviewReport ? (
            <div>
              <div style={{ marginBottom: 16 }}>
                <button
                  type="button"
                  className="dr-btn"
                  onClick={() => {
                    setSelectedReviewReport(null);
                    setReviewBanner(null);
                  }}
                >
                  ← Back to submitted reports
                </button>
              </div>

              <div className="dr-card">
                <div className="dr-card-head">
                  <div>
                    <div className="dr-eyebrow">Submitted discipleship report</div>
                    <h2 style={{ fontSize: '1.35rem', margin: '4px 0' }}>
                      {selectedReviewReport.missionary_name} —{' '}
                      {formatReportingPeriod(selectedReviewReport.reporting_period)}
                    </h2>
                    <div className="dr-card-desc">
                      {selectedReviewReport.church_context} · Submitted{' '}
                      {formatDateTime(selectedReviewReport.submitted_at)}
                    </div>
                  </div>
                  <span className={`dr-pill ${selectedReviewReport.status}`}>
                    {selectedReviewReport.status}
                  </span>
                </div>

                <div className="dr-fields" style={{ paddingTop: 18 }}>
                  <h3 className="dr-subtitle">Mandatory indicators (14)</h3>
                  {MANDATORY_GROUPS.map(group => (
                    <div key={group.title} style={{ marginBottom: 16 }}>
                      <div
                        style={{
                          fontSize: '0.8rem',
                          fontWeight: 700,
                          color: '#617287',
                          marginBottom: 8,
                        }}
                      >
                        {group.title}
                      </div>
                      <div className="dr-review-grid">
                        {group.indicators.map(ind => {
                          const val = selectedReviewReport.mandatory[ind.key];
                          return (
                            <div className="dr-review-item" key={ind.key}>
                              <div className="dr-review-meta">
                                <span className="dr-review-label">{ind.label}</span>
                                {ind.definition && (
                                  <span className="dr-review-def">{ind.definition}</span>
                                )}
                              </div>
                              <span className={`dr-review-val ${val === null ? 'blank' : ''}`}>
                                {val === null ? 'Not reported (blank)' : val}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}

                  <h3 className="dr-subtitle" style={{ marginTop: 24 }}>
                    Optional indicators (14)
                  </h3>
                  {OPTIONAL_GROUPS.map(group => (
                    <div key={group.title} style={{ marginBottom: 16 }}>
                      <div
                        style={{
                          fontSize: '0.8rem',
                          fontWeight: 700,
                          color: '#617287',
                          marginBottom: 8,
                        }}
                      >
                        {group.title}
                      </div>
                      <div className="dr-review-grid">
                        {group.indicators.map(ind => {
                          const val = selectedReviewReport.optional[ind.key];
                          return (
                            <div className="dr-review-item" key={ind.key}>
                              <span className="dr-review-label">{ind.label}</span>
                              <span className={`dr-review-val ${val === null ? 'blank' : ''}`}>
                                {val === null ? 'Not reported (blank)' : val}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}

                  <h3 className="dr-subtitle" style={{ marginTop: 24 }}>
                    Narrative indicators (4)
                  </h3>
                  <div className="dr-grid">
                    {NARRATIVE_INDICATORS.map(item => (
                      <div
                        key={item.key}
                        style={{
                          padding: 14,
                          border: '1px solid #edf1f4',
                          borderRadius: 8,
                          background: '#fafcfe',
                        }}
                      >
                        <div style={{ fontWeight: 700, fontSize: '0.86rem', marginBottom: 6 }}>
                          {item.label}
                        </div>
                        <div
                          style={{
                            fontSize: '0.88rem',
                            color: selectedReviewReport.narrative[item.key] ? '#213248' : '#8a98a7',
                            whiteSpace: 'pre-wrap',
                            lineHeight: 1.55,
                          }}
                        >
                          {selectedReviewReport.narrative[item.key] || 'No narrative provided.'}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="dr-card">
                <div className="dr-card-head">
                  <div>
                    <h2>Mission leadership review</h2>
                    <div className="dr-card-desc">
                      Record pastoral follow-up notes and confirm review of this submitted report.
                    </div>
                  </div>
                </div>
                <form onSubmit={handleAcknowledgeReview} style={{ padding: '18px 22px 22px' }}>
                  <div className="dr-field" style={{ marginBottom: 14 }}>
                    <label htmlFor="reviewer-notes">Reviewer notes</label>
                    <textarea
                      id="reviewer-notes"
                      value={reviewerNotesInput}
                      onChange={e => setReviewerNotesInput(e.target.value)}
                      placeholder="Add optional leadership feedback or follow-up notes…"
                    />
                  </div>
                  <button type="submit" className="dr-btn primary" disabled={reviewSaving}>
                    {reviewSaving
                      ? 'Saving review…'
                      : selectedReviewReport.status === 'reviewed'
                        ? 'Update review notes'
                        : 'Mark as reviewed'}
                  </button>
                </form>
              </div>
            </div>
          ) : (
            <div>
              <div className="dr-review-head">
                <div>
                  <div className="dr-eyebrow">Authorized leadership access</div>
                  <h1 style={{ margin: '0 0 6px', fontSize: '1.6rem', color: '#203650' }}>
                    Submitted discipleship reports
                  </h1>
                  <p style={{ margin: 0, color: '#617287', fontSize: '0.9rem' }}>
                    Only submitted and reviewed reports appear here. Unsubmitted missionary drafts
                    remain private.
                  </p>
                </div>
                <div className="dr-export-actions">
                  <button
                    type="button"
                    className="dr-btn"
                    disabled={reviewLoading || reviewExporting !== null || reviewReports.length === 0}
                    onClick={() => void handleExportCsv('summary')}
                  >
                    {reviewExporting === 'summary' ? 'Exporting…' : 'Export summary CSV'}
                  </button>
                  <button
                    type="button"
                    className="dr-btn primary"
                    disabled={reviewLoading || reviewExporting !== null || reviewReports.length === 0}
                    onClick={() => void handleExportCsv('reports')}
                  >
                    {reviewExporting === 'reports' ? 'Exporting…' : 'Export reports CSV'}
                  </button>
                </div>
              </div>

              <form
                className="dr-filter-bar"
                onSubmit={e => {
                  e.preventDefault();
                  void loadReviewQueue({
                    from_period: reviewFilterFromPeriod,
                    to_period: reviewFilterToPeriod,
                    status: reviewFilterStatus,
                    q: reviewFilterQuery,
                  });
                }}
              >
                <div
                  className="dr-filter-presets"
                  role="group"
                  aria-label="Quick date range presets"
                >
                  <span className="dr-filter-presets-label">Quick ranges</span>
                  <div className="dr-filter-presets-buttons">
                    {reviewPeriodPresets.map(preset => {
                      const isActive =
                        reviewFilterFromPeriod === preset.fromPeriod &&
                        reviewFilterToPeriod === preset.toPeriod;
                      const rangeTitle =
                        preset.fromPeriod === preset.toPeriod
                          ? formatReportingPeriod(preset.fromPeriod)
                          : `${formatReportingPeriod(preset.fromPeriod)} – ${formatReportingPeriod(preset.toPeriod)}`;
                      return (
                        <button
                          key={preset.key}
                          type="button"
                          className={`dr-preset-btn ${isActive ? 'active' : ''}`}
                          aria-pressed={isActive}
                          title={rangeTitle}
                          onClick={() => handleApplyReviewPreset(preset)}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
                <div className="dr-field" style={{ minWidth: 155 }}>
                  <label htmlFor="filter-from-period">From month</label>
                  <input
                    id="filter-from-period"
                    type="month"
                    min="2020-01"
                    max={currentYearMonth}
                    value={reviewFilterFromPeriod}
                    onChange={e => setReviewFilterFromPeriod(e.target.value)}
                  />
                </div>
                <div className="dr-field" style={{ minWidth: 155 }}>
                  <label htmlFor="filter-to-period">To month</label>
                  <input
                    id="filter-to-period"
                    type="month"
                    min="2020-01"
                    max={currentYearMonth}
                    value={reviewFilterToPeriod}
                    onChange={e => setReviewFilterToPeriod(e.target.value)}
                  />
                </div>
                <div className="dr-field" style={{ minWidth: 150 }}>
                  <label htmlFor="filter-status">Status</label>
                  <select
                    id="filter-status"
                    value={reviewFilterStatus}
                    onChange={e => setReviewFilterStatus(e.target.value)}
                  >
                    <option value="">All submitted</option>
                    <option value="submitted">Submitted</option>
                    <option value="reviewed">Reviewed</option>
                  </select>
                </div>
                <div className="dr-field" style={{ flex: 1, minWidth: 180 }}>
                  <label htmlFor="filter-search">Search missionary or church</label>
                  <input
                    id="filter-search"
                    type="text"
                    placeholder="Name, username, or ministry context"
                    value={reviewFilterQuery}
                    onChange={e => setReviewFilterQuery(e.target.value)}
                  />
                </div>
                <button type="submit" className="dr-btn primary">
                  Filter
                </button>
                {(reviewFilterFromPeriod ||
                  reviewFilterToPeriod ||
                  reviewFilterStatus ||
                  reviewFilterQuery) && (
                  <button
                    type="button"
                    className="dr-btn"
                    onClick={() => {
                      setReviewFilterFromPeriod('');
                      setReviewFilterToPeriod('');
                      setReviewFilterStatus('');
                      setReviewFilterQuery('');
                      void loadReviewQueue({});
                    }}
                  >
                    Clear
                  </button>
                )}
              </form>

              {reviewCompliance && (
                <section
                  className="dr-card dr-compliance-card"
                  aria-label="Monthly submission compliance"
                >
                  <div className="dr-card-head">
                    <div>
                      <div className="dr-eyebrow">
                        Submission compliance · {formatReportingPeriod(reviewCompliance.period)}
                      </div>
                      <h2 style={{ fontSize: '1.15rem', margin: '4px 0 2px' }}>
                        {reviewCompliance.total_active_missionaries === 0
                          ? 'No active missionary accounts'
                          : `${reviewCompliance.submitted_count} of ${reviewCompliance.total_active_missionaries} active ${
                              reviewCompliance.total_active_missionaries === 1
                                ? 'missionary'
                                : 'missionaries'
                            } submitted`}
                      </h2>
                      <div className="dr-card-desc">
                        {reviewCompliance.compliance_rate !== null
                          ? `${reviewCompliance.compliance_rate}% submission rate · `
                          : ''}
                        {reviewCompliance.missing_count} outstanding for{' '}
                        {formatReportingPeriod(reviewCompliance.period)}. Unsubmitted missionary
                        drafts remain private.
                      </div>
                    </div>
                    <div className="dr-compliance-head-actions">
                      {reviewCompliance.total_active_missionaries === 0 ? (
                        <span className="dr-pill draft">No accounts</span>
                      ) : reviewCompliance.missing_count === 0 ? (
                        <span className="dr-pill reviewed">All submitted</span>
                      ) : (
                        <span className="dr-pill missing">
                          {reviewCompliance.missing_count} missing
                        </span>
                      )}
                      {reviewCompliance.missing_missionaries.length > 0 && (
                        <button
                          type="button"
                          className="dr-btn"
                          onClick={() => setShowMissingMissionaries(prev => !prev)}
                        >
                          {showMissingMissionaries
                            ? 'Hide outstanding list'
                            : 'Show outstanding list'}
                        </button>
                      )}
                    </div>
                  </div>

                  {reviewCompliance.total_active_missionaries === 0 ? (
                    <div className="dr-compliance-empty">
                      No active missionary accounts are currently configured.
                    </div>
                  ) : reviewCompliance.missing_count === 0 ? (
                    <div className="dr-compliance-complete">
                      All active missionaries have submitted a report for{' '}
                      {formatReportingPeriod(reviewCompliance.period)}.
                    </div>
                  ) : (
                    showMissingMissionaries && (
                      <div style={{ overflowX: 'auto' }}>
                        <table className="dr-table">
                          <thead>
                            <tr>
                              <th>Missionary</th>
                              <th>Username</th>
                              <th>Default ministry context</th>
                              <th>Email</th>
                            </tr>
                          </thead>
                          <tbody>
                            {reviewCompliance.missing_missionaries.map(missionary => (
                              <tr key={missionary.id}>
                                <td>
                                  <strong>{missionary.full_name}</strong>
                                </td>
                                <td>{missionary.username}</td>
                                <td>{missionary.default_ministry_context || '—'}</td>
                                <td>
                                  {missionary.email ? (
                                    <a
                                      className="dr-compliance-email"
                                      href={`mailto:${missionary.email}?subject=${encodeURIComponent(
                                        `Discipleship Report Follow-up — ${formatReportingPeriod(
                                          reviewCompliance.period,
                                        )}`,
                                      )}`}
                                    >
                                      {missionary.email}
                                    </a>
                                  ) : (
                                    '—'
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )
                  )}
                </section>
              )}

              {reviewSummary && reviewSummary.total_reports > 0 && (
                <section className="dr-card dr-summary-card" aria-label="Monthly discipleship summary">
                  <div className="dr-card-head">
                    <div>
                      <div className="dr-eyebrow">
                        {reviewFilterFromPeriod && reviewFilterToPeriod
                          ? reviewFilterFromPeriod === reviewFilterToPeriod
                            ? `Period totals · ${formatReportingPeriod(reviewFilterFromPeriod)}`
                            : `Period totals · ${formatReportingPeriod(reviewFilterFromPeriod)} – ${formatReportingPeriod(reviewFilterToPeriod)}`
                          : reviewFilterFromPeriod
                            ? `Period totals · From ${formatReportingPeriod(reviewFilterFromPeriod)}`
                            : reviewFilterToPeriod
                              ? `Period totals · Through ${formatReportingPeriod(reviewFilterToPeriod)}`
                              : 'Filtered totals'}
                      </div>
                      <h2 style={{ fontSize: '1.15rem', margin: '4px 0 2px' }}>
                        Discipleship summary ({reviewSummary.total_reports}{' '}
                        {reviewSummary.total_reports === 1 ? 'report' : 'reports'})
                      </h2>
                      <div className="dr-card-desc">
                        {reviewSummary.submitted_count} submitted · {reviewSummary.reviewed_count}{' '}
                        reviewed. Explicit 0 counts are included; blank optional indicators stay
                        empty and are never treated as 0.
                      </div>
                    </div>
                    <button
                      type="button"
                      className="dr-btn"
                      onClick={() => setShowSummaryDetails(prev => !prev)}
                    >
                      {showSummaryDetails ? 'Hide indicator totals' : 'Show indicator totals'}
                    </button>
                  </div>

                  {showSummaryDetails && (
                    <div className="dr-fields" style={{ paddingTop: 16 }}>
                      <h3 className="dr-subtitle">Mandatory indicator totals (14)</h3>
                      <div className="dr-review-grid" style={{ marginBottom: 18 }}>
                        {MANDATORY_GROUPS.flatMap(group => group.indicators).map(ind => {
                          const stat = reviewSummary.mandatory[ind.key];
                          const isBlank = !stat || stat.total === null;
                          return (
                            <div className="dr-review-item" key={ind.key}>
                              <div className="dr-review-meta">
                                <span className="dr-review-label">{ind.label}</span>
                                {stat && (
                                  <span className="dr-review-def">
                                    {stat.reported_count} of {reviewSummary.total_reports} reported
                                    {stat.zero_count > 0 ? ` · ${stat.zero_count} zero` : ''}
                                  </span>
                                )}
                              </div>
                              <span className={`dr-review-val ${isBlank ? 'blank' : ''}`}>
                                {isBlank ? 'Not reported (blank)' : stat.total}
                              </span>
                            </div>
                          );
                        })}
                      </div>

                      <h3 className="dr-subtitle">Optional indicator totals (14)</h3>
                      <div className="dr-review-grid">
                        {OPTIONAL_GROUPS.flatMap(group => group.indicators).map(ind => {
                          const stat = reviewSummary.optional[ind.key];
                          const isBlank = !stat || stat.total === null;
                          return (
                            <div className="dr-review-item" key={ind.key}>
                              <div className="dr-review-meta">
                                <span className="dr-review-label">{ind.label}</span>
                                {stat && (
                                  <span className="dr-review-def">
                                    {stat.reported_count} reported · {stat.blank_count} blank
                                    {stat.zero_count > 0 ? ` · ${stat.zero_count} zero` : ''}
                                  </span>
                                )}
                              </div>
                              <span className={`dr-review-val ${isBlank ? 'blank' : ''}`}>
                                {isBlank ? 'Not reported (blank)' : stat.total}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </section>
              )}

              <div className="dr-table-wrap">
                {reviewLoading ? (
                  <div style={{ padding: 24, color: '#617287' }}>Loading submitted reports…</div>
                ) : reviewReports.length === 0 ? (
                  <div style={{ padding: 28, color: '#617287' }}>
                    No submitted reports match the current filters.
                  </div>
                ) : (
                  <table className="dr-table">
                    <thead>
                      <tr>
                        <th>Period</th>
                        <th>Missionary</th>
                        <th>Church / Context</th>
                        <th>Status</th>
                        <th>Submitted</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {reviewReports.map(report => (
                        <tr key={report.id}>
                          <td>
                            <strong>{formatReportingPeriod(report.reporting_period)}</strong>
                          </td>
                          <td>{report.missionary_name}</td>
                          <td>{report.church_context || '—'}</td>
                          <td>
                            <span className={`dr-pill ${report.status}`}>{report.status}</span>
                          </td>
                          <td>{formatDateTime(report.submitted_at)}</td>
                          <td>
                            <button
                              type="button"
                              className="dr-btn"
                              onClick={() => void openReviewDetail(report.id)}
                            >
                              Review
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default MissionaryReports;
