import {Component, useEffect, useState} from 'react'
import type {FormEvent, ReactNode} from 'react'
import {createRoot} from 'react-dom/client'
import {Button, Checkbox, ConfigProvider, Input, Spin} from 'antd'
import {api} from './api'
import type {Health, Review, Session} from './api'
import {dateLabel, DeskHeading, filterText, fields, Glyph, Notice, operationText, Status} from './ui'
import {Context, message, Workbench} from './workbench'
import {PrivacyCenter} from './privacy'
import {Records} from './records'
import {Capabilities} from './compute'
import {BrandLockup, ProductHome} from './product'
import type {HomeSection} from './product'
import {CleanCard, CleanLayout, cleanLight} from './clean'
import './theme.css'
import './desk.css'
import './platform.css'

type Page = 'workbench' | 'privacy' | 'records' | 'capabilities'
const navigation: [Page, string, string][] = [
  ['workbench', '智能任务', 'task'], ['privacy', '隐私防护', 'shield'],
  ['capabilities', '计算能力', 'chip'], ['records', '任务与隐私记录', 'record'],
]
function readRoute() {
  const hash = location.hash.slice(1)
  const taskId = /^task\/([0-9a-f]{32})$/.exec(hash)?.[1]
  const homeSection = /^home\/(capabilities|architecture|scenarios)$/.exec(hash)?.[1] as HomeSection | undefined
  const page: Page | 'home' = !hash || hash === 'home' || homeSection ? 'home' :
    hash === 'records' || hash === 'capabilities' || hash === 'privacy' ? hash : 'workbench'
  return {page, taskId, homeSection}
}
function useRoute() {
  const [route, setRoute] = useState(readRoute)
  useEffect(() => {
    const update = () => setRoute(readRoute())
    addEventListener('hashchange', update)
    return () => removeEventListener('hashchange', update)
  }, [])
  return route
}

function HeaderTools({session, health, refresh}: {session: Session; health: Health | null; refresh: () => void}) {
  return <div className="header-tools">
    {health && <div className="top-health" role="status">
      <span>可信服务 <Status state={health.trusted}/></span>
      {session.role === 'workspace' && <span>Qwen <Status state={health.model === 'READY' ? 'READY' : 'MODEL_UNAVAILABLE'}/></span>}
    </div>}
    <button className="health-button" onClick={refresh} aria-label="刷新连接状态"><Glyph name="refresh" size={16}/></button>
    <span className="data-badge"><i/>合成数据环境</span>
    {session.role === 'workspace' && <a href="http://127.0.0.1:8503/" target="_blank" rel="noreferrer" className="reviewer-shortcut">患者私密分类演示 <Glyph name="external" size={14}/></a>}
    {session.role === 'workspace' && <a href="http://127.0.0.1:8502/" target="_blank" rel="noreferrer" className="reviewer-shortcut">独立复核 <Glyph name="external" size={14}/></a>}
  </div>
}

