// Bundle for self-contained HTML exports: everything, CSS included.
import 'katex/dist/katex.css';
import './styles.css';
import './index';

// Globals of the IIFE bundle (`Napkin.startMcpApp`), for pages that embed it.
export { startMcpApp } from './mcpapp';
