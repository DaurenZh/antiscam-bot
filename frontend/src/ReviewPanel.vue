<script setup lang="ts">
import { Check, Sparkles } from '@lucide/vue'
import { nextTick, ref } from 'vue'
import { assessCall, callClasses, clock, saveReview } from './calls'
import type { CallClass, CallDetail, Review } from './calls'

const props = defineProps<{ call: CallDetail }>()
const emit = defineEmits<{ updated: [call: CallDetail] }>()
const draft = ref<Review['turns']>(props.call.turns.map((turn) => ({
  id: turn.id, transcript: turn.corrected_transcript ?? turn.transcript, reply: turn.corrected_reply ?? turn.reply,
})))
const confirmedClass = ref<CallClass | ''>(props.call.confirmed_class ?? '')
const reviewer = ref(props.call.reviewer ?? props.call.researcher)
const saving = ref(false)
const assessing = ref(false)
const saveError = ref('')
const assessmentError = ref('')
const reviewTitle = ref<HTMLElement>()

async function save() {
  if (!confirmedClass.value || saving.value || assessing.value) {
    return
  }
  if (!reviewer.value.trim() || draft.value.some(({ transcript, reply }) => !transcript.trim() || !reply.trim())) {
    saveError.value = 'Заполните имя проверяющего и текст всех реплик.'
    return
  }
  saving.value = true
  saveError.value = ''
  try {
    const reviewed = await saveReview(props.call.id, {
      confirmed_class: confirmedClass.value,
      reviewer: reviewer.value,
      turns: draft.value,
    })
    emit('updated', reviewed)
    await nextTick()
    reviewTitle.value?.focus()
  } catch (error) {
    saveError.value = error instanceof Error ? error.message : 'Не удалось сохранить проверку.'
  } finally {
    saving.value = false
  }
}

async function assess() {
  assessmentError.value = ''
  assessing.value = true
  try {
    const assessed = await assessCall(props.call.id)
    emit('updated', assessed)
  } catch (error) {
    assessmentError.value = error instanceof Error ? error.message : 'Не удалось получить оценку.'
  } finally {
    assessing.value = false
  }
}
</script>

<template>
  <form class="workbench review-workbench" @submit.prevent="save">
    <section class="journal transcript" aria-labelledby="review-transcript-title">
      <div class="journal-heading">
        <h2 id="review-transcript-title" ref="reviewTitle" tabindex="-1">
          {{ call.status === 'reviewed' ? 'Проверенный транскрипт' : 'Проверка транскрипта' }}
        </h2>
      </div>
      <div class="review-turns">
        <template v-for="(turn, index) in call.turns" :key="turn.id">
          <div
            v-for="(speaker, field) in { transcript: 'Звонящий', reply: 'Бот' }"
            :key="field"
            class="review-turn"
          >
            <div class="turn-meta">
              <label v-if="call.status !== 'reviewed'" :for="`review-${turn.id}-${field}`">
                {{ speaker }} <span class="sr-only">· Реплика {{ index + 1 }}</span>
              </label>
              <strong v-else>{{ speaker }}</strong>
              <time :datetime="field === 'transcript' ? turn.caller_started_at : turn.bot_started_at">
                {{ clock.format(new Date(field === 'transcript' ? turn.caller_started_at : turn.bot_started_at)) }}
              </time>
            </div>
            <p v-if="call.status === 'reviewed'" class="reviewed-text" :lang="call.language">
              {{ (field === 'transcript' ? turn.corrected_transcript : turn.corrected_reply) ?? turn[field] }}
            </p>
            <textarea
              v-else
              :id="`review-${turn.id}-${field}`"
              v-model="draft[index]![field]"
              rows="2"
              maxlength="2000"
              :lang="call.language"
              :disabled="saving"
              required
            ></textarea>
            <details
              v-if="field === 'transcript' ? turn.corrected_transcript || draft[index]?.transcript !== turn.transcript
                : turn.corrected_reply || draft[index]?.reply !== turn.reply"
              class="original-text"
            >
              <summary>Исходный текст</summary>
              <p :lang="call.language">{{ turn[field] }}</p>
            </details>
          </div>
        </template>
      </div>
    </section>

    <aside class="control-surface review-controls" aria-labelledby="review-label-title">
      <h2 id="review-label-title">Разметка звонка</h2>
      <dl v-if="call.status === 'reviewed' && call.confirmed_class" class="review-summary">
        <div><dt>Подтверждённый класс</dt><dd>{{ callClasses[call.confirmed_class] }}</dd></div>
        <div><dt>Проверил</dt><dd>{{ call.reviewer }}</dd></div>
      </dl>
      <template v-else>
        <fieldset class="form-fields" :disabled="saving || assessing">
          <fieldset class="field">
            <legend>Подтверждённый класс</legend>
            <div class="classes">
              <label v-for="(label, value) in callClasses" :key="value" class="class-option">
                <input v-model="confirmedClass" type="radio" name="confirmed-class" :value="value" required />
                {{ label }}
              </label>
            </div>
          </fieldset>
          <div class="field">
            <label for="reviewer">Кто проверил</label>
            <input id="reviewer" v-model="reviewer" class="text-input" type="text" maxlength="60" required />
          </div>
        </fieldset>
        <button class="primary" type="submit" :disabled="saving || assessing">
          <Check :size="17" aria-hidden="true" /> {{ saving ? 'Сохраняем…' : 'Подтвердить проверку' }}
        </button>
        <p v-if="saveError" class="form-message error" role="alert">{{ saveError }}</p>
      </template>
      <div class="assessment">
        <h3>Оценка модели</h3>
        <p v-if="call.prediction" role="status">
          <strong>{{ callClasses[call.prediction.label] }}</strong>
          <span class="assessment-version">{{ call.prediction.model }}</span>
        </p>
        <template v-else>
          <p>На основе исходного транскрипта.</p>
          <button class="secondary" type="button" :disabled="assessing || saving" @click="assess">
            <Sparkles :size="16" aria-hidden="true" /> {{ assessing ? 'Модель оценивает…' : 'Получить оценку' }}
          </button>
        </template>
        <p v-if="assessmentError" class="form-message error" role="alert">{{ assessmentError }}</p>
      </div>
    </aside>
  </form>
</template>
