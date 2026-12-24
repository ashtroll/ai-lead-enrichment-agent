import { useCallback, useEffect, useState } from 'react'

export type Status = 'success' | 'partial' | 'failed' | 'blocked' | 'no_content'

export interface Leader {
  name: string
  role: string
  linkedin_url: string | null
  source: 'first_party' | 'external_search'
  source_url: string | null
  corroborating_urls: string[]
}

export interface Evidence {
  field: string
  snippet: string
  source_url: string
}

export interface Company {
  id: string
  job_id: string
  domain: string
  company_name: string | null
  overview: string | null
  target_audience: string | null
  contact_emails: string[]
  leadership: Leader[]
  confidence_score: number
  source_urls: string[]
  evidence: Evidence[]
  missing_fields: string[]
  processing_status: Status
  error_reason: string | null
  external_search_used: boolean
  extraction_timestamp: string
}

export interface CrawledPage {
  url: string
  page_type: string
  status: string
  http_status_code: number | null
  content_chars_extracted: number
  error: string | null
  fetched_at: string
}

export interface CompanyDetail extends Company {
  pages: CrawledPage[]
  confidence_breakdown: { label: string; points: number; max: number; reason: string }[]
}

export interface Job {
  id: string
  domains: string[]
  status: 'pending' | 'running' | 'completed' | 'failed'
  created_at: string
  started_at: string | null
  completed_at: string | null
  companies: Pick<Company, 'id' | 'domain' | 'company_name' | 'processing_status' | 'confidence_score'>[]
}

export interface JobEvent {
  id: number
  domain: string | null
  stage: string
  message: string
  data?: { urls?: string[]; status?: string }
  timestamp: string
}

export interface Totals {
  calls: number
  input_tokens: number
  output_tokens: number
  total_tokens: number
  estimated_cost_usd: number
}

export interface Dashboard {
  total_jobs: number
  total_runs: number
  unique_companies: number
  status_counts: Partial<Record<Status, number>>
  page_counts: Record<string, number>
  average_confidence_score: number | null
  usage: Totals
}

export interface Usage extends Totals {
  failed_calls: number
  pricing_source_note: string
  by_domain: (Totals & { domain: string })[]
  by_model: (Totals & { model: string })[]
  calls_log: {
    id: string
    domain: string
    model: string
    call_type: string
    input_tokens: number
    output_tokens: number
    estimated_cost_usd: number | null
    success: boolean
    error: string | null
    latency_ms: number | null
    timestamp: string
  }[]
  page_failures: {
    url: string
    domain: string
    status: string
    http_status_code: number | null
    error: string | null
    timestamp: string
  }[]
  events: (JobEvent & { job_id: string })[]
}

export interface Health {
  status: string
  model: string
  groq_configured: boolean
  tavily_configured: boolean
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly domains: Record<string, string> = {},
  ) {
    super(message)
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
  } catch {
    throw new ApiError('The ScoutAI server is not reachable.', 0)
  }
  if (response.ok) return response.json()

  const detail = (await response.json().catch(() => null))?.detail
  // The Vite proxy answers 500 with no JSON body when nothing listens on port 8000.
  if (!detail && response.status >= 500) throw new ApiError('The ScoutAI server is not reachable.', response.status)
  throw new ApiError(
    typeof detail === 'string' ? detail : (detail?.message ?? `The request failed (${response.status}).`),
    response.status,
    detail?.domains,
  )
}

export function useApi<T>(path: string) {
  const [state, setState] = useState<{ path: string; data?: T; error?: ApiError }>({ path })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let current = true
    request<T>(path).then(
      (data) => current && setState({ path, data }),
      (error: ApiError) => current && setState({ path, error }),
    )
    return () => {
      current = false
    }
  }, [path, version])

  const reload = useCallback(() => setVersion((v) => v + 1), [])
  return { data: state.data, error: state.path === path ? state.error : undefined, reload }
}
