import axios from 'axios';

// Dedicated private client with credentials and CSRF support; never cached in browser storage.
const privateApi = axios.create({
  baseURL: '/api',
  withCredentials: true,
  xsrfCookieName: 'csrftoken',
  xsrfHeaderName: 'X-CSRFToken',
});

const readCookie = (name: string): string | null => {
  if (typeof document === 'undefined') return null;
  const parts = document.cookie.split('; ');
  for (const part of parts) {
    const eqIndex = part.indexOf('=');
    if (eqIndex > 0 && part.slice(0, eqIndex) === name) {
      return decodeURIComponent(part.slice(eqIndex + 1));
    }
  }
  return null;
};

privateApi.interceptors.request.use(config => {
  const method = (config.method ?? 'get').toUpperCase();
  if (!['GET', 'HEAD', 'OPTIONS', 'TRACE'].includes(method)) {
    const token = readCookie('csrftoken');
    if (token) {
      config.headers = config.headers ?? {};
      config.headers['X-CSRFToken'] = token;
    }
  }
  return config;
});

export interface AuthUser {
  id: number;
  username: string;
  full_name: string;
  email: string;
  must_change_password: boolean;
  password_change_url: string | null;
  can_submit_reports: boolean;
  can_review_reports: boolean;
  default_ministry_context: string;
}

export interface AuthSession {
  authenticated: boolean;
  user: AuthUser | null;
}

export type ReportStatus = 'draft' | 'submitted' | 'reviewed';

export interface DiscipleshipReportSummary {
  id: number;
  reporting_period: string;
  missionary_id: number;
  missionary_username: string;
  missionary_name: string;
  church_context: string;
  status: ReportStatus;
  submitted_at: string | null;
  reviewed_at: string | null;
  reviewed_by_name: string | null;
  reviewer_notes: string;
  created_at: string | null;
  updated_at: string | null;
  mandatory_completed_count: number;
  mandatory_total_count: number;
}

export interface DiscipleshipReportDetail extends DiscipleshipReportSummary {
  mandatory: Record<string, number | null>;
  optional: Record<string, number | null>;
  narrative: Record<string, string>;
}

export interface IndicatorSummaryStat {
  total: number | null;
  reported_count: number;
  zero_count: number;
  blank_count: number;
}

export interface DiscipleshipReviewSummary {
  total_reports: number;
  submitted_count: number;
  reviewed_count: number;
  periods: string[];
  mandatory: Record<string, IndicatorSummaryStat>;
  optional: Record<string, IndicatorSummaryStat>;
}

export interface ReviewQueueResponse {
  reports: DiscipleshipReportSummary[];
  summary: DiscipleshipReviewSummary;
}

export interface ReportWritePayload {
  action: 'draft' | 'submit';
  reporting_period: string;
  missionary_name: string;
  church_context: string;
  mandatory: Record<string, number | null>;
  optional: Record<string, number | null>;
  narrative: Record<string, string>;
}

export interface ReportApiErrorData {
  error?: string;
  code?: string;
  field_errors?: Record<string, string>;
  existing_report_id?: number;
  existing_status?: ReportStatus;
  must_change_password?: boolean;
  password_change_url?: string;
}

export const extractApiError = (err: unknown): { status?: number; data: ReportApiErrorData } => {
  if (axios.isAxiosError<ReportApiErrorData>(err)) {
    return {
      status: err.response?.status,
      data: err.response?.data ?? {},
    };
  }
  return { data: { error: 'An unexpected error occurred. Please try again.' } };
};

export const ensureCsrfCookie = async (): Promise<void> => {
  await privateApi.get('/auth/csrf/');
};

export const fetchAuthSession = async (): Promise<AuthSession> => {
  const { data } = await privateApi.get<AuthSession>('/auth/me/');
  return data;
};

export const signIn = async (username: string, password: string): Promise<AuthSession> => {
  await ensureCsrfCookie();
  const { data } = await privateApi.post<AuthSession>('/auth/login/', { username, password });
  return data;
};

export const signOut = async (): Promise<AuthSession> => {
  await ensureCsrfCookie();
  const { data } = await privateApi.post<AuthSession>('/auth/logout/');
  return data;
};

export const listMyReports = async (): Promise<DiscipleshipReportSummary[]> => {
  const { data } = await privateApi.get<{ reports: DiscipleshipReportSummary[] }>('/reports/');
  return data.reports;
};

export const getMyReport = async (reportId: number): Promise<DiscipleshipReportDetail> => {
  const { data } = await privateApi.get<{ report: DiscipleshipReportDetail }>(`/reports/${reportId}/`);
  return data.report;
};

export const createMyReport = async (payload: ReportWritePayload): Promise<DiscipleshipReportDetail> => {
  await ensureCsrfCookie();
  const { data } = await privateApi.post<{ report: DiscipleshipReportDetail }>('/reports/', payload);
  return data.report;
};

export const updateMyReport = async (
  reportId: number,
  payload: ReportWritePayload,
): Promise<DiscipleshipReportDetail> => {
  await ensureCsrfCookie();
  const { data } = await privateApi.put<{ report: DiscipleshipReportDetail }>(`/reports/${reportId}/`, payload);
  return data.report;
};

export const listReviewReports = async (filters: {
  period?: string;
  status?: string;
  q?: string;
} = {}): Promise<ReviewQueueResponse> => {
  const params: Record<string, string> = {};
  if (filters.period) params.period = filters.period;
  if (filters.status) params.status = filters.status;
  if (filters.q) params.q = filters.q;
  const { data } = await privateApi.get<ReviewQueueResponse>('/reports/review/', { params });
  return data;
};

export const downloadReviewReportsCsv = async (
  filters: { period?: string; status?: string; q?: string } = {},
  mode: 'reports' | 'summary' = 'reports',
): Promise<string> => {
  const params: Record<string, string> = { mode };
  if (filters.period) params.period = filters.period;
  if (filters.status) params.status = filters.status;
  if (filters.q) params.q = filters.q;

  const response = await privateApi.get<Blob>('/reports/review/export/', {
    params,
    responseType: 'blob',
  });

  const disposition = String(response.headers['content-disposition'] ?? '');
  const filenameMatch = /filename="?([^";]+)"?/i.exec(disposition);
  const periodSlug = filters.period || 'all-periods';
  const fallbackName =
    mode === 'summary'
      ? `discipleship-summary-${periodSlug}.csv`
      : `discipleship-reports-${periodSlug}.csv`;
  const filename = filenameMatch?.[1] || fallbackName;

  const blob = new Blob([response.data], { type: 'text/csv;charset=utf-8;' });
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.setAttribute('download', filename);
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);

  return filename;
};

export const getReviewReport = async (reportId: number): Promise<DiscipleshipReportDetail> => {
  const { data } = await privateApi.get<{ report: DiscipleshipReportDetail }>(`/reports/review/${reportId}/`);
  return data.report;
};

export const acknowledgeReviewReport = async (
  reportId: number,
  reviewerNotes: string,
): Promise<DiscipleshipReportDetail> => {
  await ensureCsrfCookie();
  const { data } = await privateApi.post<{ report: DiscipleshipReportDetail }>(
    `/reports/review/${reportId}/acknowledge/`,
    { reviewer_notes: reviewerNotes },
  );
  return data.report;
};
