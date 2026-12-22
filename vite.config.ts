import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

// One self-contained dist/index.html: it opens with a double click, without a server.
export default defineConfig({
  assetsInclude: ['**/*.docx'],
  plugins: [react(), viteSingleFile()],
});
