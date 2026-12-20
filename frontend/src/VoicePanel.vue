<script setup lang="ts">
import { ArrowLeft, AudioLines, Mic, Square } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { callClasses, languages } from './calls'
import type { Call } from './calls'
import { maxRecordingSeconds, sendVoiceTurn, toSpeechWav } from './voice'
import type { VoiceTurn } from './voice'

const { call } = defineProps<{ call: Call }>()
defineEmits<{ close: [] }>()

const heading = ref<HTMLElement>()
const audioPlayer = ref<HTMLAudioElement>()
const state = ref<'idle' | 'permission' | 'recording' | 'processing'>('idle')
const error = ref('')
const result = ref<VoiceTurn>()
const secondsLeft = ref(maxRecordingSeconds)
const timer = computed(() => `00:${String(secondsLeft.value).padStart(2, '0')}`)
const replyAudio = computed(() => result.value ? `data:audio/wav;base64,${result.value.reply_audio_base64}` : undefined)
const status = computed(() => {
  switch (state.value) {
    case 'permission': return 'Ожидаем доступ к микрофону…'
    case 'recording': return 'Микрофон включён. Говорите.'
    case 'processing': return 'Распознаём фразу и готовим ответ…'
    case 'idle': return result.value ? 'Голосовой ответ готов.' : ''
  }
})

const lifetime = new AbortController()
let recorder: MediaRecorder | undefined
let stream: MediaStream | undefined
let stopTimer: number | undefined
let countdownTimer: number | undefined

function releaseMicrophone() {
  window.clearTimeout(stopTimer)
  window.clearInterval(countdownTimer)
  stream?.getTracks().forEach((track) => track.stop())
  stream = undefined
}

function stopRecording() {
  if (recorder?.state === 'recording') {
    state.value = 'processing'
    recorder.stop()
    releaseMicrophone()
  }
}

async function processRecording(recording: Blob) {
  if (lifetime.signal.aborted) {
    return
  }
  releaseMicrophone()
  state.value = 'processing'
  try {
    let wav: Blob
    try {
      wav = await toSpeechWav(recording)
    } catch {
      throw new Error('Не удалось прочитать запись. Попробуйте записать фразу ещё раз.')
    }
    result.value = await sendVoiceTurn(call.id, wav, lifetime.signal)
  } catch (error_) {
    if (!lifetime.signal.aborted) {
      error.value = error_ instanceof Error ? error_.message : 'Не удалось обработать запись.'
    }
  } finally {
    state.value = 'idle'
  }
}

async function startRecording() {
  if (state.value !== 'idle') {
    return
  }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    error.value = 'Этот браузер не может записать звук. Откройте приложение через HTTPS или localhost в современном браузере.'
    return
  }

  error.value = ''
  audioPlayer.value?.pause()
  result.value = undefined
  state.value = 'permission'
  try {
    const microphone = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true } })
    if (lifetime.signal.aborted) {
      microphone.getTracks().forEach((track) => track.stop())
      return
    }

    stream = microphone
    const recording = new MediaRecorder(microphone)
    const chunks: Array<Blob> = []
    let failed = false
    recording.addEventListener('dataavailable', (event) => {
      if (event.data.size) {
        chunks.push(event.data)
      }
    })
    recording.addEventListener('stop', () => {
      recorder = undefined
      if (!failed) {
        void processRecording(new Blob(chunks, { type: recording.mimeType }))
      }
    }, { once: true })
    recording.addEventListener('error', () => {
      failed = true
      releaseMicrophone()
      state.value = 'idle'
      error.value = 'Запись прервалась. Проверьте микрофон и попробуйте ещё раз.'
    }, { once: true })
    recording.start()
    recorder = recording
    secondsLeft.value = maxRecordingSeconds
    state.value = 'recording'
    const deadline = performance.now() + maxRecordingSeconds * 1000
    countdownTimer = window.setInterval(() => {
      secondsLeft.value = Math.max(0, Math.ceil((deadline - performance.now()) / 1000))
    }, 200)
    stopTimer = window.setTimeout(stopRecording, maxRecordingSeconds * 1000)
  } catch {
    releaseMicrophone()
    state.value = 'idle'
    error.value = 'Микрофон недоступен. Проверьте разрешение в браузере и подключение микрофона.'
  }
}

