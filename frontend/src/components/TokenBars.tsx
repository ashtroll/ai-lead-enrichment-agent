import type { Totals } from '../lib/api'
import { formatCost, formatNumber } from '../lib/format'

/** Tokens per company, split into input and output. The figures sit beside each bar, so it doubles as a table. */
export function TokenBars({ rows }: { rows: (Totals & { domain: string })[] }) {
  const max = Math.max(...rows.map((row) => row.total_tokens), 1)
  return (
    <div>
      <div className="mb-4 flex gap-5 text-sm text-quiet">
        <Key className="bg-chart-in">Input tokens</Key>
        <Key className="bg-chart-out">Output tokens</Key>
      </div>
      <table className="w-full text-sm">
        <thead className="sr-only">
          <tr>
            <th>Company</th>
            <th>Input and output tokens</th>
            <th>Total tokens</th>
            <th>Estimated cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.domain} className="group">
              <td className="w-px py-1.5 pr-4 whitespace-nowrap">{row.domain}</td>
              <td className="relative py-1.5">
                <div className="flex h-4 gap-0.5">
                  <div className="bg-chart-in" style={{ width: `${(row.input_tokens / max) * 100}%` }} />
                  <div className="rounded-r-[4px] bg-chart-out" style={{ width: `${(row.output_tokens / max) * 100}%` }} />
                </div>
                <div className="pointer-events-none absolute top-full left-0 z-10 hidden rounded-md border border-line bg-sheet px-3 py-2 whitespace-nowrap shadow-sm group-hover:block">
                  {formatNumber(row.input_tokens)} in, {formatNumber(row.output_tokens)} out, {row.calls} requests
                </div>
              </td>
              <td className="w-px py-1.5 pl-4 text-right whitespace-nowrap">{formatNumber(row.total_tokens)}</td>
              <td className="w-px py-1.5 pl-4 text-right whitespace-nowrap text-quiet">{formatCost(row.estimated_cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Key({ className, children }: { className: string; children: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className={`size-2.5 rounded-[2px] ${className}`} />
      {children}
    </span>
  )
}
