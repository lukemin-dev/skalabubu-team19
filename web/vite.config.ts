import react from '@vitejs/plugin-react'
import { copyFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'

const app = resolve(import.meta.dirname, '../app')

// 빌드 결과는 app/static/app 으로 간다 (서버가 /meeting/static/ 으로 폴더째 내보낸다).
// 서버는 /meeting/ 에서 app/meeting.html 을 주므로, 빌드한 index.html 을 그 자리에 복사한다.
export default defineConfig(({ command }) => ({
  plugins: [
    react(),
    { name: 'meeting-html', apply: 'build', closeBundle: () => copyFileSync(resolve(app, 'static/app/index.html'), resolve(app, 'meeting.html')) },
  ],
  base: command === 'build' ? '/meeting/static/app/' : '/',
  build: { outDir: resolve(app, 'static/app'), emptyOutDir: true },
  server: { proxy: { '/meeting/api': 'http://localhost:8080' } },
}))
