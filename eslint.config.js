import globals from 'globals'

const rules = {
  'no-undef': 'error',
  'no-unused-vars': ['error', { argsIgnorePattern: '^_', caughtErrors: 'none' }],
  'no-redeclare': 'error',
  'no-unreachable': 'error',
  'no-duplicate-imports': 'error',
  'no-dupe-keys': 'error',
  'no-constant-condition': 'error',
  'no-fallthrough': 'error',
  'no-eval': 'error',
  'no-implied-eval': 'error',
}
export default [
  { files: ['static/js/*.js'], languageOptions: { globals: globals.browser }, rules },
  {
    files: ['scripts/*.mjs', 'tests/*.cjs'],
    languageOptions: { globals: { ...globals.browser, ...globals.node } },
    rules,
  },
]
