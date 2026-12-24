import { useEffect, useState } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'

const LINKS = [
  ['/', 'Overview'],
  ['/companies', 'Companies'],
  ['/usage', 'Usage and logs'],
  ['/exports', 'Exports'],
]

export function Shell() {
  const [theme, setTheme] = useState(document.documentElement.dataset.theme)
  const { pathname } = useLocation()

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    localStorage.setItem('theme', next)
    setTheme(next)
  }

  return (
    <div className="mx-auto max-w-[1320px] lg:grid lg:grid-cols-[208px_minmax(0,1fr)]">
      <a href="#main" className="btn sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-20">
        Skip to content
      </a>
      <header className="flex flex-wrap items-center gap-x-6 gap-y-3 border-b border-line px-5 py-4 lg:sticky lg:top-0 lg:h-screen lg:flex-col lg:flex-nowrap lg:items-stretch lg:border-r lg:border-b-0 lg:py-9 lg:pr-6 lg:pl-7">
        <Link to="/" className="lg:mb-7">
          <span className="block font-serif text-[1.6rem] leading-none font-medium tracking-tight">ScoutAI</span>
          <span className="mt-1.5 hidden text-[13px] leading-snug text-quiet lg:block">Autonomous company intelligence</span>
        </Link>
        <Link to="/new" className="btn btn-primary max-lg:ml-auto lg:mb-5">
          New research
        </Link>
        <nav
          aria-label="Main"
          className="flex gap-x-5 overflow-x-auto max-sm:justify-between max-sm:gap-x-3 max-sm:text-sm max-lg:order-last max-lg:w-full lg:flex-col lg:gap-1"
        >
          {LINKS.map(([to, label]) => (
            <NavLink
              key={to}
              to={to}
              end={to === '/'}
              className={({ isActive }) =>
                `py-1 whitespace-nowrap transition-colors ${isActive ? 'font-semibold text-ink' : 'text-quiet hover:text-ink'}`
              }
            >
              {label}
            </NavLink>
          ))}
        </nav>
        <button onClick={toggleTheme} className="text-left text-sm text-quiet hover:text-ink lg:mt-auto">
          {theme === 'dark' ? 'Light theme' : 'Dark theme'}
        </button>
      </header>
      <main id="main" className="min-w-0 px-5 py-9 lg:px-12 lg:py-12">
        <Outlet />
      </main>
    </div>
  )
}
