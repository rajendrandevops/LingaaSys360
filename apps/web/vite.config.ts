import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { readFileSync } from 'node:fs';

export default defineConfig({
  plugins: [
    react(),
    {
      name: 'published-brand-assets',
      apply: 'build',
      generateBundle() {
        // Publication is explicit; source/reference artwork stays in the repo.
        for (const fileName of [
          'brand/lingaasys-infinity.png',
          'favicon-infinity.svg',
        ]) {
          this.emitFile({
            type: 'asset',
            fileName,
            source: readFileSync(
              new URL(`./public/${fileName}`, import.meta.url),
            ),
          });
        }
      },
    },
  ],
  build: { copyPublicDir: false },
  server: { proxy: { '/api/v1': 'http://127.0.0.1:8000' } },
});
