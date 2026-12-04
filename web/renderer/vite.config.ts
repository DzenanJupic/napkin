import { defineConfig, type Plugin } from 'vite';
import { katexWoff2Only } from '../vite-katex.ts';

// The embed page for native apps' WebViews (src/embed.ts): the bundle and its
// stylesheet inline, so the app ships one file and needs no network. `</script`
// must not appear in the inline script, where it would end it.
const embedHtml = (css: string, js: string) => `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>napkin</title>
<style>${css}
html,body{margin:0;background:#fff;color:#111}body{padding:8px}</style></head>
<body><napkin-view id="board" empty-text=""></napkin-view>
<script>${js.replaceAll('</script', '<\\/script')}</script>
<script>Napkin.startEmbed(document.getElementById('board'));</script></body></html>
`;

function embedPage(): Plugin {
  return {
    name: 'napkin-embed-page',
    enforce: 'post',
    generateBundle(_, bundle) {
      const files = Object.values(bundle);
      const js = files.find((f) => f.type === 'chunk' && f.isEntry);
      const css = files.find((f) => f.type === 'asset' && f.fileName.endsWith('.css'));
      if (js?.type !== 'chunk' || css?.type !== 'asset') throw new Error('embed page: bundle or stylesheet missing');
      this.emitFile({ type: 'asset', fileName: 'napkin-embed.html', source: embedHtml(String(css.source), js.code) });
    },
  };
}

// The standalone bundle that HTML exports, the MCP App and the embed page use:
// one script, one stylesheet, fonts inlined, so a page works offline.
export default defineConfig({
  plugins: [katexWoff2Only(), embedPage()],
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
