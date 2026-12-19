import { type ReactNode, useEffect, useState } from 'react'
import { Link } from 'react-router'
import {
  type AIState,
  backUp,
  type ClaudeState,
  type DataState,
  getAI,
  getData,
  getHealth,
  messageOf,
  saveSettings,
  type Settings,
} from '../../api.ts'
import { useSettings } from '../../components/Layout.tsx'
import { Notice } from '../../components/Notice.tsx'
import { PageHeader } from '../../components/PageHeader.tsx'
import { Segmented } from '../../components/Segmented.tsx'
import { Switch } from '../../components/Switch.tsx'
import { count } from '../../format.ts'
import { hour } from '../../planning.ts'
import { chime, wantSound } from '../../sound.ts'
import './SettingsScreen.css'

/** Who does what, as the app routes it (D6, D7, D9). */
const ROUTES: [string, string][] = [
  ['Corriger un QCM, une valeur ou une réponse courte', "L'app, sans IA"],
  ['Générer questions, exercices et évaluations', 'Claude'],
  ['Corriger une réponse ouverte en séance', "Claude, ou l'IA locale en relais"],
  ['Corriger une évaluation, juger une contestation', 'Claude'],
  ['Expliquer un passage du cours', "Claude, ou l'IA locale en relais"],
  ['Traduire en français', 'IA locale'],
]

/** What each switch does, as the mockup says it. */
const HELP = {
  code: 'Les noms de variables, les commentaires du code et les formules ne sont jamais traduits.',
  fullscreen:
    "Une séance, une notion ou une évaluation occupe tout l'écran : la barre latérale et les " +
    'autres fenêtres disparaissent.',
  sound: "Un signal discret quand un bloc, une pause ou le temps d'une évaluation se termine.",
}

/** Paramètres: the AIs as they are, the switches of the questions and of the
 *  sessions, the hours kept by the planning, the theme, the data folder and its
 *  backups, and the version. Each switch is saved as soon as it changes. */
