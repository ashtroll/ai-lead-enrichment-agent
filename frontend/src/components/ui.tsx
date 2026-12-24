import { Fragment, type ReactNode } from 'react'
import type { ApiError, Status } from '../lib/api'
import { shortUrl, STATUS_LABEL } from '../lib/format'

const STATUS_COLOR: Record<Status, string> = {
  success: 'text-good',
  partial: 'text-warn',
  failed: 'text-bad',
  blocked: 'text-bad',
  no_content: 'text-quiet',
}

/** Shape as well as colour, so the state still reads without colour vision. */
export function StatusMark({ status }: { status: Status }) {
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <svg viewBox="0 0 12 12" className={`size-3 shrink-0 ${STATUS_COLOR[status]}`} aria-hidden="true">
        {status === 'success' && <circle cx="6" cy="6" r="5" fill="currentColor" />}
        {status === 'partial' && (
          <>
            <circle cx="6" cy="6" r="4.25" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <path d="M6 1.75a4.25 4.25 0 0 1 0 8.5z" fill="currentColor" />
          </>
        )}
        {status === 'failed' && <path d="M2 2l8 8M10 2l-8 8" stroke="currentColor" strokeWidth="2" />}
        {status === 'blocked' && (
          <path d="M6 1.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM3 3l6 6" fill="none" stroke="currentColor" strokeWidth="1.5" />
        )}
        {status === 'no_content' && <circle cx="6" cy="6" r="4.25" fill="none" stroke="currentColor" strokeWidth="1.5" />}
      </svg>
      {STATUS_LABEL[status]}
    </span>
  )
}

export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-10 flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
      <div className="max-w-3xl">
        <h1>{title}</h1>
        {children && <p className="mt-3 max-w-2xl text-quiet">{children}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  )
}

export function Loading({ what }: { what: string }) {
  return (
    <p role="status" className="py-10 text-quiet">
      Loading {what}…
    </p>
  )
}

export function Failure({ error, retry }: { error: ApiError; retry?: () => void }) {
  const unreachable = error.status === 0 || error.status >= 500
  return (
    <div role="alert" className="max-w-xl border-l-2 border-bad py-1 pl-4">
      <p className="font-medium">{error.message}</p>
      {unreachable && <p className="mt-1 text-quiet">Start the backend on port 8000, then try again.</p>}
      {retry && (
        <button className="btn mt-3" onClick={retry}>
          Try again
        </button>
      )}
    </div>
  )
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="border-y border-line py-12">
      <p className="font-serif text-xl">{title}</p>
      <div className="mt-1 max-w-lg text-quiet">{children}</div>
    </div>
  )
}

export function SourceLink({ url, className = '' }: { url: string; className?: string }) {
  return (
    <a href={url} target="_blank" rel="noreferrer" title={url} className={`link break-words ${className}`}>
      {shortUrl(url)
        .split('/')
        .map((part, index) => (
          <Fragment key={index}>
            {index > 0 && '/'}
            {index > 0 && <wbr />}
            {part}
          </Fragment>
        ))}
    </a>
  )
}

/** Wide tables scroll inside their own box on small screens instead of stretching the page. */
export function TableScroll({ children }: { children: ReactNode }) {
  return <div className="-mx-1 overflow-x-auto px-1">{children}</div>
}
