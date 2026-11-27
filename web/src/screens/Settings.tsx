import { BUILD } from '../build'
import { useState } from 'react'
import { api, can, roleLabel, ROLE_INFO, type BinItem } from '../api'
import { PasswordInput } from './Auth'
import type { ThemeCtl } from '../App'
import { useStore, type Tab } from '../store'
import { THEMES, themeVars, type Mode } from '../theme'
import { Avatar, DeleteAll, Empty, Field, Glyph, Icon, PageHead, Pill, Skeleton, dateShort, useDo, useLoad, useToast, type IconName } from '../ui'

type Item = { tab: Tab; icon: IconName; title: string; blurb: string; perm?: string }
const GROUPS: { title: string; items: Item[] }[] = [
  { title: 'Church', items: [
    { tab: 'church', icon: 'home', title: 'Church details', blurb: 'Name, time zone, service day and time, and the wording the app uses', perm: 'library.settings' },
    { tab: 'brand', icon: 'brush', title: 'Brand voice', blurb: 'How posts should sound, and the words to avoid' },
    { tab: 'people', icon: 'people', title: 'Team', blurb: 'Who can sign in and what they can do', perm: 'people.manage' },
    { tab: 'channels', icon: 'channels', title: 'Channels', blurb: 'YouTube, Facebook and Instagram logins and the website player', perm: 'channels.manage' },
  ] },
  { title: 'Going live', items: [
    { tab: 'streambox', icon: 'mic', title: 'Streambox', blurb: 'Record the church box straight into urPost, and where each recording airs' },
    { tab: 'alerts', icon: 'bell', title: 'Alerts', blurb: 'What urPost tells you, and where' },
    { tab: 'cutover', icon: 'check', title: 'Ready for a real service?', blurb: 'What is set up before a church service goes out from here', perm: 'channels.manage' },
  ] },
  { title: 'AI and storage', items: [
    { tab: 'askai', icon: 'search', title: 'Ask urPost', blurb: 'The AI key, a monthly spending limit, and what it has used', perm: 'library.settings' },
    { tab: 'pictures', icon: 'image', title: 'AI pictures', blurb: 'The picture service key, a limit, and no faces', perm: 'library.settings' },
    { tab: 'addons', icon: 'plug', title: 'Add-ons', blurb: 'Transcripts, AI drafts, clips and the NAS', perm: 'addons.manage' },
  ] },
  { title: 'Housekeeping', items: [
    { tab: 'backups', icon: 'bin', title: 'Backups', blurb: 'The nightly backup and its encrypted off-site copy in R2', perm: 'library.settings' },
    { tab: 'appearance', icon: 'sun', title: 'Appearance', blurb: 'Theme, light or dark' },
    { tab: 'bin', icon: 'bin', title: 'Recently removed', blurb: 'Bring back what was removed in the last 30 days' },
  ] },
]

export function SettingsScreen() {
  const { me, go } = useStore()
  const who = me.name || me.email
  return (
    <>
      <PageHead eyebrow={me.org.name} title="Settings" />
      <div className="list">
        <button className="row" onClick={() => go('account')}>
          <Avatar name={who} />
          <span className="row-main"><span className="row-title">{who}</span><span className="faint">{roleLabel(me.role)} · Your name, password and sign out</span></span>
          <span className="chev"><Icon name="chevron" size={20} /></span>
        </button>
      </div>
      {GROUPS.map((g) => {
        const items = g.items.filter((i) => !i.perm || can(me, i.perm))
        if (!items.length) return null
        return (
          <section key={g.title}>
            <div className="h-sec"><h2>{g.title}</h2></div>
            <div className="list">
              {items.map((i) => (
                <button key={i.tab} className="row" onClick={() => go(i.tab)}>
                  <Glyph name={i.icon} />
                  <span className="row-main"><span className="row-title">{i.title}</span><span className="faint">{i.blurb}</span></span>
                  <span className="chev"><Icon name="chevron" size={20} /></span>
                </button>
              ))}
            </div>
          </section>
        )
      })}
      <p className="faint" style={{ textAlign: 'center', marginTop: 24 }}>urPost version <span className="num">{BUILD}</span></p>
    </>
  )
}

const MODES: { id: Mode; label: string }[] = [{ id: 'auto', label: 'Match device' }, { id: 'light', label: 'Light' }, { id: 'dark', label: 'Dark' }]

/** The signed-in person's own account: their name, their password, and signing out. */
export function AccountScreen({ onSignOut }: { onSignOut: () => void }) {
  const { me } = useStore()
  const [name, setName] = useState(me.name)
  const [saved, setSaved] = useState(me.name)
  const [pw, setPw] = useState({ current: '', next: '', again: '' })
  const { busy, run } = useDo()
  const mismatch = pw.again.length > 0 && pw.again !== pw.next
  return (
    <>
      <PageHead title="Your account" lede={`Signed in as ${me.email}, ${roleLabel(me.role)} at ${me.org.name}.`} />
      <section className="card pad stack">
        <h2 className="h-card">Your name</h2>
        <p className="muted">Shown on what you write, approve and schedule, and in the team list.</p>
        <form className="field-row" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.renameMe(name.trim()), 'Name saved')) setSaved(name.trim()) }}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} aria-label="Your name" autoComplete="name" />
          <button className="btn" disabled={busy || name.trim() === saved}>Save</button>
        </form>
      </section>
      <section className="card pad stack">
        <h2 className="h-card">Password</h2>
        <p className="muted">Changing it signs you out on every other device. This one stays signed in.</p>
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault()
          if (mismatch) return
          if (await run(() => api.changePassword(pw.current, pw.next), 'Password changed')) setPw({ current: '', next: '', again: '' })
        }}>
          <Field label="Current password"><PasswordInput value={pw.current} onChange={(v) => setPw({ ...pw, current: v })} autoComplete="current-password" label="Current password" /></Field>
          <div className="two-up">
            <Field label="New password, 10 or more characters"><PasswordInput value={pw.next} onChange={(v) => setPw({ ...pw, next: v })} minLength={10} autoComplete="new-password" label="New password" /></Field>
            <Field label="New password again"><PasswordInput value={pw.again} onChange={(v) => setPw({ ...pw, again: v })} minLength={10} autoComplete="new-password" label="New password again" /></Field>
          </div>
          {mismatch && <p className="faint bad-ink">The two new passwords don't match yet.</p>}
          <div><button className="btn primary" disabled={busy || mismatch || !pw.current || pw.next.length < 10}>Change password</button></div>
        </form>
      </section>
      <section className="card pad stack">
        <h2 className="h-card">What you can do</h2>
        <p className="muted">{ROLE_INFO[me.role]?.does ?? ''} An owner or admin can change your role under Settings › Team.</p>
      </section>
      <div><button className="btn" onClick={onSignOut}><Icon name="out" size={18} />Sign out</button></div>
    </>
  )
}

