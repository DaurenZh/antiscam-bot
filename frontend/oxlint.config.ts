import cloudflare from '@cloudflare/oxlint-config'
import { defineConfig } from 'oxlint'

export default defineConfig({
  extends: [cloudflare],
  env: cloudflare.env,
  ignorePatterns: [...(cloudflare.ignorePatterns ?? []), 'dist/**'],
  plugins: [...(cloudflare.plugins ?? []), 'vue'],
  options: {
    // vue-tsc also understands the component templates and imports.
    typeCheck: false,
  },
  overrides: [
    {
      files: ['**/*.vue'],
      globals: { defineProps: 'readonly', defineEmits: 'readonly' },
    },
    {
      files: ['src/main.ts'],
      // Oxlint cannot resolve the Vue root component, which vue-tsc checks.
      rules: { 'typescript/no-unsafe-argument': 'off' },
    },
  ],
})
