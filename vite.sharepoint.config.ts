import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Bundles the app as one module for the SharePoint web part in spfx/.
export default defineConfig({
  assetsInclude: ['**/*.docx'],
  plugins: [react()],
  define: { 'process.env.NODE_ENV': '"production"' },
  build: {
    outDir: 'spfx/src/app',
    emptyOutDir: false,
    target: 'es2020',
    minify: false,
    lib: { entry: 'src/embed.tsx', formats: ['es'], fileName: () => 'app.js' },
    rollupOptions: { external: ['react', 'react-dom', 'react-dom/client', 'react/jsx-runtime'] },
  },
});
