// Bundle only for file:// distribution. The regular app serves native modules.
import { build } from 'esbuild'

await build({
  entryPoints: ['static/js/main.js', 'static/app.css'],
  outdir: '.cache/offline',
  outbase: 'static',
  bundle: true,
  format: 'iife',
  charset: 'utf8',
  target: 'es2022',
  minify: true,
  legalComments: 'eof',
})
