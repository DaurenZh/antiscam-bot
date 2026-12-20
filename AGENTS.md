# Antiscam Bot

## Контекст проекта

- Требования и критерии готовности описаны в [SPEC.md](./SPEC.md), этапы работы — в [PLAN.md](./PLAN.md).
- Для терминов предметной области используйте [GLOSSARY.md](./GLOSSARY.md). Архитектурный контекст описан в [high-level-design.md](./high-level-design.md).
- Используйте таблицу ниже, чтобы выбрать навык по задаче. Перед применением прочитайте инструкции выбранного навыка по ссылке или в установленной копии.

## Навыки команды

Восстановите навыки из корня репозитория командой `npx skills@1.11.0 install --frozen-lockfile --agent codex --yes`. Версии и контрольные суммы записаны в [skills-lock.json](./skills-lock.json). После установки откройте новую сессию Codex для этого репозитория.

| Направление | Когда применять | Источник |
| --- | --- | --- |
| Очистка кода | После реализации применяйте `deslop` к текущим изменениям. Убирайте дублирование, ненужные комментарии, обходы типов и лишние ветвления, сохраняя поведение. | [`deslop`](https://www.skills.sh/cursor/plugins/deslop) |
| Глубокое ревью кода | Применяйте `thermo-nuclear-code-quality-review` перед ревью существенных изменений. Оценивайте читаемость, сложность и качество абстракций в изменённом коде. | [`thermo-nuclear-code-quality-review`](https://www.skills.sh/cursor/plugins/thermo-nuclear-code-quality-review) |
| Линтинг JavaScript и TypeScript | При настройке линтинга используйте пресет `@cloudflare/oxlint-config` и навык `migrate-oxlint-config`. Сохраните проверку типов Vue через `vue-tsc`. | [Пресет Cloudflare](https://github.com/cloudflare/oxlint-config), [`migrate-oxlint-config`](https://www.skills.sh/cloudflare/oxlint-config/migrate-oxlint-config) |
| Архитектура | Применяйте `improve-codebase-architecture`, когда границы модулей мешают изменять или проверять код. Учитывайте доменные термины и принятые решения. | [`improve-codebase-architecture`](https://www.skills.sh/mattpocock/skills/improve-codebase-architecture) |
| Уточнение требований | Применяйте `grill-with-docs` для открытых продуктовых и архитектурных решений. Уточняйте сценарий конкретными вопросами и фиксируйте согласованные изменения в спецификации или глоссарии. | [`grill-with-docs`](https://www.aihero.dev/skills-grill-with-docs) |
| Воспроизводимая проверка | Используйте `create-verification-skill`, чтобы описать запуск приложения, прохождение ключевого сценария и наблюдаемый результат. Первый сценарий проходит от создания звонка до его появления в журнале после перезагрузки. | [`create-verification-skill`](https://www.skills.sh/cursor/plugins/create-verification-skill) |
| Дизайн интерфейса | Используйте Impeccable для визуального направления и композиции нового экрана. Первый экран рассчитан на работу команды с формой звонка и журналом. | [Impeccable](https://impeccable.style/) |
| Доработка интерфейса | Применяйте `better-interface` к отрисованному экрану. Проверьте подписи, клавиатурную навигацию, узкий экран и состояния загрузки, ошибки и пустого журнала. | [`better-interface`](https://github.com/jakubkrehel/skills/blob/main/skills/better-interface/SKILL.md) |
| Обратная связь и переходы | Применяйте `emil-design-eng` при настройке отклика кнопок и переходов. Используйте движение там, где оно помогает понять состояние, и учитывайте `prefers-reduced-motion`. | [`emil-design-eng`](https://github.com/emilkowalski/skills/blob/main/skills/emil-design-eng/SKILL.md) |

Для новых экранов используйте порядок Impeccable → Better Interface → Emil Kowalski.
