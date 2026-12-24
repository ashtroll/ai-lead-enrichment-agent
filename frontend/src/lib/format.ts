import type { Job, Status } from './api'

const number = new Intl.NumberFormat('en')
export const formatNumber = (value: number) => number.format(value)

/** Costs here are fractions of a cent, so two decimals would show most of them as zero. */
export const formatCost = (value: number | null) =>
  value === null ? 'No price set' : `$${value.toFixed(value > 0 && value < 1 ? 4 : 2)}`

export const formatTime = (iso: string) => new Date(iso).toLocaleTimeString('en-GB')

export const formatDate = (iso: string) =>
  new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })

export function formatDuration(from: string, to: string | number) {
  const seconds = Math.max(0, Math.round((new Date(to).getTime() - new Date(from).getTime()) / 1000))
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`
}

export const plural = (count: number, one: string, many = `${one}s`) => `${formatNumber(count)} ${count === 1 ? one : many}`

/** "https://www.acme.com/about/" becomes "acme.com/about". */
export const shortUrl = (url: string) =>
  url
    .replace(/^https?:\/\/(www\.)?/, '')
    .replace(/[?#].*$/, '')
    .replace(/\/$/, '')

export const STATUS_LABEL: Record<Status, string> = {
  success: 'Complete',
  partial: 'Partial',
  failed: 'Failed',
  blocked: 'Blocked',
  no_content: 'No content',
}

export const JOB_LABEL: Record<Job['status'], string> = {
  pending: 'Waiting',
  running: 'Running',
  completed: 'Finished',
  failed: 'Interrupted',
}

export const FIELD_LABEL: Record<string, string> = {
  company_name: 'company name',
  overview: 'overview',
  target_audience: 'target audience',
  contact_emails: 'contact email',
  leadership: 'leadership',
  'leadership.linkedin_url': 'some LinkedIn profiles',
}

const DOMAIN = /^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/

export const cleanDomain = (raw: string) =>
  raw
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, '')
    .replace(/^www\./, '')
    .replace(/[/?#].*$/, '')

export const isDomain = (value: string) => DOMAIN.test(value)
