import react from '@vitejs/plugin-react'
import { copyFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'

const app = resolve(import.meta.dirname, '../app')

export default defineConfig(({ command, mode }) => {
  // 체험 페이지: 서버 없이 연습 회의만 담아 web/dist-trial 로 만든다. 주소가 어디든 열리도록 상대 경로를 쓴다.
  // 사용법 안내(manual.js)는 서버가 내보내는 파일이라 뺀다.
  if (mode === 'trial') return {
    plugins: [
      react(),
      { name: 'trial-html', transformIndexHtml: (html: string) => html.replace(/\s*<!-- 사용법 안내[^>]*-->\s*<script src="[^"]*manual\.js"[^>]*><\/script>/, '') },
    ],
    define: { 'import.meta.env.VITE_TRIAL': JSON.stringify('1') },
    base: './',
    build: { outDir: 'dist-trial', emptyOutDir: true },
  }

  // 빌드 결과는 app/static/app 으로 간다 (서버가 /meeting/static/ 으로 폴더째 내보낸다).
  // 서버는 /meeting/ 에서 app/meeting.html 을 주므로, 빌드한 index.html 을 그 자리에 복사한다.
  return {
    plugins: [
      react(),
      { name: 'meeting-html', apply: 'build', closeBundle: () => copyFileSync(resolve(app, 'static/app/index.html'), resolve(app, 'meeting.html')) },
    ],
    base: command === 'build' ? '/meeting/static/app/' : '/',
    build: { outDir: resolve(app, 'static/app'), emptyOutDir: true },
    server: { proxy: { '/meeting/api': 'http://localhost:8080' } },
  }
})
