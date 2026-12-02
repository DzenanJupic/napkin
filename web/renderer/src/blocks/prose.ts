// Prose between blocks: Markdown with $inline$ and $$display$$ math.

import MarkdownIt, { type StateBlock, type StateInline } from 'markdown-it';
import { renderTex } from '../tex';

function mathInline(state: StateInline, silent: boolean): boolean {
  const src = state.src;
  const start = state.pos;
  if (src[start] !== '$' || src[start + 1] === '$') return false;
  let end = start + 1;
  while (end < src.length && (src[end] !== '$' || src[end - 1] === '\\')) end++;
  if (end >= src.length || end === start + 1) return false;
  if (!silent) {
    const token = state.push('math_inline', 'math', 0);
    token.content = src.slice(start + 1, end);
  }
  state.pos = end + 1;
  return true;
}

function mathBlock(state: StateBlock, startLine: number, endLine: number, silent: boolean): boolean {
  const first = state.src.slice(state.bMarks[startLine] + state.tShift[startLine], state.eMarks[startLine]);
  if (!first.startsWith('$$')) return false;
  if (silent) return true;
  let content = first.slice(2);
  let line = startLine;
  if (content.trimEnd().endsWith('$$') && content.trim().length > 2) {
    content = content.trimEnd().slice(0, -2);
  } else {
    const lines = [content];
    while (++line < endLine) {
      const text = state.src.slice(state.bMarks[line] + state.tShift[line], state.eMarks[line]);
      if (text.trimEnd().endsWith('$$')) {
        lines.push(text.trimEnd().slice(0, -2));
        break;
      }
      lines.push(text);
    }
    content = lines.join('\n');
  }
  const token = state.push('math_block', 'math', 0);
  token.content = content;
  token.block = true;
  state.line = line + 1;
  return true;
}

const md = new MarkdownIt({ html: false, linkify: true });
md.inline.ruler.after('escape', 'math_inline', mathInline);
md.block.ruler.before('fence', 'math_block', mathBlock, { alt: ['paragraph'] });
md.renderer.rules.math_inline = (tokens, i) => renderTex(tokens[i].content);
md.renderer.rules.math_block = (tokens, i) => `<div class="nk-display">${renderTex(tokens[i].content, true)}</div>`;

export function renderMarkdown(text: string): string {
  return md.render(text);
}
