/* « Son à la fin des chronos » (Paramètres): a discreet signal when a clock of a
   session reaches zero, made by the browser, without a sound file. */

import { useEffect, useRef } from 'react'

let on = false
let context: AudioContext | undefined

/** Follow the setting of the Paramètres. */
export function wantSound(wanted: boolean): void {
  on = wanted
}

/** Two soft notes, a fifth apart, unless the sound is off. */
export function chime(): void {
  if (!on) return
  try {
    context ??= new AudioContext()
    void context.resume() // a context made before a click starts suspended
    const start = context.currentTime
    for (const [k, frequency] of [880, 1320].entries()) {
      const at = start + k * 0.18
      const note = context.createOscillator()
      const volume = context.createGain()
      note.frequency.value = frequency
      volume.gain.setValueAtTime(0, at)
      volume.gain.linearRampToValueAtTime(0.12, at + 0.02)
      volume.gain.exponentialRampToValueAtTime(0.001, at + 0.7)
      note.connect(volume).connect(context.destination)
      note.start(at)
      note.stop(at + 0.75)
    }
  } catch {
    // Only a comfort: without sound, the clock shows its end all the same.
  }
}

/** Chime when a clock reaches zero, not when it is shown already at zero. */
export function useChime(ended: boolean): void {
  const before = useRef(ended)
  useEffect(() => {
    if (ended && !before.current) chime()
    before.current = ended
  }, [ended])
}
