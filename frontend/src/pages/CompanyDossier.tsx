import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { Failure, Loading, SourceLink, StatusMark, TableScroll } from '../components/ui'
import { request, useApi, type ApiError, type CompanyDetail, type Evidence, type Leader } from '../lib/api'
import { FIELD_LABEL, formatDate, formatNumber, plural } from '../lib/format'

const PAGE_STATUS: Record<string, string> = {
  fetched: 'Read',
  http_error: 'Error',
  timeout: 'Timed out',
  blocked: 'Blocked',
  no_content: 'Empty',
}

/** The dossier's one structural idea: every claim sits beside the passage it came from. */
export function CompanyDossier() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { data: company, error, reload } = useApi<CompanyDetail>(`/api/companies/${id}`)
  const [startError, setStartError] = useState<ApiError>()

  if (error) return <Failure error={error} retry={error.status === 404 ? undefined : reload} />
  if (!company) return <Loading what="the profile" />

  const hasProfile = company.confidence_score > 0
  const quotes = (field: string) => company.evidence.filter((item) => item.field === field)

  async function researchAgain() {
    try {
      const job = await request<{ job_id: string }>('/api/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ domains: [company!.domain] }),
      })
      navigate(`/jobs/${job.job_id}`)
    } catch (failure) {
      setStartError(failure as ApiError)
    }
  }

  return (
    <article>
      <header className="mb-10">
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-5">
          <div>
            <h1 className="!text-5xl sm:!text-[4rem]">{company.company_name ?? company.domain}</h1>
            <p className="mt-3 flex flex-wrap gap-x-6 gap-y-1 text-quiet">
              <SourceLink url={`https://${company.domain}`} />
              <StatusMark status={company.processing_status} />
              <span>Researched {formatDate(company.extraction_timestamp)}</span>
            </p>
          </div>
          <div className="flex flex-wrap gap-2 pt-2">
            <a className="btn" href={`/api/export/company/${company.id}.json`} download>
              Download JSON
            </a>
            <button className="btn" onClick={researchAgain}>
              Research again
            </button>
          </div>
        </div>
        {startError && (
          <div className="mt-6">
            <Failure error={startError} />
          </div>
        )}
        {company.processing_status !== 'success' && (
          <p className="mt-6 max-w-2xl border-l-2 border-warn pl-4">
            {company.processing_status === 'partial' ? 'This profile is incomplete' : 'This run did not produce a profile'}
            {company.error_reason && `: ${company.error_reason}`}.
          </p>
        )}
      </header>

      {hasProfile && (
        <>
          <Entry title="Overview" margin={<Quotes items={quotes('overview')} filled={Boolean(company.overview)} />}>
            {company.overview ? (
              <p className="max-w-[60ch] font-serif text-[1.45rem] leading-[1.5]">{company.overview}</p>
            ) : (
              <Missing />
            )}
          </Entry>

          <Entry
            title="Who it is for"
            margin={<Quotes items={quotes('target_audience')} filled={Boolean(company.target_audience)} />}
          >
            {company.target_audience ? (
              <p className="max-w-[62ch] font-serif text-[1.2rem] leading-[1.55]">{company.target_audience}</p>
            ) : (
              <Missing />
            )}
          </Entry>

          <Entry title="Leadership" margin={<Quotes items={quotes('leadership')} filled={company.leadership.length > 0} />}>
            {company.leadership.length ? (
              <ul>
                {company.leadership.map((person) => (
                  <Person key={person.name} person={person} />
                ))}
              </ul>
            ) : (
              <Missing>No one could be confirmed as a leader of this company.</Missing>
            )}
          </Entry>
        </>
      )}

      {(hasProfile || company.contact_emails.length > 0) && (
        <Entry
          title="Contact"
          margin={company.contact_emails.length > 0 && <p>Each address links to the page that publishes it.</p>}
        >
          {company.contact_emails.length ? (
            <ul className="max-w-xl">
              {company.contact_emails.map((email) => {
                const source = quotes('contact_emails').find((item) => item.snippet === email)
                return (
                  <li
                    key={email}
                    className="flex flex-wrap justify-between gap-x-6 border-b border-line py-2.5 first:pt-0 last:border-0"
                  >
                    <a href={`mailto:${email}`} className="hover:text-accent">
                      {email}
                    </a>
                    {source && <SourceLink url={source.source_url} className="text-sm" />}
                  </li>
                )
              })}
            </ul>
          ) : (
            <Missing>No address on the company's own domain was published on the pages read.</Missing>
          )}
        </Entry>
      )}

      {hasProfile && (
        <Entry
          title="Confidence"
          margin={<p>Calculated from what was found and how well it is backed. The model does not score itself.</p>}
        >
          <div className="grid items-start gap-x-10 gap-y-5 sm:grid-cols-[auto_minmax(0,1fr)]">
            <p className="font-serif text-6xl leading-none tabular-nums">{company.confidence_score.toFixed(2)}</p>
            <table className="w-full text-sm">
              <tbody>
                {company.confidence_breakdown.map((part) => (
                  <tr key={part.label}>
                    <th scope="row" className="py-1 pr-4 align-top font-normal !text-ink">
                      {part.label}
                      <span className="block text-quiet">{part.reason}</span>
                    </th>
                    <td className="w-28 py-2.5 align-top max-sm:hidden">
                      <div className="h-1.5 bg-line">
                        <div className="h-full bg-chart-in" style={{ width: `${(part.points / part.max) * 100}%` }} />
                      </div>
                    </td>
                    <td className="w-px py-1 pl-4 text-right align-top whitespace-nowrap">
                      {part.points.toFixed(2)} <span className="text-quiet">of {part.max.toFixed(2)}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Entry>
      )}

      <Entry
        title="How it was researched"
        margin={
          <>
            <p>{company.external_search_used ? 'Web search was used to fill gaps.' : 'Web search was not used.'}</p>
            {hasProfile && company.missing_fields.length > 0 && (
              <p className="mt-2">Still missing: {company.missing_fields.map((name) => FIELD_LABEL[name] ?? name).join(', ')}.</p>
            )}
            <Link to={`/jobs/${company.job_id}`} className="link mt-2 inline-block">
              Open the activity log
            </Link>
          </>
        }
      >
        {company.pages.length ? (
          <TableScroll>
            <table className="ledger min-w-[480px]">
              <thead>
                <tr>
                  <th>{plural(company.pages.length, 'page')} visited</th>
                  <th>Result</th>
                  <th className="!text-right">Characters used</th>
                </tr>
              </thead>
              <tbody>
                {company.pages.map((page) => (
                  <tr key={page.url}>
                    <td>
                      <SourceLink url={page.url} />
                    </td>
                    <td className={page.status === 'fetched' ? '' : 'text-bad'}>
                      {PAGE_STATUS[page.status] ?? page.status}
                      {page.http_status_code && page.status !== 'fetched' ? `, HTTP ${page.http_status_code}` : ''}
                    </td>
                    <td className="text-right">
                      {page.status === 'fetched' && !page.content_chars_extracted
                        ? 'Emails only'
                        : formatNumber(page.content_chars_extracted)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        ) : (
          <p className="text-quiet">No pages were visited.</p>
        )}
      </Entry>
    </article>
  )
}

function Entry({ title, margin, children }: { title: string; margin?: ReactNode; children: ReactNode }) {
  return (
    <section className="grid gap-x-12 gap-y-5 border-t border-line py-8 xl:grid-cols-[minmax(0,1fr)_272px]">
      <div className="min-w-0">
        <h2 className="mb-4 !font-sans !text-[15px] !font-semibold">{title}</h2>
        {children}
      </div>
      {margin && <aside className="text-sm leading-relaxed text-quiet xl:pt-10">{margin}</aside>}
    </section>
  )
}

function Quotes({ items, filled }: { items: Evidence[]; filled: boolean }) {
  if (!items.length) return filled ? <p>No exact quote was found to back this.</p> : null
  return (
    <div className="space-y-4">
      {items.map((item) => (
        <figure key={item.snippet + item.source_url}>
          <blockquote className="font-serif text-[15px] italic">“{item.snippet}”</blockquote>
          <figcaption className="mt-1">
            <SourceLink url={item.source_url} />
          </figcaption>
        </figure>
      ))}
    </div>
  )
}

function Person({ person }: { person: Leader }) {
  const others = person.corroborating_urls.length + 1
  return (
    <li className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1 border-b border-line py-3.5 first:pt-0 last:border-0">
      <div>
        <p className="font-serif text-xl">{person.name}</p>
        <p className="text-quiet first-letter:uppercase">{person.role}</p>
      </div>
      <div className="text-sm sm:text-right">
        {person.linkedin_url ? (
          <a className="link" href={person.linkedin_url} target="_blank" rel="noreferrer">
            LinkedIn profile
          </a>
        ) : (
          <span className="text-quiet">LinkedIn not found</span>
        )}
        <p className="text-quiet">
          {person.source === 'first_party' ? (
            'Named on the company site'
          ) : (
            <>
              Not on the pages read; {others} other sites agree (
              {[person.source_url!, ...person.corroborating_urls].map((url, index) => (
                <span key={url}>
                  {index > 0 && ', '}
                  <a className="link" href={url} target="_blank" rel="noreferrer" title={url}>
                    {index + 1}
                  </a>
                </span>
              ))}
              )
            </>
          )}
        </p>
      </div>
    </li>
  )
}

function Missing({ children = 'Not found.' }: { children?: string }) {
  return <p className="text-quiet">{children}</p>
}