function Reviewer({session, health}: {session: Session; health: Health | null}) {
  const [input, setInput] = useState(/^#review\/([A-Za-z0-9_-]+)$/.exec(location.hash)?.[1] ?? '')
  const [reference, setReference] = useState('')
  const [review, setReview] = useState<Review | null>(null)
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function lookup(event: FormEvent) {
    event.preventDefault()
    setBusy(true); setError(''); setReview(null); setChecked(false)
    try {
      const id = input.trim()
      const result = await api<Review>('/reviewer/' + encodeURIComponent(id))
      setReview(result); setReference(id)
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }
  async function decide(allow: boolean) {
    setBusy(true); setError('')
    try {
      const result = await api<{status: string}>('/reviewer/' + reference, session.csrf, {confirmed: true, allow})
      setReview(current => current ? {...current, status: result.status} : null)
      setChecked(false)
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }
  return <div className="desk">
    <DeskHeading icon="shield" section="独立授权 / REVIEW" title="独立复核"
      description="使用独立受信身份核对申请范围，并向可信服务提交明确决定。"/>
    <div className="workspace"><div className="stack"><Notice error={error}/><CleanCard>
      <form onSubmit={lookup}><label htmlFor="review-reference">复核编号</label><div className="lookup"><Input id="review-reference"
        maxLength={128} value={input} onChange={e => setInput(e.target.value)} placeholder="从申请者工作台获取"/>
        <Button htmlType="submit" type="primary" loading={busy} disabled={!input.trim()}>读取复核单</Button></div></form>
      {review && <div className="review-card"><div className="panel-heading"><h2>{operationText(review.selection)}</h2><Status state={review.status}/></div>
        <dl><dt>范围</dt><dd>{filterText(review.selection)}</dd><dt>目的</dt><dd>{fields[review.purpose] ?? review.purpose}</dd>
          <dt>数据</dt><dd>{review.dataset}</dd><dt>有效期</dt><dd>{dateLabel(review.expires_at)}</dd></dl>
        {review.status === 'PENDING_REVIEW' && <div className="confirm-row">
          <Checkbox checked={checked} onChange={e => setChecked(e.target.checked)}>我已独立核对申请</Checkbox>
          <div className="actions"><Button disabled={!checked || busy} onClick={() => decide(false)}>拒绝申请</Button>
            <Button type="primary" disabled={!checked || busy} onClick={() => decide(true)}>批准复核</Button></div>
        </div>}
      </div>}
    </CleanCard></div><aside><Context session={session} health={health}/></aside></div>
  </div>
}

function App() {
  const [session, setSession] = useState<Session | null>(null)
  const [health, setHealth] = useState<Health | null>(null)
  const [error, setError] = useState('')
  const route = useRoute()
  useEffect(() => { if (route.page !== 'home') window.scrollTo(0, 0) }, [route.page])
  async function refresh() {
    try { setHealth(await api<Health>('/status')) }
    catch { setHealth({trusted: 'OFFLINE', model: 'UNAVAILABLE', model_id: 'Qwen3:4b'}) }
  }
  useEffect(() => {
    let active = true
    api<Session>('/session').then(s => {
      if (active) { setSession(s); void refresh() }
    }).catch(e => { if (active) setError(message(e)) })
    return () => { active = false }
  }, [])
  if (route.page === 'home' && session?.role !== 'reviewer' && (session || error || location.port !== '8502')) {
    return <ProductHome section={route.homeSection}/>
  }
  if (!session) return <main className="shell startup"><img src="/mark.svg" width="40" height="40" alt=""/><h1>MedShield Agent</h1>
    {error ? <><Notice error={error}/><Button onClick={() => location.reload()}>重新连接</Button></> : <Spin/>}</main>
  const links = session.role === 'workspace'
    ? navigation.map(([key, label, icon]) => ({key, label, icon, href: '#' + key}))
    : [{key: 'reviewer', label: '独立复核', icon: 'shield', href: '#reviewer'}]
  return <CleanLayout current={session.role === 'workspace' ? route.page : 'reviewer'} links={links}
    brand={<BrandLockup href={session.role === 'workspace' ? '#home' : '#reviewer'}
      caption={session.role === 'workspace' ? 'TRUSTED WORKSPACE' : 'INDEPENDENT REVIEW'}/>}
    tools={<HeaderTools session={session} health={health} refresh={refresh}/>}
    footer={<div className="shell site-footer"><span>MedShield Agent 3.0 · 合成数据演示</span>
      {session.role === 'workspace' && <a href="#home">返回产品首页</a>}</div>}>
    <main className="shell content">
      {session.role === 'reviewer' ? <Reviewer session={session} health={health}/> :
        route.page === 'records' ? <Records/> : route.page === 'capabilities' ? <Capabilities/> :
          route.page === 'privacy' ? <PrivacyCenter/> :
          <Workbench session={session} health={health} taskId={route.taskId}/>}
    </main>
  </CleanLayout>
}
class SafeView extends Component<{children: ReactNode}, {failed: boolean}> {
  state = {failed: false}
  static getDerivedStateFromError() { return {failed: true} }
  render() {
    return this.state.failed ? <main className="shell startup"><Notice error="页面未能显示，请刷新并读取原任务状态。"/>
      <Button onClick={() => location.reload()}>刷新页面</Button></main> : this.props.children
  }
}
createRoot(document.getElementById('root')!).render(<ConfigProvider theme={{...cleanLight, token: {
  ...cleanLight.token, colorText: '#182c30', colorBorder: '#dce5e5',
  fontFamily: '"Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif',
}}}><SafeView><App/></SafeView></ConfigProvider>)