export function SettingsScreen() {
  const { settings, onSettingsChange } = useSettings()
  const [ai, setAI] = useState<AIState>()
  const [data, setData] = useState<DataState>()
  const [version, setVersion] = useState<string>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()

  useEffect(() => {
    // Each part shows once read; the AIs and the data say so if they cannot be.
    getAI().then(setAI, (reason: unknown) => setError(messageOf(reason)))
    getData().then(setData, (reason: unknown) => setError(messageOf(reason)))
    getHealth().then((health) => setVersion(health.version), () => {})
  }, [])

  async function save(changes: Partial<Settings>) {
    setError(undefined)
    setSaving(true)
    try {
      onSettingsChange(await saveSettings({ ...settings, ...changes }))
      if ('translate' in changes) getAI().then(setAI, () => {}) // what waits changed
    } catch (reason) {
      setError(messageOf(reason))
    } finally {
      setSaving(false)
    }
  }

  /** The sound is heard as soon as it is switched on. */
  function switchSound(on: boolean) {
    wantSound(on)
    chime()
    void save({ sound: on })
  }

  const weekday = hour(settings.weekday_start)
  const evenings = `${weekday} en semaine, ${hour(settings.weekend_start)} le week-end`
  return (
    <>
      <PageHeader title="Paramètres" label="Paramètres" />
      {error && <Notice>{error}</Notice>}
      <div className="settings-columns">
        <div className="settings-column wide">
          <section className="card settings-section">
            <h2>Intelligence artificielle</h2>
            <p className="hint settings-intro">
              Les QCM se corrigent sans IA, instantanément. Claude, via ton forfait Pro, génère
              les questions et corrige les réponses ouvertes. L'IA locale traduit et prend le
              relais quand Claude ne répond pas.
            </p>
            {ai && (
              <>
                <LocalEngine state={ai.local} />
                <ClaudeEngine claude={ai.claude} waiting={ai.waiting_for_claude} />
              </>
            )}
            <div className="settings-routes">
              <span className="settings-row-label">Qui fait quoi</span>
              {ROUTES.map(([task, engine]) => (
                <span key={task} className="settings-route">
                  <span>{task}</span>
                  <strong>{engine}</strong>
                </span>
              ))}
            </div>
          </section>
          <section className="card settings-section">
            <h2>Questions et langue</h2>
            <SettingRow
              label="Traduire les questions en français"
              help={
                <>
                  Les questions sont générées en anglais. Activé : elles s'affichent en
                  français, l'anglais reste à un clic.
                  {settings.translate && ai && ai.translations_waiting > 0 && (
                    <>
                      {' '}
                      Encore {count(ai.translations_waiting, 'élément')} à traduire, en
                      arrière-plan.
                    </>
                  )}
                </>
              }
            >
              <Switch
                label="Traduire les questions en français"
                on={settings.translate}
                disabled={saving}
                onChange={(on) => void save({ translate: on })}
              />
            </SettingRow>
            <SettingRow
              label="Le code reste tel quel"
              help={HELP.code}
            />
          </section>
          <section className="card settings-section">
            <h2>Sessions et rappels</h2>
            <SettingRow
              label="Plein écran pendant les sessions"
              help={HELP.fullscreen}
            >
              <Switch
                label="Plein écran pendant les sessions"
                on={settings.fullscreen}
                disabled={saving}
                onChange={(on) => void save({ fullscreen: on })}
              />
            </SettingRow>
            <SettingRow
              label="Rappel à l'heure du plan"
              help={
                `Une notification de Windows au début de ta soirée, ${evenings}, sauf si la ` +
                'séance minimum est déjà faite.'
              }
            >
              <Switch
                label="Rappel à l'heure du plan"
                on={settings.reminder}
                disabled={saving}
                onChange={(on) => void save({ reminder: on })}
              />
            </SettingRow>
            <SettingRow
              label="Son à la fin des chronos"
              help={HELP.sound}
            >
              <Switch
                label="Son à la fin des chronos"
                on={settings.sound}
                disabled={saving}
                onChange={switchSound}
              />
            </SettingRow>
            <SettingRow label="Horaires et plan « si… alors… »" help={evenings}>
              <Link to="/planning" state={{ editing: true }} className="button ghost">
                Modifier dans le planning
              </Link>
            </SettingRow>
          </section>
        </div>
        <div className="settings-column">
          <section className="card settings-section roomy">
            <h2>Apparence</h2>
            <Segmented
              label="Thème"
              options={[
                { value: 'light', label: 'Clair' },
                { value: 'dark', label: 'Sombre · bientôt', disabled: true },
              ]}
              value="light"
              onChange={() => {}}
            />
            <p className="hint">Le mode sombre arrivera dans une prochaine version.</p>
          </section>
          {data && <DataSection data={data} onSaved={setData} />}
          <section className="card settings-section">
            <h2>À propos</h2>
            <span className="settings-about">Bosh mow{version && ` · version ${version}`}</span>
            <p className="hint">Application personnelle, locale et gratuite.</p>
          </section>
        </div>
      </div>
    </>
  )
}

type RowProps = { label: string; help: ReactNode; children?: ReactNode }

/** A setting: its name and what it does, then its switch or its link. */
function SettingRow({ label, help, children }: RowProps) {
  return (
    <div className="settings-row">
      <span className="settings-row-text">
        <span className="settings-row-label">{label}</span>
        <span className="hint">{help}</span>
      </span>
      {children}
    </div>
  )
}

type EngineProps = { name: string; meta: string; ok: boolean; status: string; detail?: string }

/** An AI, what it does, and its state: ready or not, with why. */
function Engine({ name, meta, ok, status, detail }: EngineProps) {
  return (
    <div className="settings-row">
      <span className="settings-row-text">
        <span className="settings-engine-name">{name}</span>
        <span className="hint">{meta}</span>
        {detail && <span className="hint">{detail}</span>}
      </span>
      <span className={ok ? 'settings-status ok' : 'settings-status'}>
        <span aria-hidden="true" />
        {status}
      </span>
    </div>
  )
}

