import React from 'react'
import ReactDOM from 'react-dom/client'
import { App } from './app/App'
import './styles/tokens.css'
import './styles/reader.css'
import './styles/library.css'
import './styles/app.css'
import './styles/toc.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
