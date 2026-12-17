import { useEffect, useState } from 'react'
import { Outlet, useLocation, useOutletContext } from 'react-router'
import { getToday, saveSettings, type Settings, type Today } from '../api.ts'
import { isoDay } from '../format.ts'
import { eveningStart } from '../planning.ts'
import { PlanReminder } from './PlanReminder.tsx'
import { Sidebar } from './Sidebar.tsx'

type Props = { settings: Settings; onSettingsChange: (settings: Settings) => void }

/** The settings, for the screens that show or change them, such as Planning. */
export function useSettings(): Props {
  return useOutletContext<Props>()
}

/** The frame of every screen but Bienvenue: the sidebar, then the page, under the
 *  reminder of the plan once the evening has started. */
export function Layout({ settings, onSettingsChange }: Props) {
  const { pathname } = useLocation()
  const [day, setDay] = useState<Today>()
  const [now, setNow] = useState(() => new Date())
  const [closedOn, setClosedOn] = useState<string>()

  // The day is read again on each screen: a session may have just ended.
  useEffect(() => {
    // Only a card and a reminder: if the day cannot be read, neither is shown.
    getToday().then(setDay, () => {})
  }, [pathname])

  // The clock of the reminder: the evening starts while the app is open.
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 60_000)
    return () => clearInterval(timer)
  }, [])

  const today = isoDay(now)
  const started = now.getHours() * 60 + now.getMinutes() >= eveningStart(settings, today)
  const remind =
    settings.reminder && day !== undefined && !day.minimum_done && started && closedOn !== today

  function toggleSidebar() {
    const changed = { ...settings, sidebar_collapsed: !settings.sidebar_collapsed }
    onSettingsChange(changed)
    // Only a preference: if it cannot be saved, the sidebar changes all the same.
    saveSettings(changed).catch(() => {})
  }

  return (
    <div className="app">
      <Sidebar collapsed={settings.sidebar_collapsed} onToggle={toggleSidebar} minutes={day?.minutes} />
      <main className="page">
        {remind && <PlanReminder settings={settings} onClose={() => setClosedOn(today)} />}
        <Outlet context={{ settings, onSettingsChange } satisfies Props} />
      </main>
    </div>
  )
}
