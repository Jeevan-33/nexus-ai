import { apiDownload, apiRequest, MODEL_TIMEOUT_MS, setAccessToken } from './client'
import type {
  AccessToken,
  Answer,
  AssistantStatus,
  Conversation,
  ConversationDetail,
  KnowledgeDocument,
  Role,
  Member,
  Organization,
  Registered,
  SessionInfo,
  Supplier,
  CurrentUser,
  CategoryRevenue,
  Dataset,
  DatasetKind,
  Interval,
  InventoryItem,
  InventorySummary,
  ProductRevenue,
  RevenueTrend,
  SalesSummary,
} from './types'

export const authApi = {
  register: (organizationName: string, email: string, password: string) =>
    apiRequest<Registered>('/auth/register', {
      method: 'POST',
      anonymous: true,
      body: { organization_name: organizationName, email, password },
    }),

  /** Signs in and keeps the access token in memory. */
  async login(email: string, password: string): Promise<void> {
    const token = await apiRequest<AccessToken>('/auth/login', {
      method: 'POST',
      anonymous: true,
      body: { email, password },
    })
    setAccessToken(token.access_token)
  },

  me: () => apiRequest<CurrentUser>('/auth/me'),

  async logout(): Promise<void> {
    try {
      await apiRequest<void>('/auth/logout', { method: 'POST', anonymous: true, csrf: true })
    } finally {
      // Even if the server could not be told, this browser forgets the session
      setAccessToken(null)
    }
  },

  sessions: () => apiRequest<SessionInfo[]>('/auth/sessions'),
  revokeSession: (id: string) => apiRequest<void>(`/auth/sessions/${id}`, { method: 'DELETE' }),
  changePassword: (currentPassword: string, newPassword: string) =>
    apiRequest<void>('/auth/password', {
      method: 'POST',
      body: { current_password: currentPassword, new_password: newPassword },
    }),
}

export const organizationApi = {
  get: () => apiRequest<Organization>('/organization'),
  rename: (name: string) =>
    apiRequest<Organization>('/organization', { method: 'PATCH', body: { name } }),
  members: () => apiRequest<Member[]>('/members'),
  suppliers: () => apiRequest<Supplier[]>('/suppliers?limit=100'),
}

export interface Period {
  from?: string
  to?: string
}

/** '?from=...&to=...', leaving out whatever is empty. */
function query(values: object): string {
  const entries = Object.entries(values).filter(([, value]) => value)
  return entries.length ? `?${new URLSearchParams(entries).toString()}` : ''
}

export interface UploadOptions {
  keepRepeats?: boolean
  replaces?: string
  password?: string
}

export const datasetApi = {
  list: () => apiRequest<Dataset[]>('/datasets?limit=20'),
  upload: (kind: DatasetKind, file: File, options: UploadOptions = {}) => {
    const form = new FormData()
    form.append('kind', kind)
    form.append('file', file)
    if (options.keepRepeats) form.append('keep_repeats', 'true')
    if (options.replaces) {
      form.append('replaces', options.replaces)
      form.append('password', options.password ?? '')
    }
    return apiRequest<Dataset>('/datasets', { method: 'POST', form })
  },
  remove: (id: string, password: string) =>
    apiRequest<void>(`/datasets/${id}`, { method: 'DELETE', body: { password } }),
}

export const analyticsApi = {
  summary: (period: Period) => apiRequest<SalesSummary>(`/analytics/summary${query(period)}`),
  trend: (period: Period, interval: Interval) =>
    apiRequest<RevenueTrend>(`/analytics/revenue-trend${query({ ...period, interval })}`),
  topProducts: (period: Period) =>
    apiRequest<ProductRevenue[]>(`/analytics/top-products${query(period)}`),
  categories: (period: Period) =>
    apiRequest<CategoryRevenue[]>(`/analytics/revenue-by-category${query(period)}`),
  inventorySummary: () => apiRequest<InventorySummary>('/analytics/inventory/summary'),
  inventoryItems: () => apiRequest<InventoryItem[]>('/analytics/inventory/items?limit=10'),
}

export const reportApi = {
  download: (report: string, format: 'csv' | 'xlsx', period: Period) =>
    apiDownload(`/reports/export${query({ report, format, ...period })}`),
}

export const documentApi = {
  list: () => apiRequest<KnowledgeDocument[]>('/documents?limit=100'),
  upload: (file: File, title: string, minRole: Role) => {
    const form = new FormData()
    form.append('file', file)
    form.append('title', title)
    form.append('min_role', minRole)
    return apiRequest<KnowledgeDocument>('/documents', {
      method: 'POST',
      form,
      timeoutMs: MODEL_TIMEOUT_MS,
    })
  },
  changeAccess: (id: string, minRole: Role) =>
    apiRequest<KnowledgeDocument>(`/documents/${id}`, {
      method: 'PATCH',
      body: { min_role: minRole },
    }),
  reindex: (id: string) =>
    apiRequest<KnowledgeDocument>(`/documents/${id}/reindex`, {
      method: 'POST',
      timeoutMs: MODEL_TIMEOUT_MS,
    }),
  remove: (id: string, password: string) =>
    apiRequest<void>(`/documents/${id}`, { method: 'DELETE', body: { password } }),
}

export const assistantApi = {
  status: () => apiRequest<AssistantStatus>('/assistant/status'),
  warmUp: () => apiRequest<unknown>('/assistant/warm-up', { method: 'POST' }),
  ask: (question: string, conversationId: string | null) =>
    apiRequest<Answer>('/assistant/questions', {
      method: 'POST',
      body: { question, ...(conversationId && { conversation_id: conversationId }) },
      timeoutMs: MODEL_TIMEOUT_MS,
    }),
  conversations: () => apiRequest<Conversation[]>('/assistant/conversations?limit=30'),
  conversation: (id: string) => apiRequest<ConversationDetail>(`/assistant/conversations/${id}`),
  remove: (id: string) => apiRequest<void>(`/assistant/conversations/${id}`, { method: 'DELETE' }),
}
