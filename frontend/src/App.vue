<script setup lang="ts">
import { ArrowRight, AudioLines, CircleAlert, List, Plus, RotateCw } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import VoicePanel from './VoicePanel.vue'
import { callClasses, createCall, getSession, languages, listCalls, signIn, statusLabels } from './calls'
import type { Call, CallClass, Language, NewCall } from './calls'

const language = ref<Language>('ru')
const intendedClass = ref<CallClass>()
const researcher = ref('')
const calls = ref<Array<Call>>([])
const selectedCall = ref<Call>()
const signedIn = ref<boolean>()
const password = ref('')
const sessionError = ref('')
const signingIn = ref(false)
const reviewedCount = computed(() => calls.value.filter((call) => call.status === 'reviewed').length)
const journalHeading = ref<HTMLElement>()
const loading = ref(true)
const saving = ref(false)
const listError = ref(false)
const formError = ref('')
const lastSavedId = ref('')
const announcement = ref('')
let pendingCall: NewCall | undefined

const date = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', year: 'numeric' })
const time = new Intl.DateTimeFormat('ru', { hour: '2-digit', minute: '2-digit' })
const actionLabels = {
  created: 'Начать разговор',
  active: 'Продолжить',
  finished: 'Проверить',
  reviewed: 'Открыть запись',
}

function updateCall(call: Call) {
  calls.value = calls.value.map((entry) => entry.id === call.id ? call : entry)
}

function needSignIn() {
  signedIn.value = false
  calls.value = []
  selectedCall.value = undefined
}

async function loadSession() {
  sessionError.value = ''
  try {
    const session = await getSession()
    signedIn.value = session.signed_in
    if (session.signed_in) {
      await load()
    }
  } catch {
    sessionError.value = 'Не удалось подключиться к приложению.'
  }
}

async function enter() {
  signingIn.value = true
  sessionError.value = ''
  try {
    const session = await signIn(password.value)
    password.value = ''
    signedIn.value = session.signed_in
    await load()
    await nextTick()
    journalHeading.value?.focus()
  } catch (error) {
    sessionError.value = error instanceof Error ? error.message : 'Не удалось войти.'
  } finally {
    signingIn.value = false
  }
}

async function load() {
  loading.value = true
  listError.value = false
  try {
    calls.value = await listCalls()
  } catch {
    listError.value = true
  } finally {
    loading.value = false
  }
}

async function submit() {
  if (saving.value || loading.value || !intendedClass.value) {
    return
  }
  const name = researcher.value.trim()
  if (!name) {
    formError.value = 'Введите короткое имя исследователя.'
    document.getElementById('researcher')?.focus()
    return
  }
  const payload = { language: language.value, intended_class: intendedClass.value, researcher: name }
  if (
    !pendingCall ||
    pendingCall.language !== payload.language ||
    pendingCall.intended_class !== payload.intended_class ||
    pendingCall.researcher !== payload.researcher
  ) {
    pendingCall = { id: crypto.randomUUID(), ...payload }
  }

  formError.value = ''
  announcement.value = ''
  saving.value = true
  try {
    const call = await createCall(pendingCall)
    calls.value = [call, ...calls.value.filter((existing) => existing.id !== call.id)]
    lastSavedId.value = call.id
    announcement.value = 'Звонок добавлен в журнал.'
    pendingCall = undefined
  } catch {
    formError.value = 'Не удалось сохранить звонок. Попробуйте ещё раз.'
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  window.addEventListener('antiscam:sign-in-required', needSignIn)
  void loadSession()
})
onBeforeUnmount(() => window.removeEventListener('antiscam:sign-in-required', needSignIn))

async function closeVoicePanel() {
  const callId = selectedCall.value?.id
  selectedCall.value = undefined
  await nextTick()
  const trigger = callId ? document.getElementById(`voice-${callId}`) : null
  const focusTarget = trigger ?? journalHeading.value
  focusTarget?.focus()
}
</script>

