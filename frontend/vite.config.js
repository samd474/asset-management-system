import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const backend = 'http://localhost:8080'
export default defineConfig({
  plugins: [react()],
  // For `npm run dev` beside a running Docker stack.
  server: { proxy: Object.fromEntries(['/api', '/auth', '/admin', '/static'].map(path => [path, backend])) },
})
