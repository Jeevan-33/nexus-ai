/** Shapes of what the backend sends. They mirror backend/app/schemas. */

export type Role = 'viewer' | 'analyst' | 'admin'

export interface CurrentUser {
  user_id: string
  email: string
  organization_id: string
  role: Role
}

export interface AccessToken {
  access_token: string
  token_type: 'bearer'
  expires_in: number
}

export interface Registered {
  user_id: string
  organization_id: string
  role: Role
}

export interface Organization {
  id: string
  name: string
  country: string
  currency: string
  timezone: string
  locale: string
  date_format: string
}

export interface Member {
  user_id: string
  email: string
  role: Role
}

export interface Supplier {
  id: string
  name: string
  default_lead_time_days: number
}

export interface SessionInfo {
  id: string
  created_at: string
  user_agent: string | null
  current: boolean
}

export type DatasetKind = 'sales' | 'inventory'

export interface Dataset {
  id: string
  kind: DatasetKind
  status: 'processing' | 'completed' | 'rejected'
  file_name: string
  rows_total: number
  rows_imported: number
  rows_duplicate: number
  date_from: string | null
  date_to: string | null
  created_at: string
  warnings: string[]
}

// Money and quantities arrive as decimal strings, so nothing is rounded on the way
export interface SalesSummary {
  revenue: string
  units: string
  lines: number
  orders: number
  products_sold: number
  returned_value: string
  average_daily_revenue: string
  previous_revenue: string | null
  revenue_change_pct: string | null
}

export type Interval = 'day' | 'week' | 'month'

export interface TrendPoint {
  period: string
  revenue: string
  units: string
  lines: number
}

export interface RevenueTrend {
  interval: Interval
  points: TrendPoint[]
}

export interface ProductRevenue {
  sku: string
  name: string
  revenue: string
  units: string
  share_pct: string
}

export interface CategoryRevenue {
  category: string
  revenue: string
  share_pct: string
}

export interface InventorySummary {
  as_of: string | null
  products_tracked: number
  stock_value: string
  products_without_cost: number
  out_of_stock: number
  low_stock: number
}

export interface InventoryItem {
  sku: string
  name: string
  quantity_on_hand: string
  status: 'out_of_stock' | 'low_stock' | 'in_stock'
  days_of_cover: string | null
}

export interface KnowledgeDocument {
  id: string
  title: string
  file_name: string
  min_role: Role
  page_count: number
  chunk_count: number
  created_at: string
  flagged: boolean
  needs_reindex: boolean
}

export interface Citation {
  number: number
  document_id: string
  chunk_id: string
  title: string
  page: number | null
  excerpt: string
  flagged: boolean
}

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: string | null
  citations: Citation[]
  created_at: string
}

export interface Answer {
  conversation_id: string
  message: ChatMessage
  related: Citation[]
  warnings: string[]
}

export interface Conversation {
  id: string
  title: string
  created_at: string
  updated_at: string
}

export interface ConversationDetail extends Conversation {
  messages: ChatMessage[]
}

export interface AssistantStatus {
  ready: boolean
  embedding: { name: string; available: boolean; problem: string | null }
  generation: { name: string; available: boolean; problem: string | null }
}
