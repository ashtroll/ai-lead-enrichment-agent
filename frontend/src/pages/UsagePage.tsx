import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { TokenBars } from '../components/TokenBars'
import { Empty, Failure, Loading, PageHeader, SourceLink, TableScroll } from '../components/ui'
import { useApi, type Usage } from '../lib/api'
import { formatCost, formatDate, formatNumber, formatTime, plural } from '../lib/format'
import { STAGE_LABEL, stageColor } from './Activity'

const PROBLEM_STAGES = ['page_failed', 'retrying', 'domain_crashed', 'domain_rejected']

export function UsagePage() {
  const { data, error, reload } = useApi<Usage>('/api/usage')
  const [problemsOnly, setProblemsOnly] = useState(false)

  if (error) return <Failure error={error} retry={reload} />
  if (!data) return <Loading what="usage" />
  if (!data.calls && !data.events.length) {
    return (
      <>
        <PageHeader title="Usage and logs" />
        <Empty title="No activity yet">Tokens, cost and errors are recorded as soon as a research job runs.</Empty>
      </>
    )
  }

  const events = problemsOnly ? data.events.filter((event) => PROBLEM_STAGES.includes(event.stage)) : data.events
  return (
    <>
      <PageHeader title="Usage and logs">
        {formatNumber(data.total_tokens)} tokens over {plural(data.calls, 'request')}, about {formatCost(data.estimated_cost_usd)}{' '}
        at list price.{' '}
        {data.failed_calls ? `${data.failed_calls} of those requests failed or were rate limited.` : 'No request failed.'}
      </PageHeader>

      <div className="space-y-14">
        <section>
          <h2 className="mb-3">Tokens by company</h2>
          {data.by_domain.length ? <TokenBars rows={data.by_domain} /> : <None>No model requests yet.</None>}
          <p className="mt-4 max-w-[75ch] text-sm text-quiet">{data.pricing_source_note}</p>
        </section>

        <section>
          <h2 className="mb-1">Models</h2>
          <TableScroll>
            <table className="ledger min-w-[560px]">
              <thead>
                <tr>
                  <th>Model</th>
                  <Right>Requests</Right>
                  <Right>Input</Right>
                  <Right>Output</Right>
                  <Right>Estimated cost</Right>
                </tr>
              </thead>
              <tbody>
                {data.by_model.map((row) => (
                  <tr key={row.model}>
                    <td>{row.model}</td>
                    <td className="text-right">{row.calls}</td>
                    <td className="text-right">{formatNumber(row.input_tokens)}</td>
                    <td className="text-right">{formatNumber(row.output_tokens)}</td>
                    <td className="text-right">{formatCost(row.estimated_cost_usd)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        </section>

        <section>
          <h2 className="mb-1">Model requests</h2>
          <TableScroll>
            <table className="ledger min-w-[760px]">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Company</th>
                  <th>Result</th>
                  <Right>Input</Right>
                  <Right>Output</Right>
                  <Right>Cost</Right>
                  <Right>Latency</Right>
                </tr>
              </thead>
              <tbody>
                {data.calls_log.map((call) => (
                  <tr key={call.id}>
                    <td className="whitespace-nowrap">{formatDate(call.timestamp)}</td>
                    <td>{call.domain}</td>
                    <td className={call.success ? '' : 'text-bad'}>
                      {call.success ? (call.call_type === 'correction' ? 'Corrected' : 'Extracted') : call.error}
                    </td>
                    <td className="text-right">{formatNumber(call.input_tokens)}</td>
                    <td className="text-right">{formatNumber(call.output_tokens)}</td>
                    <td className="text-right">{formatCost(call.estimated_cost_usd)}</td>
                    <td className="text-right whitespace-nowrap">{formatNumber(call.latency_ms ?? 0)} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        </section>

        <section>
          <h2 className="mb-1">Pages that could not be read</h2>
          {data.page_failures.length ? (
            <TableScroll>
              <table className="ledger min-w-[600px]">
                <tbody>
                  {data.page_failures.map((failure, index) => (
                    <tr key={index}>
                      <td className="whitespace-nowrap">{formatDate(failure.timestamp)}</td>
                      <td>
                        <SourceLink url={failure.url} />
                      </td>
                      <td className="text-bad">{failure.error ?? 'No readable text'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          ) : (
            <None>Every page visited so far was read.</None>
          )}
        </section>

        <section>
          <div className="mb-2 flex flex-wrap items-baseline justify-between gap-3">
            <h2>Event log</h2>
            <label className="flex cursor-pointer items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="accent-accent"
                checked={problemsOnly}
                onChange={(e) => setProblemsOnly(e.target.checked)}
              />
              Only failures and retries
            </label>
          </div>
          {events.length ? (
            <ol tabIndex={0} aria-label="Event log" className="max-h-[480px] overflow-y-auto border-y border-line py-2 text-sm">
              {events.map((event) => (
                <li
                  key={event.id}
                  className="grid grid-cols-[68px_minmax(0,1fr)] gap-x-4 py-1 sm:grid-cols-[68px_110px_116px_minmax(0,1fr)]"
                >
                  <Link
                    to={`/jobs/${event.job_id}`}
                    title={formatDate(event.timestamp)}
                    className="text-quiet tabular-nums hover:text-accent"
                  >
                    {formatTime(event.timestamp)}
                  </Link>
                  <span className="truncate">{event.domain}</span>
                  <span className={`max-sm:col-start-2 ${stageColor(event)}`}>{STAGE_LABEL[event.stage] ?? event.stage}</span>
                  <span className="break-words max-sm:col-start-2">{event.message}</span>
                </li>
              ))}
            </ol>
          ) : (
            <None>No failures or retries in the last 300 events.</None>
          )}
        </section>
      </div>
    </>
  )
}

const Right = ({ children }: { children: ReactNode }) => <th className="!text-right">{children}</th>
const None = ({ children }: { children: ReactNode }) => <p className="text-quiet">{children}</p>
