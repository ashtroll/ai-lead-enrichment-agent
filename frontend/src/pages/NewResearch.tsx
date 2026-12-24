import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { Failure, PageHeader, StatusMark } from '../components/ui'
import { request, useApi, type ApiError, type Company, type Health } from '../lib/api'
import { cleanDomain, formatDate, isDomain, plural } from '../lib/format'

const ASSIGNMENT_DOMAINS = ['postman.com', 'supabase.com', 'vapi.ai']
const MAX_DOMAINS = 25

export function NewResearch() {
  const navigate = useNavigate()
  const health = useApi<Health>('/api/health')
  const companies = useApi<Company[]>('/api/companies')
  const [domains, setDomains] = useState(ASSIGNMENT_DOMAINS)
  const [draft, setDraft] = useState('')
  const [error, setError] = useState<ApiError>()
  const [starting, setStarting] = useState(false)

  const cleaned = domains.map(cleanDomain)
  const problems = cleaned.map((domain, index) => {
    if (!domain) return 'Enter a domain or remove this row'
    if (!isDomain(domain)) return 'Not a domain. Use a form like example.com'
    if (cleaned.indexOf(domain) !== index) return 'Already in the list'
    return error?.domains[domain]
  })
  const ready = domains.length > 0 && domains.length <= MAX_DOMAINS && !problems.some(Boolean) && health.data?.groq_configured

  function addDraft() {
    const added = draft
      .split(/[\s,;]+/)
      .map(cleanDomain)
      .filter(Boolean)
    setDomains([...domains, ...added.filter((domain, i) => !cleaned.includes(domain) && added.indexOf(domain) === i)])
    setDraft('')
  }

  async function start(event: FormEvent) {
    event.preventDefault()
    if (draft.trim()) return addDraft()
    setStarting(true)
    setError(undefined)
    try {
      const job = await request<{ job_id: string }>('/api/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ domains: cleaned }),
      })
      navigate(`/jobs/${job.job_id}`)
    } catch (failure) {
      setError(failure as ApiError)
      setStarting(false)
    }
  }

  return (
    <>
      <PageHeader title="New research">
        List the companies to look into. Each one is researched on its own, so one failure does not stop the rest.
      </PageHeader>
      <form onSubmit={start} className="grid gap-x-14 gap-y-10 xl:grid-cols-[minmax(0,1fr)_280px]">
        <div>
          <table className="w-full">
            <thead className="text-sm">
              <tr>
                <th className="pb-2">Domain</th>
                <th className="pb-2 pl-5 max-sm:hidden">Last researched</th>
                <th>
                  <span className="sr-only">Remove</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {domains.map((domain, index) => {
                const previous = companies.data?.find((company) => company.domain === cleaned[index])
                return (
                  <tr key={index} className="border-t border-line align-top">
                    <td className="py-2.5">
                      <input
                        aria-label={`Domain ${index + 1}`}
                        aria-invalid={Boolean(problems[index])}
                        className={`field w-full ${problems[index] ? 'border-bad' : ''}`}
                        value={domain}
                        spellCheck={false}
                        onChange={(e) => setDomains(domains.map((d, i) => (i === index ? e.target.value : d)))}
                      />
                      {problems[index] && <p className="mt-1 text-sm text-bad">{problems[index]}</p>}
                    </td>
                    <td className="py-4 pl-5 text-sm text-quiet max-sm:hidden">
                      {previous ? (
                        <span className="flex flex-wrap gap-x-4">
                          <StatusMark status={previous.processing_status} />
                          {formatDate(previous.extraction_timestamp)}
                        </span>
                      ) : companies.data ? (
                        'Never'
                      ) : (
                        ''
                      )}
                    </td>
                    <td className="py-4 pl-4 text-right">
                      <button
                        type="button"
                        aria-label={`Remove ${domain || `domain ${index + 1}`}`}
                        className="text-sm text-quiet hover:text-bad"
                        onClick={() => setDomains(domains.filter((_, i) => i !== index))}
                      >
                        Remove
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
          <div className="flex gap-2 border-t border-line pt-4">
            <input
              aria-label="Add domains"
              className="field min-w-0 flex-1"
              placeholder="Add a domain, or paste several"
              value={draft}
              spellCheck={false}
              onChange={(e) => setDraft(e.target.value)}
            />
            <button type="button" className="btn" disabled={!draft.trim()} onClick={addDraft}>
              Add
            </button>
          </div>
        </div>

        <aside className="space-y-5">
          <h2>What will run</h2>
          <ol className="list-decimal space-y-2 pl-5 text-sm text-quiet marker:text-quiet">
            <li>Read the homepage and the most useful pages, up to eight per company, respecting robots.txt.</li>
            <li>Extract the profile with {health.data?.model ?? 'the configured Groq model'}.</li>
            <li>Check people and quotes against the text they came from.</li>
            <li>
              {health.data && !health.data.tavily_configured
                ? 'Web search is off because TAVILY_API_KEY is not set.'
                : 'Search the web only if leaders or their LinkedIn profiles are missing.'}
            </li>
          </ol>
          {health.data && !health.data.groq_configured && (
            <p role="alert" className="border-l-2 border-bad pl-4 text-sm">
              GROQ_API_KEY is not set. Add it to the .env file and restart the backend.
            </p>
          )}
          {health.error && <Failure error={health.error} retry={health.reload} />}
          {error && <Failure error={error} />}
          {domains.length > MAX_DOMAINS && <p className="text-sm text-bad">A job can hold up to {MAX_DOMAINS} domains.</p>}
          <button className="btn btn-primary w-full" disabled={starting || (!ready && !draft.trim())}>
            {starting ? 'Starting…' : `Research ${plural(domains.length, 'company', 'companies')}`}
          </button>
        </aside>
      </form>
    </>
  )
}
