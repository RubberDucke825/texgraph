import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Ports are registered in ~/Projects/PORTS.md: 9000 = texgraph serve, 9001 = Vite dev.
export default defineConfig({
  plugins: [react()],
  server: { port: 9001, strictPort: true },
  preview: { port: 9001, strictPort: true },
  build: { outDir: '../texgraph/_static', emptyOutDir: true },
  base: './',
})
