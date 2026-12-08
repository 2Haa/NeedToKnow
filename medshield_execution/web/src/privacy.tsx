import {useEffect, useState} from 'react'
import {Button, Select, Spin} from 'antd'
import {api} from './api'
import type {History, PrivacyReceipt} from './api'
import {dateLabel, DeskHeading, filterText, Glyph, Notice, operationText, Status} from './ui'
import {CleanCard} from './clean'
import {message} from './workbench'

const labels: Record<string, string> = {
  ALLOW: '允许交付', DENY: '拒绝释放', REVIEW: '待进一步核验',
  PASSED: '已通过', BLOCKED: '已阻断', NO_CLAIM: '未提出风险',
  CLAIMS: '已提出待核验意见', UNRESOLVED: '未解决', SKIPPED: '未运行',
  INCOMPLETE: '未完成', NO_CLAIMS: '无待核验意见', REFUTED: '已反驳',
  VERIFIED_RISK: '已证实风险', NOT_RUN: '未运行',
}
const idle = new Set(['SKIPPED', 'NOT_RUN', 'INCOMPLETE'])
const good = new Set(['PASSED', 'REFUTED', 'ALLOW'])
const blocked = new Set(['BLOCKED', 'VERIFIED_RISK', 'DENY'])
function Verdict({state}: {state: string}) {
  const tone = blocked.has(state) ? 'danger' : good.has(state) ? 'good' : state === 'REVIEW' ? 'warn' : 'neutral'
  return <span className={'status status-' + tone}><i/>{labels[state] ?? state}</span>
}

function PrivacyStages({receipt}: {receipt: PrivacyReceipt}) {
  const reviews = [
    ['PrivacyScout 风险提议', '提出待验证的推断假设', receipt.scout],
    ['EvidenceChallenger 质询', '独立复核实体关联与依据', receipt.challenger],
  ]
  return <div className="evidence-flow" aria-label="可信审查链">
    <div className="evidence-gate">
      <span className="flow-index">01</span><div><h3>HCPG 确定性检查</h3>
        <p>{receipt.deterministic === 'BLOCKED' ? '强制检查已阻断，本次不再运行模型审查。' : '依据可信披露历史检查当前候选释放。'}</p></div>
      <Verdict state={receipt.deterministic}/>
    </div>
    <div className="evidence-models"><div className="flow-label"><span className="flow-index">02</span>模型审查意见</div>
      <div className="review-pair">{reviews.map(([title, detail, state]) => <article key={title} className={idle.has(state) ? 'stage-idle' : ''}>
        <h3>{title}</h3><p>{detail}</p><Verdict state={state}/>
      </article>)}</div>
    </div>
    <div className="evidence-gate">
      <span className="flow-index">03</span><div><h3>EvidenceVerifier 可信核验</h3><p>按可信证据核验已提出的主张。</p></div>
      <Verdict state={receipt.verification}/>
    </div>
  </div>
}

export function PrivacyCenter() {
  const [history, setHistory] = useState<History | null>(null)
  const [error, setError] = useState('')
  const [conversation, setConversation] = useState('')
  const [selected, setSelected] = useState('')
  useEffect(() => { api<History>('/history').then(setHistory).catch(e => setError(message(e))) }, [])
  const rows = (history?.items ?? []).flatMap(task => task.steps.flatMap(step =>
    [step.receipt, ...(step.replacements ?? [])].flatMap((row, index) => row?.privacy ? [{
      key: [task.id, step.index, index].join(':'), id: task.id, conversation: task.conversation,
      title: index ? row.title + ' · 安全替代' : operationText(step.plan),
      scope: index ? null : filterText(step.plan), row, receipt: row.privacy,
    }] : []))).sort((a, b) => b.row.created - a.row.created)
  const conversations = [...new Set(rows.map(row => row.conversation))]
  const visible = conversation ? rows.filter(row => row.conversation === conversation) : rows
  const active = visible.find(row => row.key === selected) ?? visible[0]
  return <div className="desk">
    <DeskHeading icon="shield" section="可信披露 / PRIVACY" title="跨会话隐私防护"
      description="沿时间线核对多轮披露，查看每次可信检查如何决定交付。"/>
    <Notice error={error}/>
    {!history && !error && <div className="desk-loading"><Spin/></div>}
    {history && <>
      <section className="privacy-observatory" aria-label="当前网页可见回执汇总">
        <div className="observatory-label"><span className="feature-symbol"><Glyph name="shield" size={24}/></span>
          <div><span className="eyebrow">EVCG · HCPG</span><h2>可信披露观测</h2></div></div>
        <div className="insight-strip privacy-strip">
        <div><Glyph name="link"/><span>有回执的会话</span><strong>{conversations.length}</strong></div>
        <div><Glyph name="check"/><span>已交付步骤</span><strong>{rows.filter(x => x.row.status === 'RELEASED').length}</strong></div>
        <div><Glyph name="shield"/><span>未释放步骤</span><strong>{rows.filter(x => x.row.status === 'NOT_RELEASED').length}</strong></div>
          <p>统计范围为当前网页可见的签名回执。新会话沿用同一可信披露账本。</p>
        </div>
      </section>
      {rows.length === 0 ? <CleanCard className="desk-empty">
        <span className="desk-emblem"><Glyph name="shield" size={24}/></span>
        <h2>尚无可信披露回执</h2><p>完成任务后，可在此查看跨会话关联和实际释放决定。</p>
        <Button type="primary" href="#workbench">前往智能任务工作台</Button>
      </CleanCard> : <div className="privacy-workspace" data-testid="privacy-receipts">
        <CleanCard className="disclosure-rail">
          <div className="panel-heading"><div><h2>披露时间线</h2><p>最新在前 · {visible.length} 条回执</p></div></div>
          <Select aria-label="筛选披露会话" value={conversation} onChange={value => { setConversation(value); setSelected('') }}
            options={[{value: '', label: '全部会话'}, ...conversations.map(value => ({value, label: '会话 ' + value.slice(-8)}))]}/>
          <ol className="disclosure-list">{visible.map(item => <li key={item.key}>
            <button type="button" className="disclosure-event" aria-pressed={active?.key === item.key} onClick={() => setSelected(item.key)}>
              <span className="disclosure-dot" aria-hidden="true"/>
              <span className="disclosure-title">{item.title}</span>
              <Status state={item.row.status}/>
              {item.scope && <span className="disclosure-scope">{item.scope}</span>}
              <small>会话 {item.conversation.slice(-8)} · {dateLabel(item.row.created)}</small>
            </button>
          </li>)}</ol>
        </CleanCard>
        {active && <CleanCard className="privacy-inspector" data-testid="privacy-inspector">
          <div className="panel-heading"><div><span className="eyebrow">SIGNED RECEIPT</span><h2>{active.title}</h2>
            <p>{active.scope && active.scope + " · "}会话 {active.conversation.slice(-8)} · {dateLabel(active.row.created)}</p></div><Verdict state={active.receipt.decision}/></div>
          <PrivacyStages receipt={active.receipt}/>
          <div className="release-footer"><span><Glyph name="shield" size={15}/> 可信释放决定 <strong>{labels[active.receipt.decision]}</strong></span>
            <a href={'#task/' + active.id}>查看原任务 <Glyph name="arrow" size={14}/></a></div>
          <p className="inspector-note">模型意见供核验。页面只展示受信 API 提供的状态与批准信息。</p>
        </CleanCard>}
      </div>}
    </>}
  </div>
}
