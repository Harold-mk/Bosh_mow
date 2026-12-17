import './Switch.css'

type Props = { label: string; on: boolean; disabled?: boolean; onChange: (on: boolean) => void }

/** A setting on or off, after the switches of the Paramètres mockup. */
export function Switch({ label, on, disabled, onChange }: Props) {
  return (
    <button
      type="button"
      role="switch"
      className="switch"
      aria-checked={on}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!on)}
    >
      <span />
    </button>
  )
}
