import { createRoot } from 'react-dom/client'
import './index.css'

import { startApp } from './bootstrap'

const rootElement = document.getElementById('root')
if (!rootElement) {
  throw new Error('Root element #root not found in index.html')
}

void startApp(createRoot(rootElement))
