import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    environment: 'happy-dom',
    include: ['renderer/test/**/*.test.ts', 'viewer/test/**/*.test.ts'],
    setupFiles: ['renderer/test/setup.ts'],
  },
});
