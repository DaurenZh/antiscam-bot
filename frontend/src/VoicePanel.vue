<script setup lang="ts">
import { ArrowLeft, AudioLines, Mic, PhoneOff, Square } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import ReviewPanel from './ReviewPanel.vue'
import { callClasses, clock, finishCall, getCall, languages, maxTurns } from './calls'
import type { CallDetail } from './calls'
import { maxRecordingSeconds, sendVoiceTurn, toSpeechWav } from './voice'

const { callId } = defineProps<{ callId: string }>()
const emit = defineEmits<{ close: []; updated: [call: CallDetail] }>()

const call = ref<CallDetail>()
const loading = ref(true)
const loadError = ref('')
const finishing = ref(false)

const heading = ref<HTMLElement>()
const audioPlayer = ref<HTMLAudioElement>()
const state = ref<'idle' | 'permission' | 'recording' | 'processing'>('idle')
const error = ref('')
const replyAudio = ref('')
const feedback = ref('')
const secondsLeft = ref(maxRecordingSeconds)
const timer = computed(() => `00:${String(secondsLeft.value).padStart(2, '0')}`)
const status = computed(() => {
  switch (state.value) {
    case 'permission': return 'Ожидаем доступ к микрофону…'
    case 'recording': return 'Микрофон включён. Говорите.'
    case 'processing': return 'Распознаём фразу и готовим ответ…'
    case 'idle': return feedback.value
  }
})

const lifetime = new AbortController()
let recorder: MediaRecorder | undefined
let stream: MediaStream | undefined
let stopTimer: number | undefined
let countdownTimer: number | undefined

function updateCall(detail: CallDetail) {
  call.value = detail
  emit('updated', detail)
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    updateCall(await getCall(callId, lifetime.signal))
  } catch (error_) {
    if (!lifetime.signal.aborted) {
      loadError.value = error_ instanceof Error ? error_.message : 'Не удалось открыть звонок.'
    }
  } finally {
    loading.value = false
  }
}

async function finish() {
  finishing.value = true
  error.value = ''
  audioPlayer.value?.pause()
  try {
    updateCall(await finishCall(callId))
    await nextTick()
    heading.value?.focus()
  } catch (error_) {
    error.value = error_ instanceof Error ? error_.message : 'Не удалось завершить звонок.'
  } finally {
    finishing.value = false
  }
}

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
  const current = call.value
  if (lifetime.signal.aborted || !current) {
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
    const result = await sendVoiceTurn(callId, current.turns.length, wav, lifetime.signal)
    updateCall({
      ...current,
      status: 'active',
      started_at: current.started_at ?? result.turn.caller_started_at,
      turns: [...current.turns, result.turn],
    })
    replyAudio.value = result.reply_audio_base64 ? `data:audio/wav;base64,${result.reply_audio_base64}` : ''
    feedback.value = replyAudio.value ? 'Реплики сохранены.' : 'Текст сохранён. Озвучивание ответа недоступно.'
    await nextTick()
    if (audioPlayer.value) {
      void audioPlayer.value.play().catch(() => {
        if (!lifetime.signal.aborted && state.value === 'idle' && replyAudio.value) {
          feedback.value = 'Реплики сохранены. Нажмите «Воспроизвести», чтобы услышать ответ.'
        }
      })
    }
  } catch (error_) {
    if (!lifetime.signal.aborted) {
      error.value = error_ instanceof Error ? error_.message : 'Не удалось обработать запись.'
      try {
        const latest = await getCall(callId, lifetime.signal)
        if (latest.turns.length > current.turns.length) {
          feedback.value = 'Последние реплики загружены из журнала.'
        }
        updateCall(latest)
      } catch {
        // The original error remains visible while the server is unreachable.
      }
    }
  } finally {
    state.value = 'idle'
  }
}

