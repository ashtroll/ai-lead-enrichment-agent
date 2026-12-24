import '@fontsource-variable/instrument-sans'
import '@fontsource-variable/newsreader/opsz.css'
import '@fontsource-variable/newsreader/opsz-italic.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import './index.css'
import { Activity } from './pages/Activity'
import { Companies } from './pages/Companies'
import { CompanyDossier } from './pages/CompanyDossier'
import { Exports } from './pages/Exports'
import { NewResearch } from './pages/NewResearch'
import { Overview } from './pages/Overview'
import { UsagePage } from './pages/UsagePage'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="new" element={<NewResearch />} />
          <Route path="jobs/:id" element={<Activity />} />
          <Route path="companies" element={<Companies />} />
          <Route path="companies/:id" element={<CompanyDossier />} />
          <Route path="usage" element={<UsagePage />} />
          <Route path="exports" element={<Exports />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </StrictMode>,
)
