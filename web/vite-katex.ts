import type { Plugin } from 'vite';

/** KaTeX's CSS lists woff2, woff and ttf for every font. Every browser that
 * runs the renderer reads woff2, so drop the others (and their files). */
export function katexWoff2Only(): Plugin {
  return {
    name: 'katex-woff2-only',
    enforce: 'pre',
    transform(code, id) {
      if (!/katex(\.min)?\.css$/.test(id.split('?')[0])) return null;
      return code.replace(/,\s*url\([^)]*\.(woff|ttf)\)\s*format\("(woff|truetype)"\)/g, '');
    },
  };
}