/** Qwen as Ollama lists it, without running it. */
function LocalEngine({ state }: { state: AIState['local'] }) {
  const meta = 'Avec Ollama, sur ton ordinateur · traduction et relais de Claude'
  const name = 'IA locale · Qwen 3.5 4B'
  if (state === 'ready') return <Engine name={name} meta={meta} ok status="Prête" />
  if (state === 'missing') {
    return (
      <Engine
        name={name}
        meta={meta}
        ok={false}
        status="Modèle absent"
        detail="Ollama tourne sans le modèle : installe-le avec « ollama pull qwen3.5:4b »."
      />
    )
  }
  return (
    <Engine
      name={name}
      meta={meta}
      ok={false}
      status="Arrêtée"
      detail="Ollama n'est pas lancé : la traduction et le relais attendent qu'il le soit."
    />
  )
}

/** Claude as its last call tells: no call is spent to know it. */
function ClaudeEngine({ claude, waiting }: { claude: ClaudeState; waiting: number }) {
  const name = 'Claude · forfait Pro'
  const waits = waiting > 0 ? ` · ${count(waiting, 'tâche')} en attente` : ''
  const meta = `Via Claude Code, usage personnel${waits}`
  if (!claude.installed) {
    return (
      <Engine
        name={name}
        meta={meta}
        ok={false}
        status="Introuvable"
        detail="Claude Code n'est pas installé sur cet ordinateur, ou pas dans le PATH."
      />
    )
  }
  if (claude.last_call === null) {
    return <Engine name={name} meta={meta} ok status="Pas encore appelé" />
  }
  const when = moment(new Date(claude.last_call))
  if (claude.answered) {
    const detail = `Dernier appel ${when}.`
    return <Engine name={name} meta={meta} ok status="A répondu" detail={detail} />
  }
  return (
    <Engine
      name={name}
      meta={meta}
      ok={false}
      status="Injoignable"
      detail={`Dernier appel ${when} : ${claude.detail}`}
    />
  )
}

/** The data folder, its backups, and the folder opened in the file explorer. */
function DataSection({ data, onSaved }: { data: DataState; onSaved: (data: DataState) => void }) {
  const [saved, setSaved] = useState(false)
  const [saving, setSaving] = useState(false)
  const [problem, setProblem] = useState<string>()

  async function save() {
    setSaving(true)
    setProblem(undefined)
    try {
      onSaved(await backUp())
      setSaved(true)
    } catch (reason) {
      setProblem(messageOf(reason))
    } finally {
      setSaving(false)
    }
  }

  function open() {
    setProblem(undefined)
    const app = window.pywebview?.api
    if (!app) {
      setProblem(
        "Seule la fenêtre de Bosh mow sait ouvrir le dossier : ouvre-le depuis l'Explorateur.",
      )
      return
    }
    app.open_folder().catch(() => setProblem("Windows n'a pas pu ouvrir le dossier."))
  }

  const last = saved
    ? "Sauvegardé à l'instant."
    : data.last_backup
      ? `Dernière sauvegarde ${moment(new Date(data.last_backup))}.`
      : 'Pas encore de sauvegarde.'
  return (
    <section className="card settings-section roomy">
      <h2>Données</h2>
      <p className="settings-text">Tout reste sur ton ordinateur, dans un seul dossier.</p>
      <span className="mono settings-folder">{data.folder}</span>
      <p className="hint">
        {last} Une copie est faite chaque jour au démarrage ; les dix dernières sont gardées.
      </p>
      {problem && <Notice>{problem}</Notice>}
      <div className="actions">
        <button
          type="button"
          className="button secondary"
          disabled={saving}
          onClick={() => void save()}
        >
          Sauvegarder maintenant
        </button>
        <button type="button" className="button ghost" onClick={open}>
          Ouvrir le dossier
        </button>
      </div>
    </section>
  )
}

/** A moment as a sentence says it: "aujourd'hui à 9 h 12", "hier à 22 h", "le 3 décembre
 *  à 8 h 05". */
function moment(at: Date): string {
  const time = hour(at.getHours() * 60 + at.getMinutes())
  const day = (date: Date) => date.toDateString()
  const yesterday = new Date()
  yesterday.setDate(yesterday.getDate() - 1)
  if (day(at) === day(new Date())) return `aujourd'hui à ${time}`
  if (day(at) === day(yesterday)) return `hier à ${time}`
  const date = new Intl.DateTimeFormat('fr-FR', { day: 'numeric', month: 'long' }).format(at)
  return `le ${date} à ${time}`
}
