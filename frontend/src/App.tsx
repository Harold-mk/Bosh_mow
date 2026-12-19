import { type ReactNode, useEffect, useState } from 'react'
import { HashRouter, Navigate, Route, Routes } from 'react-router'
import { getSettings, messageOf, type Settings } from './api.ts'
import { Layout } from './components/Layout.tsx'
import { Notice } from './components/Notice.tsx'
import { wantFullscreen } from './fullscreen.ts'
import { ChapterScreen } from './screens/chapter/ChapterScreen.tsx'
import { EvaluationsScreen } from './screens/evaluations/EvaluationsScreen.tsx'
import { ExamScreen } from './screens/exam/ExamScreen.tsx'
import { HomeScreen } from './screens/home/HomeScreen.tsx'
import { NewSubjectScreen } from './screens/new-subject/NewSubjectScreen.tsx'
import { NotionScreen } from './screens/notion/NotionScreen.tsx'
import { PlanningScreen } from './screens/planning/PlanningScreen.tsx'
import { ReaderScreen } from './screens/reader/ReaderScreen.tsx'
import { ResultScreen } from './screens/result/ResultScreen.tsx'
import { SessionScreen } from './screens/session/SessionScreen.tsx'
import { SettingsScreen } from './screens/settings/SettingsScreen.tsx'
import { StatsScreen } from './screens/stats/StatsScreen.tsx'
import { SubjectScreen } from './screens/subject/SubjectScreen.tsx'
import { SubjectsScreen } from './screens/subjects/SubjectsScreen.tsx'
import { WelcomeScreen } from './screens/welcome/WelcomeScreen.tsx'
import { wantSound } from './sound.ts'

/** The settings are read once, at start: without them, the first launch is not done. */
type Start =
  | { kind: 'loading' }
  | { kind: 'ready'; settings: Settings | null }
  | { kind: 'error'; message: string }

/** The screens and their addresses. Bienvenue comes first, until the settings exist. */
export function App() {
  const [start, setStart] = useState<Start>({ kind: 'loading' })

  useEffect(() => {
    getSettings().then(
      (settings) => setStart({ kind: 'ready', settings }),
      (reason: unknown) => setStart({ kind: 'error', message: messageOf(reason) }),
    )
  }, [])

  // The full screen and the sound of the sessions follow the Paramètres.
  const chosen = start.kind === 'ready' ? start.settings : null
  useEffect(() => {
    wantFullscreen(chosen?.fullscreen ?? true)
    wantSound(chosen?.sound ?? false)
  }, [chosen])

  if (start.kind === 'loading') return null
  if (start.kind === 'error') {
    return (
      <div className="app">
        <Notice>{start.message}</Notice>
      </div>
    )
  }
  const { settings } = start
  const setSettings = (changed: Settings) => setStart({ kind: 'ready', settings: changed })
  // Without settings, the first launch is not done: every screen leads to Bienvenue.
  const guarded = (screen: ReactNode) => (settings ? screen : <Navigate to="/bienvenue" replace />)

  return (
    <HashRouter>
      <Routes>
        {/* Only reached without settings: Bienvenue itself leads on to the first subject. */}
        <Route path="/bienvenue" element={<WelcomeScreen onDone={setSettings} />} />
        {/* A session takes the whole window, without the sidebar (R16). */}
        <Route path="/session" element={guarded(<SessionScreen />)} />
        <Route path="/notion" element={guarded(<NotionScreen />)} />
        <Route path="/notion/:notionId" element={guarded(<NotionScreen />)} />
        {/* An evaluation too: timed, without the course nor the assistant (R21). */}
        <Route path="/evaluations/:evaluationId" element={guarded(<ExamScreen />)} />
        <Route path="/evaluations/:evaluationId/resultat" element={guarded(<ResultScreen />)} />
        <Route
          element={
            settings ? (
              <Layout settings={settings} onSettingsChange={setSettings} />
            ) : (
              <Navigate to="/bienvenue" replace />
            )
          }
        >
          <Route path="/accueil" element={<HomeScreen />} />
          <Route path="/matieres" element={<SubjectsScreen />} />
          <Route path="/matieres/nouvelle" element={<NewSubjectScreen />} />
          <Route path="/matieres/:subjectId" element={<SubjectScreen />} />
          <Route path="/matieres/:subjectId/chapitres/:number" element={<ChapterScreen />} />
          <Route path="/lecteur/:resourceId" element={<ReaderScreen />} />
          <Route path="/evaluations" element={<EvaluationsScreen />} />
          <Route path="/planning" element={<PlanningScreen />} />
          <Route path="/statistiques" element={<StatsScreen />} />
          <Route path="/parametres" element={<SettingsScreen />} />
        </Route>
        <Route path="*" element={<Navigate to="/accueil" replace />} />
      </Routes>
    </HashRouter>
  )
}
