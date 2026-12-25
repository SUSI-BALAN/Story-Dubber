import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './styles.css'

const nativeFetch = window.fetch.bind(window)
let csrfToken = null

async function startSession() {
  const response = await nativeFetch('/api/session', { credentials: 'same-origin', cache: 'no-store' })
  if (!response.ok) throw new Error(`Local session failed (${response.status})`)
  const data = await response.json()
  csrfToken = data.csrf_token
  if (!csrfToken) throw new Error('Local session did not provide a request token')
}

// Existing studio API calls stay in one place; the token is kept in memory.
window.fetch = async (input, init = {}) => {
  const url = typeof input === 'string' ? input : input.url
  const path = new URL(url, window.location.href)
  if (path.origin !== window.location.origin || !path.pathname.startsWith('/api/')) {
    return nativeFetch(input, init)
  }
  const method = (init.method || (input instanceof Request ? input.method : 'GET')).toUpperCase()
  const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined))
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-Story-Dubber-CSRF', csrfToken)
  let response = await nativeFetch(input, { ...init, headers, credentials: 'same-origin' })
  if (response.status === 401 && path.pathname !== '/api/session') {
    await startSession()
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers.set('X-Story-Dubber-CSRF', csrfToken)
    response = await nativeFetch(input, { ...init, headers, credentials: 'same-origin' })
  }
  return response
}

startSession().then(() => {
  ReactDOM.createRoot(document.getElementById('root')).render(
    <React.StrictMode><App /></React.StrictMode>,
  )
}).catch(error => {
  document.getElementById('root').textContent = `Could not start local Story-Dubber session: ${error.message}`
})
