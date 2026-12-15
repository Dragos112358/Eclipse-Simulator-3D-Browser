import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { viteStaticCopy } from 'vite-plugin-static-copy';
import path from 'node:path';
import { realpathSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const configDir = path.dirname(fileURLToPath(import.meta.url));

// CesiumJS is split into the public "cesium" package and internal engine/widgets
// packages. Force every internal import to the same installed @cesium/engine copy.
const cesiumPackagePath = realpathSync(path.resolve(configDir, 'node_modules/cesium'));
const cesiumEnginePath = realpathSync(path.resolve(cesiumPackagePath, '../@cesium/engine'));

// Set VITE_BASE=/<repo-name>/ for GitHub Pages project sites.
export default defineConfig({
  plugins: [
    react(),
    viteStaticCopy({
      targets: [
        { src: 'node_modules/cesium/Build/Cesium/Workers', dest: 'cesium' },
        { src: 'node_modules/cesium/Build/Cesium/ThirdParty', dest: 'cesium' },
        { src: 'node_modules/cesium/Build/Cesium/Assets', dest: 'cesium' },
        { src: 'node_modules/cesium/Build/Cesium/Widgets', dest: 'cesium' },
      ],
    }),
  ],
  resolve: {
    alias: {
      '@cesium/engine': cesiumEnginePath,
    },
    dedupe: ['cesium', '@cesium/engine', '@cesium/widgets'],
  },
  base: process.env.VITE_BASE || '/',
  define: { CESIUM_BASE_URL: JSON.stringify(`${process.env.VITE_BASE || '/'}cesium/`) },
  build: {
    rollupOptions: {
      output: {
        manualChunks: { cesium: ['cesium'] },
      },
    },
  },
});
