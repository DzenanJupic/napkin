import { defineConfig } from 'vite';
import { katexWoff2Only } from '../vite-katex.ts';

// The standalone bundle that HTML exports embed: one script, one stylesheet,
// fonts inlined, so an exported page works offline.
export default defineConfig({
  plugins: [katexWoff2Only()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 100_000_000,
    cssCodeSplit: false,
    lib: {
      entry: 'src/standalone.ts',
      formats: ['iife'],
      name: 'Napkin',
      fileName: () => 'napkin-standalone.js',
      cssFileName: 'napkin',
    },
  },
});
