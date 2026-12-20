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

export type Language = keyof typeof languages
export type CallClass = keyof typeof callClasses

export interface NewCall {
  id: string
  language: Language
  intended_class: CallClass
  researcher: string
}

export interface Call extends NewCall {
  status: 'created'
  created_at: string
}

function isCall(value: unknown): value is Call {
  return typeof value === 'object' && value !== null &&
    'id' in value && typeof value.id === 'string' &&
    'language' in value && typeof value.language === 'string' && Object.hasOwn(languages, value.language) &&
    'intended_class' in value && typeof value.intended_class === 'string' && Object.hasOwn(callClasses, value.intended_class) &&
    'researcher' in value && typeof value.researcher === 'string' &&
    'status' in value && value.status === 'created' &&
    'created_at' in value && typeof value.created_at === 'string' && Number.isFinite(Date.parse(value.created_at))
}

function parseCall(data: unknown): Call {
  if (!isCall(data)) {
    throw new Error('Invalid call')
  }
  return data
}

async function request<T>(parse: (data: unknown) => T, options?: RequestInit): Promise<T> {
  const response = await fetch('/api/calls', options)
  if (!response.ok) {
    throw new Error(`Call request failed (${response.status})`)
  }
  const data: unknown = await response.json()
  return parse(data)
}

export function listCalls() {
  return request((data) => {
    if (!Array.isArray(data)) {
      throw new Error('Invalid call list')
    }
    return data.map(parseCall)
  })
}

export function createCall(call: NewCall) {
  return request(parseCall, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(call),
  })
}
