import { useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { AssetPage } from './AssetPage.jsx'
import { Assets } from './Assets.jsx'
import { label, Loading, Me, useApi, useRoute } from './lib.jsx'
import { Labels } from './Labels.jsx'
import { Approvals, Overview, Sync } from './Other.jsx'
import './style.css'

const NAV = [['/', 'Overview'], ['/assets', 'Assets'], ['/sync', 'Sync'], ['/approvals', 'Actions'], ['/labels', 'Labels']]

function App() {
  const me = useApi('me/')
  const { path, query } = useRoute()
  useEffect(() => {
    window.addEventListener('signed-out', me.reload)
    return () => window.removeEventListener('signed-out', me.reload)
  }, [me.reload])

  if (!me.data) return <main><Loading error={me.error} retry={me.reload} /></main>
  if (!me.data.signed_in || !me.data.role) return <SignIn me={me.data} />

  const id = path.match(/^\/assets\/(\d+)$/)?.[1]
  const screen = id ? <AssetPage key={id} id={id} /> : { '/': <Overview />, '/assets': <Assets query={query} />, '/sync': <Sync />, '/approvals': <Approvals />, '/labels': <Labels query={query} /> }[path]
  return (
    <Me value={me.data}>
      <aside>
        <strong>Asset Manager</strong>
        <nav aria-label="Main">{NAV.map(([to, name]) => <a key={to} href={'#' + to} aria-current={to === path || (id && to === '/assets') ? 'page' : undefined}>{name}</a>)}</nav>
        <div className="who"><span>{me.data.name}<small>{label(me.data.role)}</small></span><SignOut /></div>
      </aside>
      <main>{screen || <p className="empty">That page doesn't exist. <a href="#/">Go to the overview</a></p>}</main>
    </Me>
  )
}

function SignOut() {
  const leave = async () => {
    const token = document.cookie.match(/csrftoken=([^;]+)/)?.[1] || ''
    await fetch('/auth/logout', { method: 'POST', headers: { 'X-CSRFToken': token } }).catch(() => {})
    window.location.reload()
  }
  return <button className="plain" onClick={leave}>Sign out</button>
}

function SignIn({ me }) {
  return (
    <main className="signin">
      <h1>Asset Manager</h1>
      {me.signed_in ? <><p>{me.name}, your account has no role here. Ask an administrator to give you one.</p><SignOut /></> : <>
        {me.microsoft_login && <a className="button primary" href="/auth/login">Sign in with Microsoft</a>}
        {me.local_login && <a className="button" href="/admin/login/?next=/">Use a local account</a>}
        {!me.microsoft_login && !me.local_login && <p>Sign-in hasn't been set up on this server yet.</p>}
      </>}
    </main>
  )
}

createRoot(document.getElementById('root')).render(<App />)
