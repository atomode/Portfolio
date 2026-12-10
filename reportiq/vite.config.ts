import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// BASE_PATH lets the same build serve from / locally and from
// a relative path on GitHub Pages (BASE_PATH=./), which works whatever the repo name's case.
export default defineConfig({
  base: process.env.BASE_PATH ?? '/',
  plugins: [react()],
  build: { chunkSizeWarningLimit: 900 },
  test: { environment: 'node' },
} as never);
