import { defineConfig } from 'vite'
import { svelte } from '@sveltejs/vite-plugin-svelte'

export default defineConfig({
  // relative base: the site is served on GitHub Pages under /demnitari/
  base: './',
  plugins: [svelte()],
  // the data (site/data) is served directly by the dev server from the root;
  // at build time the script in package.json copies it to dist/data
  publicDir: false,
})
