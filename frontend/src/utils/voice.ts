const VOICE_ENABLED_KEY = 'sentrix_voice_narrator_enabled'

export function isVoiceNarratorEnabled(): boolean {
  try {
    const raw = localStorage.getItem(VOICE_ENABLED_KEY)
    return raw === null ? true : raw === 'true'
  } catch {
    return true
  }
}

export function setVoiceNarratorEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(VOICE_ENABLED_KEY, String(enabled))
  } catch {
    // Ignore storage restriction errors
  }
  if (!enabled && typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
}

export function speakOperation(text: string, priority: 'normal' | 'high' = 'normal'): void {
  if (!isVoiceNarratorEnabled()) return
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return

  try {
    const synth = window.speechSynthesis
    if (priority === 'high') {
      synth.cancel()
    }
    const utterance = new SpeechSynthesisUtterance(text)
    utterance.rate = 1.02
    utterance.pitch = 1.0

    const voices = synth.getVoices()
    const preferred =
      voices.find((v) => /natural|neural|aria|guy|zira|david/i.test(v.name) && v.lang.startsWith('en')) ||
      voices.find((v) => v.lang.startsWith('en'))
    if (preferred) {
      utterance.voice = preferred
    }
    synth.speak(utterance)
  } catch {
    // Ignore speech synthesis errors in headless/restricted browsers
  }
}
