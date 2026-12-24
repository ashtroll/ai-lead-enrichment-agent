import { Link } from 'react-router-dom'
import { TokenBars } from '../components/TokenBars'
import { Empty, Failure, Loading, PageHeader, StatusMark } from '../components/ui'
import { useApi, type Company, type Dashboard, type Job, type Status, type Usage } from '../lib/api'
import { formatCost, formatDate, formatNumber, JOB_LABEL, plural, STATUS_LABEL } from '../lib/format'

export function Overview() {
  const dashboard = useApi<Dashboard>('/api/dashboard')
  const companies = useApi<Company[]>('/api/companies')
  const jobs = useApi<Job[]>('/api/jobs')
  const usage = useApi<Usage>('/api/usage')

  const error = dashboard.error ?? companies.error ?? jobs.error ?? usage.error
  if (error) {
    const retry = () => [dashboard, companies, jobs, usage].forEach((source) => source.reload())
    return <Failure error={error} retry={retry} />
  }
  if (!dashboard.data || !companies.data || !jobs.data || !usage.data) return <Loading what="the overview" />

  const d = dashboard.data
  if (d.total_jobs === 0) {
    return (
      <>
        <PageHeader title="Nothing researched yet" />
        <Empty title="Start with a few company domains">
          ScoutAI reads each company's website and writes a sourced profile.{' '}
          <Link to="/new" className="link">
            Set up the first job
          </Link>
        </Empty>
      </>
    )
  }

  const average = d.average_confidence_score
  const statuses = Object.entries(d.status_counts) as [Status, number][]
  return (
    <>
      <PageHeader
        title={
          d.unique_companies === 0
            ? 'No profiles yet'
            : `${plural(d.unique_companies, 'company', 'companies')} on file${average === null ? '' : `, average confidence ${average.toFixed(2)}`}`
        }
      />
      <div className="grid gap-x-14 gap-y-12 xl:grid-cols-[minmax(0,1fr)_280px]">
        <section>
          <h2 className="mb-2">Latest profiles</h2>
          {companies.data.length === 0 && (
            <p className="border-t border-line py-4 text-quiet">
              Profiles appear here as each company finishes.{' '}
              <Link to={`/jobs/${jobs.data[0].id}`} className="link">
                Follow the current job
              </Link>
            </p>
          )}
          <ul>
            {companies.data.slice(0, 5).map((company) => (
              <li key={company.id} className="border-t border-line py-5">
                <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
                  <Link to={`/companies/${company.id}`} className="font-serif text-2xl hover:text-accent">
                    {company.company_name ?? company.domain}
                  </Link>
                  <span className="flex gap-5 text-sm">
                    <StatusMark status={company.processing_status} />
                    <span className="tabular-nums">{company.confidence_score.toFixed(2)}</span>
                  </span>
                </div>
                <p className="mt-1.5 max-w-[68ch] text-quiet">{company.overview ?? company.error_reason}</p>
              </li>
            ))}
          </ul>
          {companies.data.length > 5 && (
            <Link to="/companies" className="link text-sm">
              All {companies.data.length} companies
            </Link>
          )}
        </section>

        <aside>
          <h2 className="mb-2">On record</h2>
          <dl className="text-sm">
            <Row label="Research jobs">{formatNumber(d.total_jobs)}</Row>
            <Row label="Company runs">{formatNumber(d.total_runs)}</Row>
            {statuses.map(([status, count]) => (
              <Row key={status} label={STATUS_LABEL[status]} indent>
                {formatNumber(count)}
              </Row>
            ))}
            <Row label="Pages read">{formatNumber(d.page_counts.fetched ?? 0)}</Row>
            <Row label="Tokens used">{formatNumber(d.usage.total_tokens)}</Row>
            <Row label="Estimated spend">{formatCost(d.usage.estimated_cost_usd)}</Row>
          </dl>
        </aside>

        <section>
          <h2 className="mb-3">Tokens by company</h2>
          {usage.data.by_domain.length ? (
            <TokenBars rows={usage.data.by_domain.slice(0, 8)} />
          ) : (
            <p className="text-quiet">No model requests have been made yet.</p>
          )}
        </section>

        <aside>
          <h2 className="mb-2">Recent jobs</h2>
          <ul className="text-sm">
            {jobs.data.slice(0, 6).map((job) => (
              <li key={job.id} className="border-t border-line py-2.5">
                <Link to={`/jobs/${job.id}`} className="link">
                  {job.domains.length > 2 ? `${job.domains[0]} and ${job.domains.length - 1} more` : job.domains.join(' and ')}
                </Link>
                <p className="text-quiet">
                  {JOB_LABEL[job.status]}, {formatDate(job.created_at)}
                </p>
              </li>
            ))}
          </ul>
        </aside>
      </div>
    </>
  )
}

function Row({ label, indent, children }: { label: string; indent?: boolean; children: string }) {
  return (
    <div className="flex justify-between border-t border-line py-2">
      <dt className={indent ? 'pl-4 text-quiet' : ''}>{label}</dt>
      <dd className="tabular-nums">{children}</dd>
    </div>
  )
}
