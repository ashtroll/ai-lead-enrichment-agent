import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Failure, Loading, PageHeader, StatusMark } from '../components/ui'
import { useApi, type Job, type JobEvent } from '../lib/api'
import { formatDate, formatDuration, formatTime, plural } from '../lib/format'

export const STAGE_LABEL: Record<string, string> = {
  job_domain_start: 'Started',
  initialising_browser: 'Browser',
  visiting_homepage: 'Homepage',
  discovering_pages: 'Choosing pages',
  crawling_pages: 'Reading',
  extracting_content: 'Page read',
  page_failed: 'Page failed',
  calling_groq: 'Extracting',
  retrying: 'Retrying',
  validating_output: 'Checking',
  performing_external_search: 'Web search',
  tracking_cost: 'Usage',
  saving_results: 'Saved',
  domain_crashed: 'Failed',
  domain_rejected: 'Not valid',
}

export function stageColor(event: Pick<JobEvent, 'stage' | 'message'>) {
  if (['page_failed', 'domain_crashed', 'domain_rejected'].includes(event.stage)) return 'text-bad'
  if (event.stage === 'retrying' || event.message.startsWith('Rejected')) return 'text-warn'
  if (event.stage !== 'saving_results') return 'text-quiet'
  return event.message.includes(': success') ? 'text-good' : 'text-warn'
}

export function Activity() {
  const { id } = useParams()
  // Remounting per job keeps one job's log out of another's.
  return <JobLog key={id} id={id!} />
}

function JobLog({ id }: { id: string }) {
  const { data: job, error, reload } = useApi<Job>(`/api/jobs/${id}`)
  const [events, setEvents] = useState<JobEvent[]>([])
  const [connected, setConnected] = useState(true)
  const [now, setNow] = useState(Date.now())
  const [only, setOnly] = useState<string>()
  const active = job?.status === 'pending' || job?.status === 'running'

  useEffect(() => {
    const stream = new EventSource(`/api/jobs/${id}/events`)
    stream.onopen = () => setConnected(true)
    stream.onerror = () => setConnected(false)
    stream.addEventListener('progress', (message) => {
      const event: JobEvent = JSON.parse(message.data)
      // A reconnect replays the log from the start, so skip what is already shown.
      setEvents((previous) => (previous.length && previous[previous.length - 1].id >= event.id ? previous : [...previous, event]))
      if (event.stage === 'job_domain_start' || event.stage === 'saving_results') reload()
    })
    stream.addEventListener('done', () => {
      stream.close()
      reload()
    })
    return () => stream.close()
  }, [id, reload])

  useEffect(() => {
    if (!active) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [active])

  if (error) return <Failure error={error} retry={error.status === 404 ? undefined : reload} />
  if (!job) return <Loading what="the job" />

  const finished = job.companies.length
  const shown = only ? events.filter((event) => event.domain === only) : events
  return (
    <>
      <PageHeader
        title={
          job.status === 'failed'
            ? 'This job was interrupted'
            : `${active ? 'Researching' : 'Researched'} ${plural(job.domains.length, 'company', 'companies')}`
        }
        actions={
          !active && (
            <Link to="/companies" className="btn">
              View companies
            </Link>
          )
        }
      >
        {finished} of {job.domains.length} done
        {job.started_at && job.completed_at && ` in ${formatDuration(job.started_at, job.completed_at)}`}
        {job.started_at && active && `, running for ${formatDuration(job.started_at, now)}`}. Started{' '}
        {formatDate(job.started_at ?? job.created_at)}.
      </PageHeader>

      {!connected && active && (
        <p role="status" className="mb-6 border-l-2 border-warn pl-4">
          Lost the live connection. Reconnecting; the job itself keeps running.
        </p>
      )}

      <div className="grid gap-x-14 gap-y-10 xl:grid-cols-[minmax(0,1fr)_280px]">
        <aside className="xl:order-last">
          <h2 className="mb-2">Companies</h2>
          <ul className="text-sm">
            {job.domains.map((domain) => {
              const result = job.companies.find((company) => company.domain === domain)
              const latest = events.findLast((event) => event.domain === domain)
              return (
                <li key={domain} className="border-t border-line py-3">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="font-medium">{domain}</span>
                    {result ? (
                      <StatusMark status={result.processing_status} />
                    ) : (
                      <span className="text-quiet">
                        {!active ? 'Not finished' : latest ? (STAGE_LABEL[latest.stage] ?? latest.stage) : 'Waiting'}
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex gap-4">
                    {result && (
                      <Link to={`/companies/${result.id}`} className="link">
                        Open profile
                      </Link>
                    )}
                    {latest && job.domains.length > 1 && (
                      <button
                        className="text-quiet hover:text-ink"
                        aria-pressed={only === domain}
                        onClick={() => setOnly(only === domain ? undefined : domain)}
                      >
                        {only === domain ? 'Show whole log' : 'Show only this log'}
                      </button>
                    )}
                  </div>
                </li>
              )
            })}
          </ul>
        </aside>

        <section aria-label="Activity log">
          <h2 className="mb-2">{only ? `Log for ${only}` : 'Log'}</h2>
          {shown.length === 0 && (
            <p className="border-t border-line py-4 text-quiet">
              {active ? 'Waiting for the first event. Jobs run one at a time.' : 'No events were recorded.'}
            </p>
          )}
          <ol className="text-sm">
            {shown.map((event, index) => (
              <li key={event.id}>
                {event.domain !== shown[index - 1]?.domain && (
                  <h3 className="border-t border-line pt-5 pb-2 text-base font-semibold">{event.domain}</h3>
                )}
                <div className="grid grid-cols-[68px_minmax(0,1fr)] gap-x-4 py-1 sm:grid-cols-[68px_116px_minmax(0,1fr)]">
                  <time dateTime={event.timestamp} className="text-quiet tabular-nums">
                    {formatTime(event.timestamp)}
                  </time>
                  <span className={stageColor(event)}>{STAGE_LABEL[event.stage] ?? event.stage}</span>
                  <span className="break-words max-sm:col-start-2">
                    {event.message}
                    {event.data?.urls && event.data.urls.length > 0 && (
                      <details className="text-quiet">
                        <summary className="w-fit cursor-pointer hover:text-ink">
                          {plural(event.data.urls.length, 'address', 'addresses')}
                        </summary>
                        <ul className="py-1 pl-4">
                          {event.data.urls.map((url) => (
                            <li key={url}>{url}</li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </span>
                </div>
              </li>
            ))}
          </ol>
          {active && shown.length > 0 && (
            <p role="status" className="mt-3 flex items-center gap-2.5 text-sm text-quiet">
              <span className="size-2 animate-pulse rounded-full bg-accent" />
              Working
            </p>
          )}
        </section>
      </div>
    </>
  )
}
