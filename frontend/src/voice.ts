const sampleRate = 16_000
export const maxRecordingSeconds = 12

function writeWavTag(view: DataView, offset: number, tag: string) {
  for (let index = 0; index < tag.length; index++) {
    view.setUint8(offset + index, tag.charCodeAt(index))
  }
}

export async function toSpeechWav(recording: Blob) {
  if (!recording.size) {
    throw new Error('Empty recording')
  }
  const context = new OfflineAudioContext(1, 1, sampleRate)
  const decoded = await context.decodeAudioData(await recording.arrayBuffer())
  const frameCount = Math.min(decoded.length, sampleRate * maxRecordingSeconds)
  const sampleBytes = frameCount * 2
  const wav = new ArrayBuffer(44 + sampleBytes)
  const view = new DataView(wav)

  writeWavTag(view, 0, 'RIFF')
  view.setUint32(4, 36 + sampleBytes, true)
  writeWavTag(view, 8, 'WAVE')
  writeWavTag(view, 12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeWavTag(view, 36, 'data')
  view.setUint32(40, sampleBytes, true)

  const channels = Array.from({ length: decoded.numberOfChannels }, (_, index) => decoded.getChannelData(index))
  for (let index = 0; index < frameCount; index++) {
    const mixed = channels.reduce((sum, samples) => sum + samples[index], 0) / channels.length
    const bounded = Math.max(-1, Math.min(1, mixed))
    view.setInt16(44 + index * 2, Math.round(bounded * (bounded < 0 ? 32_768 : 32_767)), true)
  }
  return new Blob([wav], { type: 'audio/wav' })
}

export interface VoiceTurn {
  transcript: string
  reply: string
  reply_audio_base64: string
}

function isVoiceTurn(value: unknown): value is VoiceTurn {
  return typeof value === 'object' && value !== null &&
    'transcript' in value && typeof value.transcript === 'string' &&
    'reply' in value && typeof value.reply === 'string' &&
    'reply_audio_base64' in value && typeof value.reply_audio_base64 === 'string'
}

const failureMessages: Readonly<Record<string, string>> = {
  speech_not_configured: 'Голосовой сервис ещё не настроен. Проверьте настройки Azure Speech на сервере.',
  no_speech: 'Речь не распознана. Попробуйте сказать короткую фразу на языке звонка.',
  invalid_audio: 'Не удалось прочитать запись. Попробуйте записать фразу ещё раз.',
  audio_too_long: 'Запись слишком длинная. Скажите фразу короче.',
  call_not_found: 'Звонок больше недоступен. Вернитесь в журнал и выберите запись.',
}

export async function sendVoiceTurn(callId: string, wav: Blob, signal: AbortSignal): Promise<VoiceTurn> {
  const response = await fetch(`/api/calls/${encodeURIComponent(callId)}/voice-turn`, {
    method: 'POST',
    headers: { 'Content-Type': 'audio/wav' },
    body: wav,
    signal,
  }).catch(() => {
    throw new Error('Не удалось связаться с сервером. Проверьте подключение и повторите запись.')
  })

  const data: unknown = await response.json().catch(() => null)
  if (
    !response.ok &&
    typeof data === 'object' && data !== null && 'detail' in data && typeof data.detail === 'string' &&
    Object.hasOwn(failureMessages, data.detail)
  ) {
    throw new Error(failureMessages[data.detail])
  }
  if (!response.ok || !isVoiceTurn(data)) {
    throw new Error('Голосовой сервис не ответил. Попробуйте записать фразу ещё раз.')
  }
  return data
}
