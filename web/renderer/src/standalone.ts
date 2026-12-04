// Bundle for self-contained pages: everything, CSS included.
import 'katex/dist/katex.css';
import './styles.css';
import './index';

// Globals of the IIFE bundle (`Napkin.startMcpApp`, `Napkin.startEmbed`), for
// the pages built around it: the MCP App, HTML exports and the embed page.
export { startEmbed } from './embed';
export { startMcpApp } from './mcpapp';
