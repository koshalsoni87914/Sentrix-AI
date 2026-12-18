export type VoiceLanguage = 'off' | 'en' | 'hi' | 'both'

const VOICE_LANG_KEY = 'sentrix_voice_language'

export function getVoiceLanguage(): VoiceLanguage {
  try {
    const raw = localStorage.getItem(VOICE_LANG_KEY)
    if (raw === 'off' || raw === 'en' || raw === 'hi' || raw === 'both') {
      return raw
    }
    return 'both'
  } catch {
    return 'both'
  }
}

export function setVoiceLanguage(lang: VoiceLanguage): void {
  try {
    localStorage.setItem(VOICE_LANG_KEY, lang)
  } catch {
    // Ignore storage restriction errors
  }
  if (lang === 'off' && typeof window !== 'undefined' && 'speechSynthesis' in window) {
    window.speechSynthesis.cancel()
  }
}

function pickVoice(voices: SpeechSynthesisVoice[], langPrefix: string): SpeechSynthesisVoice | undefined {
  return (
    voices.find(
      (v) =>
        v.lang.toLowerCase().startsWith(langPrefix) &&
        /natural|neural|ava|neerja|swara|madhur|jenny|google/i.test(v.name),
    ) || voices.find((v) => v.lang.toLowerCase().startsWith(langPrefix))
  )
}

function enqueueSpeech(text: string, langPrefix: 'en' | 'hi'): void {
  const synth = window.speechSynthesis
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = langPrefix === 'hi' ? 'hi-IN' : 'en-IN'
  utterance.rate = langPrefix === 'hi' ? 0.95 : 0.98
  utterance.pitch = 1.0

  const voices = synth.getVoices()
  const match =
    pickVoice(voices, langPrefix === 'hi' ? 'hi' : 'en-in') ||
    pickVoice(voices, langPrefix === 'hi' ? 'hi' : 'en')
  if (match) {
    utterance.voice = match
  }
  synth.speak(utterance)
}

export interface BilingualPhrase {
  en: string
  hi: string
}

export function speakOperation(
  phrase: BilingualPhrase | string,
  priority: 'normal' | 'high' = 'normal',
): void {
  const lang = getVoiceLanguage()
  if (lang === 'off') return
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return

  try {
    if (priority === 'high') {
      window.speechSynthesis.cancel()
    }
    if (typeof phrase === 'string') {
      enqueueSpeech(phrase, lang === 'hi' ? 'hi' : 'en')
      return
    }

    if (lang === 'en' || lang === 'both') {
      enqueueSpeech(phrase.en, 'en')
    }
    if (lang === 'hi' || lang === 'both') {
      enqueueSpeech(phrase.hi, 'hi')
    }
  } catch {
    // Ignore speech synthesis errors in restricted contexts
  }
}
