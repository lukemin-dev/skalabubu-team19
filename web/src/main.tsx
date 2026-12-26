import '@astryxdesign/theme-neutral/fonts.css'
import '@astryxdesign/core/reset.css'
import '@astryxdesign/core/astryx.css'
import '@astryxdesign/theme-neutral/theme.css'
import './app.css'
import { createRoot } from 'react-dom/client'
import App, { TrialApp } from './App'
import { TRIAL } from './data'

createRoot(document.getElementById('root')!).render(TRIAL ? <TrialApp /> : <App />)
