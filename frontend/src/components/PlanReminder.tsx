import { Link } from 'react-router'
import type { Settings } from '../api.ts'
import { Icon } from './Icon.tsx'
import './PlanReminder.css'

type Props = { settings: Settings; onClose: () => void }

/** The reminder of the plan while the app is open, in place of the notification of
 *  Windows (R25). */
export function PlanReminder({ settings, onClose }: Props) {
  return (
    <section className="card plan-reminder" role="status" aria-labelledby="plan-reminder-title">
      <span className="plan-reminder-text">
        <h2 id="plan-reminder-title">C'est l'heure de ton plan</h2>
        <span>
          Si {settings.plan_if}, alors {settings.plan_then}.
        </span>
      </span>
      <Link to="/session" className="button primary">
        <Icon name="session" size={16} />
        Commencer la session
      </Link>
      <button type="button" className="icon-button" aria-label="Fermer le rappel" onClick={onClose}>
        <Icon name="close" size={16} />
      </button>
    </section>
  )
}
