// happy-dom starts without a doctype, and KaTeX refuses quirks mode when it
// is imported, so this must run before any test module loads.
Object.defineProperty(document, 'compatMode', { value: 'CSS1Compat' });