function toggleRecording() {
  if (state.value === 'recording') {
    stopRecording()
  } else {
    void startRecording()
  }
}

onMounted(() => {
  heading.value?.focus({ preventScroll: true })
  heading.value?.scrollIntoView({ block: 'nearest' })
})

onBeforeUnmount(() => {
  lifetime.abort()
  audioPlayer.value?.pause()
  stopRecording()
  releaseMicrophone()
})
</script>

<template>
  <section aria-labelledby="voice-title">
    <button type="button" class="inline-action back-link" @click="$emit('close')">
      <ArrowLeft :size="17" aria-hidden="true" /> К журналу
    </button>

    <div class="page-heading voice-heading">
      <h1 id="voice-title" ref="heading" tabindex="-1">Голосовой тест</h1>
      <dl class="call-details">
        <div><dt>Язык</dt><dd :lang="call.language">{{ languages[call.language] }}</dd></div>
        <div><dt>Класс</dt><dd>{{ callClasses[call.intended_class] }}</dd></div>
        <div><dt>Исследователь</dt><dd>{{ call.researcher }}</dd></div>
      </dl>
    </div>

    <div class="workbench">
      <section class="journal transcript" aria-labelledby="transcript-title" :aria-busy="state === 'processing'">
        <div class="journal-heading"><h2 id="transcript-title">Транскрипт</h2></div>
        <div v-if="!result" class="empty">
          <AudioLines :size="24" :stroke-width="1.65" aria-hidden="true" />
          <h3>{{ state === 'processing' ? 'Готовим транскрипт' : 'Здесь появятся реплики' }}</h3>
          <p v-if="state !== 'processing'">Запишите фразу, чтобы увидеть текст и ответ бота.</p>
        </div>

        <dl v-else class="voice-transcript">
          <div>
            <dt>Звонящий</dt>
            <dd :lang="call.language">{{ result.transcript }}</dd>
          </div>
          <div>
            <dt>Бот</dt>
            <dd>
              <span :lang="call.language">{{ result.reply }}</span>
              <audio
                v-if="replyAudio"
                ref="audioPlayer"
                :src="replyAudio"
                class="reply-audio"
                aria-label="Голосовой ответ бота"
                controls
                autoplay
              ></audio>
            </dd>
          </div>
        </dl>
      </section>

      <section class="control-surface voice-control" aria-labelledby="microphone-title">
        <h2 id="microphone-title">Микрофон</h2>
        <div class="record-limit" :class="{ 'is-recording': state === 'recording' }">
          <span class="record-limit-value">{{ state === 'recording' ? timer : `00:${maxRecordingSeconds}` }}</span>
          <span class="record-limit-label">{{ state === 'recording' ? 'До конца записи' : 'Лимит записи' }}</span>
        </div>
        <p v-if="state === 'idle' && !result" class="voice-instructions">
          Произнесите одну короткую фразу на языке звонка.
        </p>

        <button
          class="primary"
          :class="{ recording: state === 'recording' }"
          type="button"
          :disabled="state === 'permission' || state === 'processing'"
          @click="toggleRecording"
        >
          <Square v-if="state === 'recording'" :size="16" aria-hidden="true" />
          <Mic v-else :size="17" aria-hidden="true" />
          {{ state === 'recording' ? 'Остановить запись' : result ? 'Записать ещё раз' : 'Записать фразу' }}
        </button>
        <p class="form-message" role="status">{{ status }}</p>
        <p v-if="error" class="form-message error" role="alert">{{ error }}</p>
      </section>
    </div>
  </section>
</template>