async function startRecording() {
  if (state.value !== 'idle' || !call.value || call.value.ended_at || finishing.value) {
    return
  }
  if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
    error.value = 'Этот браузер не может записать звук. Откройте приложение через HTTPS или localhost в современном браузере.'
    return
  }

  error.value = ''
  audioPlayer.value?.pause()
  replyAudio.value = ''
  feedback.value = ''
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
      if (recorder === recording) {
        recorder = undefined
      }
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
  void load()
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
    <button type="button" class="inline-action back-link" @click="emit('close')">
      <ArrowLeft :size="17" aria-hidden="true" /> К журналу
    </button>

    <div class="page-heading voice-heading">
      <h1 id="voice-title" ref="heading" tabindex="-1">{{ call?.ended_at ? 'Запись звонка' : 'Тестовый звонок' }}</h1>
      <dl v-if="call" class="call-details">
        <div><dt>Язык</dt><dd :lang="call.language">{{ languages[call.language] }}</dd></div>
        <div><dt>Предполагаемый класс</dt><dd>{{ callClasses[call.intended_class] }}</dd></div>
        <div><dt>Исследователь</dt><dd>{{ call.researcher }}</dd></div>
      </dl>
    </div>

    <p v-if="loading" role="status">Загружаем звонок…</p>
    <div v-else-if="loadError" class="journal-state journal-error">
      <p role="alert">{{ loadError }}</p>
      <button type="button" class="inline-action" @click="load">Загрузить снова</button>
    </div>
    <ReviewPanel v-else-if="call?.ended_at" :call="call" @updated="updateCall" />

    <div v-else-if="call" class="workbench active-call">
      <section class="journal transcript" aria-labelledby="transcript-title">
        <div class="journal-heading">
          <h2 id="transcript-title">Транскрипт</h2>
          <span v-if="call.turns.length" class="count">Реплик <strong>{{ call.turns.length * 2 }}</strong></span>
        </div>
        <div v-if="!call.turns.length" class="empty">
          <AudioLines :size="24" :stroke-width="1.65" aria-hidden="true" />
          <h3>Начните разговор</h3>
          <p>Запишите фразу. Ответ бота появится рядом с распознанным текстом.</p>
        </div>

        <dl v-else class="voice-transcript">
          <template v-for="turn in call.turns" :key="turn.id">
            <div>
              <dt>Звонящий <time :datetime="turn.caller_started_at">{{ clock.format(new Date(turn.caller_started_at)) }}</time></dt>
              <dd :lang="call.language">{{ turn.transcript }}</dd>
            </div>
            <div>
              <dt>Бот <time :datetime="turn.bot_started_at">{{ clock.format(new Date(turn.bot_started_at)) }}</time></dt>
              <dd :lang="call.language">{{ turn.reply }}</dd>
            </div>
          </template>
        </dl>
      </section>

      <section class="control-surface voice-control" aria-labelledby="microphone-title">
        <h2 id="microphone-title">Микрофон</h2>
        <div class="record-limit" :class="{ 'is-recording': state === 'recording' }">
          <span class="record-limit-value">{{ state === 'recording' ? timer : `00:${maxRecordingSeconds}` }}</span>
          <span class="record-limit-label">{{ state === 'recording' ? 'До конца записи' : 'На одну реплику' }}</span>
        </div>
        <p v-if="call.turns.length >= maxTurns" class="voice-instructions">Лимит реплик достигнут. Завершите звонок.</p>
        <p v-else-if="!call.turns.length && state === 'idle'" class="voice-instructions">
          Говорите на языке звонка и используйте вымышленные данные.
        </p>

        <button
          class="primary"
          :class="{ recording: state === 'recording' }"
          type="button"
          :disabled="state === 'permission' || state === 'processing' || finishing || call.turns.length >= maxTurns"
          @click="toggleRecording"
        >
          <Square v-if="state === 'recording'" :size="16" aria-hidden="true" />
          <Mic v-else :size="17" aria-hidden="true" />
          {{ state === 'recording' ? 'Остановить запись' : call.turns.length ? 'Записать следующую фразу' : 'Записать фразу' }}
        </button>
        <p class="form-message" role="status">{{ status }}</p>
        <p v-if="error" class="form-message error" role="alert">{{ error }}</p>
        <audio v-if="replyAudio" ref="audioPlayer" :src="replyAudio" class="reply-audio"
          aria-label="Последний голосовой ответ бота" controls></audio>
        <button
          v-if="call.turns.length"
          class="secondary finish-call"
          type="button"
          :disabled="state !== 'idle' || finishing"
          @click="finish"
        >
          <PhoneOff :size="16" aria-hidden="true" /> {{ finishing ? 'Завершаем…' : 'Завершить звонок' }}
        </button>
      </section>
    </div>
  </section>
</template>