export function AppearanceScreen({ theme }: { theme: ThemeCtl }) {
  const { choice, set } = theme
  return (
    <>
      <PageHead eyebrow="Settings" title="Appearance" />
      <p className="lede">Pick the look you like. It is saved on this device only, so everyone on the team can choose their own. Thumbnails and posts keep the church's colors.</p>
      <div><div className="seg" role="group" aria-label="Light or dark">
        {MODES.map((m) => <button key={m.id} aria-pressed={choice.mode === m.id} onClick={() => set({ ...choice, mode: m.id })}>{m.label}</button>)}
      </div></div>
      <div className="theme-grid">
        {THEMES.map((t) => {
          const dark = theme.dark
          const v = themeVars(t, dark ? 'dark' : 'light')
          const on = choice.id === t.id
          return (
            <button key={t.id} className="theme-card" aria-pressed={on} onClick={() => set({ ...choice, id: t.id })}>
              <span className="theme-swatch" style={{ background: v['--bg'], borderColor: v['--line'] }} aria-hidden="true">
                <span style={{ background: v['--chrome'], borderColor: v['--chrome-line'] }} />
                <span><i style={{ background: v['--brand'] }} /><i style={{ background: v['--gold'] }} /><i style={{ background: v['--surface'], borderColor: v['--line'] }} /></span>
              </span>
              <span className="row-main"><span className="row-title">{t.name}{t.id === 'hub' && ' (main)'}</span><span className="faint">{t.note}</span></span>
              {on && <Pill tone="ok">In use</Pill>}
            </button>
          )
        })}
      </div>
    </>
  )
}

const daysLeft = (iso: string) => Math.max(0, Math.ceil((+new Date(iso) - Date.now()) / 86_400_000))

export function BinScreen() {
  const { me, refresh } = useStore()
  const toast = useToast()
  const list = useLoad(() => api.bin())
  const { busy, run } = useDo()
  const edit = can(me, 'schedule.edit')
  const bring = (b: BinItem) => run(async () => { await api.restoreFromBin(b.kind, b.id); await refresh(); await list.reload() }, `${b.name} is back`)
  const wipe = (b: BinItem) => {
    if (!window.confirm(`Delete "${b.name}" for good?\n\nIts words, revisions, approvals and the files only it used are erased. This can't be undone. Content that was sent or aired can't be deleted: its receipts stay.`)) return
    void run(async () => { await api.deleteContent(b.id); await refresh(); await list.reload() }, `${b.name} was deleted`)
  }
  return (
    <>
      <PageHead eyebrow="Settings" title="Recently removed" />
      <p className="lede">Removed items wait here for 30 days, then they are kept archived under Posts. Owners and admins can delete a post for good, as long as it never went out: anything with a receipt or an airing keeps its history, so what went out stays true.</p>
      {can(me, 'content.delete') && !!list.data?.some((b) => b.kind === 'content') && (
        <DeleteAll count={list.data.filter((b) => b.kind === 'content').length} what={<>Every removed post here is erased with its revisions, approvals and the files only it used. Schedules stay in the list. Anything that was sent or aired is kept archived, because its receipts are history.</>}
          onDelete={async () => { const r = await api.deleteAllArchived(); await refresh(); await list.reload(); toast(`${r.deleted} deleted${r.kept ? `, ${r.kept} kept because they went out` : ''}`) }} />
      )}
      {!list.data ? <Skeleton rows={2} /> : list.data.length === 0 ? (
        <Empty icon="bin" title="Nothing was removed lately">Schedules and posts you remove show up here, with a Restore button.</Empty>
      ) : (
        <div className="list">
          {list.data.map((b) => (
            <div className="row" key={`${b.kind}${b.id}`}>
              <Glyph name={b.kind === 'schedule' ? 'calendar' : 'content'} />
              <span className="row-main">
                <span className="row-title">{b.name}</span>
                <span className="faint">{b.detail} · removed {dateShort(b.removed_at, me.org.timezone)} · {daysLeft(b.expires_at)} days left</span>
              </span>
              {edit && <button className="btn sm" disabled={busy} onClick={() => void bring(b)}><Icon name="undo" size={16} />Restore</button>}
              {b.kind === 'content' && can(me, 'content.delete') && <button className="btn sm quiet danger" disabled={busy} onClick={() => void wipe(b)}><Icon name="bin" size={16} />Delete</button>}
            </div>
          ))}
        </div>
      )}
    </>
  )
}
