import { defineConfig } from 'vite';
import { katexWoff2Only } from '../vite-katex.ts';

export default defineConfig({
  base: './',
  plugins: [katexWoff2Only()],
  build: { outDir: 'dist', emptyOutDir: true },
  server: { proxy: { '/ws': { target: 'ws://localhost:8765', ws: true } } },
});
