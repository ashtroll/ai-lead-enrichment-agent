import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { Empty, Failure, Loading, PageHeader, StatusMark, TableScroll } from '../components/ui'
import { useApi, type Company } from '../lib/api'
import { formatDate, plural, STATUS_LABEL } from '../lib/format'

const COLUMNS = [
  ['company_name', 'Company'],
  ['processing_status', 'Status'],
  ['confidence_score', 'Confidence'],
  [null, 'Leaders'],
  [null, 'Emails'],
  ['extraction_timestamp', 'Researched'],
] as const

export function Companies() {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('search') ?? '')
  const status = params.get('status') ?? ''
  const sortBy = params.get('sort_by') ?? 'extraction_timestamp'
  const sortDir = params.get('sort_dir') ?? 'desc'

  function update(changes: Record<string, string>) {
    setParams(
      (previous) => {
        for (const [key, value] of Object.entries(changes)) value ? previous.set(key, value) : previous.delete(key)
        return previous
      },
      { replace: true },
    )
  }

  useEffect(() => {
    if (search === (params.get('search') ?? '')) return
    const timer = setTimeout(() => update({ search }), 250)
    return () => clearTimeout(timer)
  })

  const { data, error, reload } = useApi<Company[]>(`/api/companies?${params}`)
  const filtered = Boolean(params.get('search') || status)

  return (
    <>
      <PageHeader title="Companies">The latest run for each domain.</PageHeader>
      <div className="mb-6 flex flex-wrap gap-3">
        <input
          type="search"
          aria-label="Search companies"
          placeholder="Search by name or domain"
          className="field w-full sm:w-72"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <select
          aria-label="Filter by status"
          className="field"
          value={status}
          onChange={(e) => update({ status: e.target.value })}
        >
          <option value="">Any status</option>
          {Object.entries(STATUS_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </div>

      {error ? (
        <Failure error={error} retry={reload} />
      ) : !data ? (
        <Loading what="companies" />
      ) : data.length === 0 ? (
        filtered ? (
          <Empty title="No company matches">
            <button className="link" onClick={() => (setSearch(''), update({ search: '', status: '' }))}>
              Clear the search and filter
            </button>
          </Empty>
        ) : (
          <Empty title="No companies yet">
            <Link to="/new" className="link">
              Research some domains
            </Link>{' '}
            and their profiles will be listed here.
          </Empty>
        )
      ) : (
        <>
          <TableScroll>
            <table className="ledger min-w-[720px]">
              <thead>
                <tr>
                  {COLUMNS.map(([key, label]) => (
                    <th key={label} aria-sort={key === sortBy ? (sortDir === 'asc' ? 'ascending' : 'descending') : undefined}>
                      {key ? (
                        <button
                          className={`font-medium hover:text-ink ${key === sortBy ? 'text-ink' : ''}`}
                          onClick={() =>
                            update({ sort_by: key, sort_dir: key === sortBy && sortDir === 'desc' ? 'asc' : 'desc' })
                          }
                        >
                          {label}
                          {key === sortBy && <span aria-hidden="true"> {sortDir === 'asc' ? '↑' : '↓'}</span>}
                        </button>
                      ) : (
                        label
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.map((company) => (
                  <tr key={company.id}>
                    <td>
                      <Link to={`/companies/${company.id}`} className="font-serif text-lg leading-tight hover:text-accent">
                        {company.company_name ?? company.domain}
                      </Link>
                      <p className="text-quiet">{company.domain}</p>
                    </td>
                    <td>
                      <StatusMark status={company.processing_status} />
                    </td>
                    <td>{company.confidence_score.toFixed(2)}</td>
                    <td>{company.leadership.length || <span className="text-quiet">None</span>}</td>
                    <td>{company.contact_emails.length || <span className="text-quiet">None</span>}</td>
                    <td className="whitespace-nowrap">{formatDate(company.extraction_timestamp)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
          <p className="mt-4 text-sm text-quiet">{plural(data.length, 'company', 'companies')}</p>
        </>
      )}
    </>
  )
}
