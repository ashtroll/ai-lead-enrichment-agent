import { Link } from 'react-router-dom'
import { Empty, Failure, Loading, PageHeader, StatusMark } from '../components/ui'
import { useApi, type Company } from '../lib/api'
import { formatDate, plural } from '../lib/format'

export function Exports() {
  const { data, error, reload } = useApi<Company[]>('/api/companies')
  if (error) return <Failure error={error} retry={reload} />
  if (!data) return <Loading what="exports" />

  return (
    <>
      <PageHeader title="Exports">
        Files hold the latest run for each company, in the same format the command line writes.
      </PageHeader>
      {data.length === 0 ? (
        <Empty title="Nothing to export yet">
          <Link to="/new" className="link">
            Research some domains
          </Link>{' '}
          first.
        </Empty>
      ) : (
        <div className="max-w-3xl">
          <h2 className="mb-1">All companies</h2>
          <FileRow
            name="output.json"
            note={`${plural(data.length, 'profile')} with sources and evidence`}
            href="/api/export/output.json"
          />
          <FileRow
            name="companies.csv"
            note={`${plural(data.length, 'row')} for a spreadsheet, without the quotes`}
            href="/api/export/companies.csv"
          />

          <h2 className="mt-12 mb-1">One company</h2>
          {data.map((company) => (
            <FileRow
              key={company.id}
              name={`${company.domain}.json`}
              note={
                <span className="flex flex-wrap gap-x-4">
                  <StatusMark status={company.processing_status} />
                  {formatDate(company.extraction_timestamp)}
                </span>
              }
              href={`/api/export/company/${company.id}.json`}
            />
          ))}
        </div>
      )}
    </>
  )
}

function FileRow({ name, note, href }: { name: string; note: React.ReactNode; href: string }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-line py-4">
      <div>
        <p className="font-medium">{name}</p>
        <div className="text-sm text-quiet">{note}</div>
      </div>
      <a href={href} download={name} className="btn" aria-label={`Download ${name}`}>
        Download
      </a>
    </div>
  )
}
