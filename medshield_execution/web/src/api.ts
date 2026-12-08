export interface Session {
  csrf: string
  role: 'workspace' | 'reviewer'
  display_name: string
}
export interface Health {
  trusted: 'READY' | 'OFFLINE'
  model: 'READY' | 'UNAVAILABLE' | 'NOT_REQUIRED'
  model_id: string
}
export interface Selection {
  operation: string
  field?: string | null
  filters: Record<string, string>
  entity?: string | null
}
export interface DraftStep extends Selection {
  dataset: string
  model: string | null
  purpose: string
  security: 'trusted_service' | 'two_party_mpc'
  route: {status: string; algorithm_id: string | null; checks: {algorithm_id: string; reasons: string[]}[]}
  approval: boolean
}
export interface PrivacyReceipt {
  decision: 'ALLOW' | 'DENY' | 'REVIEW'
  deterministic: 'PASSED' | 'BLOCKED'
  scout: string
  challenger: string
  verification: string
}
export interface Receipt {
  id?: string
  title: string
  status: string
  created: number
  events: {stage: string; state: string; at: number}[]
  elapsed_ms?: number | null
  review: boolean
  review_ref?: string
  can_resume?: boolean
  can_request_alternative?: boolean
  alternatives?: {id: string; original: Selection; alternative: Selection}[]
  error?: string
  privacy?: PrivacyReceipt
  route?: DraftStep['route']
}
export interface Task {
  id: string
  created: number
  conversation: string
  status: string
  planning: string
  source: string | null
  coverage?: {status: string; reason_codes: string[]; executable: boolean} | null
  steps: {index: number; status: string; plan: DraftStep; receipt?: Receipt; replacements?: Receipt[]}[]
}
export interface Artifact {
  statistic: string
  count?: number
  value?: string
  field?: string
  member?: boolean
  distribution?: Record<string, number>
}
export interface ApprovedReport { kind: 'APPROVED_STATISTICS'; facts: {fact_ref: string; label: string; value: string}[] }
export interface Update { task: Task; results: Record<string, Artifact>; report?: ApprovedReport | null }
export interface Capability {
  algorithm_id: string
  availability: string
  version: string | null
  operations: string[]
  models: string[]
  security_boundary: string
  threat_model: string | null
  input_format: string
  output_format: string
  verified: boolean
  installed: boolean
  executable: boolean
  security_bits: number | null
  max_absolute_error: number | null
  benchmark: {p95_ms: number; peak_memory_bytes: number; communication_bytes: number} | null
}
export interface History {
  items: Task[]
  legacy: Receipt[]
  historical_v3: {planning_correct: number; planning_total: number; normal_completed: number; normal_total: number} | null
}
export interface Review { status: string; purpose: string; dataset: string; expires_at: number; selection: Selection }

export async function api<T>(path: string, csrf?: string, body?: object): Promise<T> {
  const headers: Record<string, string> = {'X-MedShield-UI': '1'}
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    if (csrf) headers['X-MedShield-CSRF'] = csrf
  }
  let response: Response
  try {
    response = await fetch('/api' + path, {
      method: body === undefined ? 'GET' : 'POST',
      credentials: 'same-origin', cache: 'no-store', redirect: 'error', headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new Error('本地网页服务未能完成连接，请检查启动窗口。')
  }
  const data = await response.json().catch(() => null)
  if (!response.ok || !data) throw new Error(typeof data?.message === 'string' ? data.message :
    typeof data?.detail === 'string' ? data.detail : '服务未能完成此操作，请核对当前任务状态。')
  return data as T
}