<template>
  <header class="topbar">
    <div class="shell topbar-inner">
      <div class="wordmark">
        <span class="brand-mark"><AudioLines :size="21" :stroke-width="1.75" aria-hidden="true" /></span>
        <span>Antiscam Bot</span>
      </div>
      <span class="workspace">Учебная симуляция</span>
    </div>
  </header>

  <main class="shell main">
    <div v-if="signedIn === undefined" class="journal-state">
      <template v-if="sessionError">
        <p role="alert">{{ sessionError }}</p>
        <button type="button" class="inline-action" @click="loadSession">Подключиться снова</button>
      </template>
      <p v-else role="status">Подключаемся к приложению…</p>
    </div>
    <section v-else-if="!signedIn" class="control-surface sign-in" aria-labelledby="sign-in-title">
      <h1 id="sign-in-title">Вход в журнал</h1>
      <form @submit.prevent="enter">
        <div class="field">
          <label for="workspace-password">Общий пароль команды</label>
          <input id="workspace-password" v-model="password" class="text-input"
            type="password" autocomplete="current-password" maxlength="512" required />
        </div>
        <button class="primary" type="submit" :disabled="signingIn">{{ signingIn ? 'Входим…' : 'Войти' }}</button>
        <p v-if="sessionError" class="form-message error" role="alert">{{ sessionError }}</p>
      </form>
    </section>
    <VoicePanel
      v-else-if="selectedCall"
      :key="selectedCall.id"
      :call-id="selectedCall.id"
      @updated="updateCall"
      @close="closeVoicePanel"
    />
    <template v-else>
      <div class="page-heading">
        <div>
          <h1>Тестовые звонки</h1>
          <p>Проводите разговоры на трёх языках и проверяйте транскрипты.</p>
        </div>
        <a class="inline-action jump-new" href="#new-call-title">
          <Plus :size="17" aria-hidden="true" /> Новый звонок
        </a>
      </div>

      <div class="workbench">
        <section class="journal" aria-labelledby="journal-title" :aria-busy="loading">
          <div class="journal-heading">
            <h2 id="journal-title" ref="journalHeading" tabindex="-1">Журнал</h2>
            <span v-if="!loading && !listError" class="count">
              Записей <strong>{{ calls.length }}</strong>
            </span>
          </div>

          <div v-if="loading" class="journal-state">
            <p role="status">Загружаем журнал…</p>
            <div class="skeleton" aria-hidden="true"><span></span><span></span><span></span></div>
          </div>

          <div v-if="listError" class="journal-state journal-error">
            <p role="alert"><CircleAlert :size="17" aria-hidden="true" /> Не удалось загрузить звонки.</p>
            <button type="button" class="inline-action" :disabled="saving" @click="load">
              <RotateCw :size="15" aria-hidden="true" /> Загрузить снова
            </button>
          </div>

          <div v-if="!loading && !listError && !calls.length" class="empty">
            <List :size="22" :stroke-width="1.65" aria-hidden="true" />
            <h3>Пока нет звонков</h3>
            <p>Создайте звонок, чтобы начать разговор.</p>
          </div>

          <div v-if="calls.length">
            <div class="record-grid table-head" aria-hidden="true">
              <span>Дата и время</span>
              <span>Язык</span>
              <span>Предполагаемый класс</span>
              <span>Исследователь</span>
              <span>Статус</span>
            </div>
            <ul class="records" role="list" aria-label="Сохранённые звонки">
              <li
                v-for="call in calls"
                :key="call.id"
                class="record-grid call-row"
                :class="{ 'recently-added': lastSavedId === call.id }"
              >
                <time :datetime="call.created_at" class="record-time">
                  {{ date.format(new Date(call.created_at)) }}
                  <span>{{ time.format(new Date(call.created_at)) }}</span>
                </time>
                <div>
                  <span class="mobile-label">Язык</span>
                  <span :lang="call.language">{{ languages[call.language] }}</span>
                </div>
                <div>
                  <span class="mobile-label">Предполагаемый класс</span>
                  {{ callClasses[call.intended_class] }}
                </div>
                <div>
                  <span class="mobile-label">Исследователь</span>
                  {{ call.researcher }}
                </div>
                <div class="record-status">
                  <span class="mobile-label">Статус</span>
                  <span class="record-state">{{ statusLabels[call.status] }}</span>
                  <button
                    :id="`voice-${call.id}`"
                    type="button"
                    class="inline-action voice-link"
                    :aria-label="`${actionLabels[call.status]} · ${call.researcher}, ${languages[call.language]}, ${date.format(new Date(call.created_at))}, ${time.format(new Date(call.created_at))}`"
                    @click="selectedCall = call"
                  >
                    {{ actionLabels[call.status] }} <ArrowRight :size="14" aria-hidden="true" />
                  </button>
                </div>
              </li>
            </ul>
          </div>
          <div v-if="reviewedCount" class="journal-export">
            <p>Экспорт проверенных звонков</p>
            <a class="inline-action" href="/api/calls/export/jsonl" download>JSONL</a>
            <a class="inline-action" href="/api/calls/export/csv" download>CSV</a>
          </div>
        </section>

        <section class="new-call control-surface" aria-labelledby="new-call-title">
          <h2 id="new-call-title" tabindex="-1">Новый звонок</h2>
          <form @submit.prevent="submit">
            <fieldset :disabled="saving" class="form-fields">
              <fieldset class="field">
                <legend>Язык разговора</legend>
                <div class="languages">
                  <label v-for="(label, value) in languages" :key="value" class="language-option">
                    <input v-model="language" type="radio" name="language" :value="value" />
                    <span :lang="value">{{ label }}</span>
                  </label>
                </div>
              </fieldset>

              <fieldset class="field">
                <legend>Предполагаемый класс</legend>
                <div class="classes">
                  <label v-for="(label, value) in callClasses" :key="value" class="class-option">
                    <input
                      v-model="intendedClass"
                      type="radio"
                      name="intended-class"
                      :value="value"
                      required
                    />
                    {{ label }}
                  </label>
                </div>
              </fieldset>

              <div class="field">
                <label for="researcher">Исследователь</label>
                <input
                  id="researcher"
                  v-model="researcher"
                  class="text-input"
                  type="text"
                  autocomplete="off"
                  placeholder="Короткое имя или инициалы"
                  maxlength="60"
                  required
                  @input="formError = ''"
                />
              </div>
            </fieldset>

            <button class="primary" type="submit" :disabled="loading || saving">
              <Plus v-if="!saving" :size="18" aria-hidden="true" />
              {{ saving ? 'Сохраняем…' : 'Создать звонок' }}
            </button>
            <p v-if="formError" class="form-message error" role="alert">{{ formError }}</p>
            <p class="form-message" role="status">{{ announcement }}</p>
          </form>
        </section>
      </div>
    </template>
  </main>
</template>
