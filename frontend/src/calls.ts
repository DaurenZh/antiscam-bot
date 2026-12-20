import { z } from 'zod'

export const languages = {
  kk: 'Қазақша',
  ru: 'Русский',
  en: 'English',
} as const

export const callClasses = {
  fraud: 'Мошенничество',
  legitimate: 'Обычный звонок',
  unclear: 'Неоднозначный',
} as const

export const statusLabels = {
  created: 'Создан',
  active: 'В разговоре',
  finished: 'На проверке',
  reviewed: 'Проверен',
} as const

export type Language = keyof typeof languages
export type CallClass = keyof typeof callClasses

export interface NewCall {
  id: string
  language: Language
  intended_class: CallClass
  researcher: string
}

const classSchema = z.enum(['fraud', 'legitimate', 'unclear'])
const callSchema = z.object({
  id: z.string(),
  language: z.enum(['kk', 'ru', 'en']),
  intended_class: classSchema,
  researcher: z.string(),
  status: z.enum(['created', 'active', 'finished', 'reviewed']),
  created_at: z.iso.datetime({ offset: true }),
  started_at: z.iso.datetime({ offset: true }).nullable(),
  ended_at: z.iso.datetime({ offset: true }).nullable(),
  confirmed_class: classSchema.nullable(),
  reviewer: z.string().nullable(),
  reviewed_at: z.iso.datetime({ offset: true }).nullable(),
  prediction: z.object({
    label: classSchema,
    model: z.string(),
    created_at: z.iso.datetime({ offset: true }),
  }).nullable(),
})

export const turnSchema = z.object({
  id: z.string(),
  position: z.number(),
  transcript: z.string(),
  reply: z.string(),
  caller_started_at: z.iso.datetime({ offset: true }),
  caller_ended_at: z.iso.datetime({ offset: true }),
  bot_started_at: z.iso.datetime({ offset: true }),
  bot_ended_at: z.iso.datetime({ offset: true }),
  corrected_transcript: z.string().nullable(),
  corrected_reply: z.string().nullable(),
})

const detailSchema = callSchema.extend({ turns: z.array(turnSchema) })
const sessionSchema = z.object({ signed_in: z.boolean() })

export type Call = z.infer<typeof callSchema>
export type Turn = z.infer<typeof turnSchema>
export type CallDetail = z.infer<typeof detailSchema>

export interface Review {
  confirmed_class: CallClass
  reviewer: string
  turns: Array<Pick<Turn, 'id' | 'transcript' | 'reply'>>
}

export const maxTurns = 30
export const clock = new Intl.DateTimeFormat('ru', {
  hour: '2-digit', minute: '2-digit', second: '2-digit',
})

const failures: Readonly<Record<string, string>> = {
  speech_not_configured: 'Голосовой сервис ещё не настроен. Проверьте настройки Azure Speech на сервере.',
  speech_unavailable: 'Голосовой сервис недоступен. Попробуйте записать фразу ещё раз.',
  no_speech: 'Речь не распознана. Попробуйте сказать короткую фразу на языке звонка.',
  invalid_audio: 'Не удалось прочитать запись. Попробуйте записать фразу ещё раз.',
  audio_too_long: 'Запись слишком длинная. Скажите фразу короче.',
  call_not_found: 'Звонок больше недоступен. Вернитесь в журнал.',
  call_changed: 'Разговор обновился на другом устройстве. Продолжите с последней реплики.',
  call_finished: 'Звонок уже завершён. Откройте транскрипт из журнала.',
  call_limit: 'Достигнут лимит реплик. Завершите звонок, чтобы проверить транскрипт.',
  call_empty: 'Запишите первую реплику перед завершением звонка.',
  call_reviewed: 'Звонок уже проверен. Откройте сохранённую запись из журнала.',
  invalid_review: 'Проверьте, что все реплики заполнены, и сохраните снова.',
  model_not_configured: 'Для оценки укажите ключ OpenAI на сервере.',
  model_unavailable: 'Не удалось получить оценку модели. Попробуйте ещё раз.',
  wrong_password: 'Пароль не подошёл. Проверьте его и повторите вход.',
}

export async function requestJson<T>(path: string, schema: z.ZodType<T>, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options).catch(() => {
    throw new Error('Не удалось связаться с сервером. Проверьте подключение и попробуйте ещё раз.')
  })
  if (response.status === 401 && path !== '/api/session') {
    window.dispatchEvent(new Event('antiscam:sign-in-required'))
  }
  if (!response.ok) {
    const data: unknown = await response.json().catch(() => null)
    const detail = typeof data === 'object' && data !== null && 'detail' in data && data.detail
    if (typeof detail === 'string' && Object.hasOwn(failures, detail)) {
      throw new Error(failures[detail])
    }
    throw new Error('Сервер не ответил. Проверьте подключение и попробуйте ещё раз.')
  }
  const parsed = schema.safeParse(await response.json())
  if (!parsed.success) {
    throw new Error('Сервер вернул данные в другом формате. Обновите страницу и попробуйте ещё раз.')
  }
  return parsed.data
}

const callsPath = '/api/calls'
export const callPath = (id: string) => `${callsPath}/${encodeURIComponent(id)}`

export const listCalls = () => requestJson(callsPath, z.array(callSchema))
export const getCall = (id: string, signal?: AbortSignal) => requestJson(callPath(id), detailSchema, { signal })

export function createCall(call: NewCall) {
  return requestJson(callsPath, callSchema, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(call),
  })
}

export function finishCall(id: string) {
  return requestJson(`${callPath(id)}/finish`, detailSchema, { method: 'PUT' })
}

export function saveReview(id: string, review: Review) {
  return requestJson(`${callPath(id)}/review`, detailSchema, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(review),
  })
}

export function assessCall(id: string) {
  return requestJson(`${callPath(id)}/assessment`, detailSchema, { method: 'POST' })
}

export const getSession = () => requestJson('/api/session', sessionSchema)

export function signIn(password: string) {
  return requestJson('/api/session', sessionSchema, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password }),
  })
}
