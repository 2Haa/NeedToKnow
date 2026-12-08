import {useEffect, useState} from 'react'
import {Button, Drawer, Input, Select, Spin} from 'antd'
import {api} from './api'
import type {History, Receipt, Task} from './api'
import {dateLabel, DeskHeading, filterText, Glyph, Notice, operationText, stateLabel, Status} from './ui'
import {CleanCard} from './clean'
import {message} from './workbench'

const title = (task: Task) => task.steps.map(step => operationText(step.plan)).join(' · ') || '任务规划'
const releaseDecision = {ALLOW: '允许交付', DENY: '拒绝释放', REVIEW: '待进一步核验'}
function AuditEvents({receipt}: {receipt: Receipt}) {
  return <div className="audit-event-group">
    <div className="audit-step-status"><strong>{receipt.title}</strong><Status state={receipt.status}/></div>
    {receipt.privacy && <p className="audit-proof"><Glyph name="shield" size={15}/>
      HCPG {receipt.privacy.deterministic === 'BLOCKED' ? '已阻断' : '确定性检查通过'} · {releaseDecision[receipt.privacy.decision]}</p>}
    <ul>{receipt.events.map((event, index) => <li key={index}>
      <span>{event.stage}</span><small>{stateLabel(event.state)} · {dateLabel(event.at)}</small>
    </li>)}</ul>
    {receipt.elapsed_ms != null && <small>受信 HTTP 耗时 {receipt.elapsed_ms} ms</small>}
  </div>
}

export function Records() {
  const [records, setRecords] = useState<History | null>(null)
  const [error, setError] = useState('')
  const [state, setState] = useState('')
  const [search, setSearch] = useState('')
  const [inspected, setInspected] = useState<Task | null>(null)
  useEffect(() => { api<History>('/history').then(setRecords).catch(e => setError(message(e))) }, [])
  const items = [...(records?.items ?? [])].sort((a, b) => b.created - a.created)
  const states = [...new Set(items.map(item => item.status))]
  const term = search.trim().toLowerCase()
  const visible = items.filter(item => (!state || item.status === state) &&
    [title(item), item.id.slice(-8), item.conversation.slice(-8)].some(value => value.toLowerCase().includes(term)))
  return <div className="desk">
    <DeskHeading icon="record" section="任务审计 / ACTIVITY" title="任务与隐私记录"
      description="按状态检索可见任务，逐步核对授权、复核、释放与安全替代事件。"/>
    <Notice error={error}/>
    {!records && !error && <div className="desk-loading"><Spin/></div>}
    {records && <>
      <div className="audit-summary" aria-label="网页可见任务概况">
        <div><Glyph name="record"/><span>可见任务</span><strong>{items.length}</strong></div>
        <div><Glyph name="clock"/><span>有待复核步骤</span><strong>{items.filter(item => item.steps.some(step => step.status === 'PENDING_REVIEW')).length}</strong></div>
        <div><Glyph name="check"/><span>全部步骤获批的任务</span><strong>{items.filter(item => item.status === 'RELEASED').length}</strong></div>
      </div>
      <CleanCard className="audit-board">
        <div className="audit-toolbar"><div><span className="eyebrow">WORKSPACE ACTIVITY</span><h2>任务日志</h2>
          <p aria-live="polite">显示 {visible.length} / {items.length} 项任务</p></div>
          <div className="audit-filters">
            <Input aria-label="搜索任务" placeholder="搜索指标、任务或会话编号" value={search} allowClear
              onChange={event => setSearch(event.target.value)} prefix={<Glyph name="record" size={15}/>}/>
            <Select aria-label="筛选任务状态" value={state} onChange={setState}
              options={[{value: '', label: '全部状态'}, ...states.map(value => ({value, label: stateLabel(value)}))]}/>
          </div>
        </div>
        {visible.length ? <div className="table-wrap audit-table-wrap"><table className="audit-table">
          <thead><tr><th scope="col">任务与步骤</th><th scope="col">会话</th><th scope="col">状态</th><th scope="col">创建时间</th><th scope="col">操作</th></tr></thead>
          <tbody>{visible.map(item => <tr key={item.id}>
            <td><strong>{title(item)}</strong><small>任务 {item.id.slice(-8)} · {item.steps.length} 个步骤
              {item.steps.some(step => step.receipt?.review) && ' · 含独立复核'}
              {item.steps.some(step => step.replacements?.length) && ' · 有安全替代'}</small></td>
            <td><code>{item.conversation.slice(-8)}</code></td><td><Status state={item.status}/></td>
            <td>{dateLabel(item.created)}</td>
            <td><div className="audit-actions"><button type="button" onClick={() => setInspected(item)}>明细</button>
              <a href={'#task/' + item.id}>查看任务</a></div></td>
          </tr>)}</tbody>
        </table></div> : <div className="audit-empty">
          <span className="desk-emblem"><Glyph name="record" size={24}/></span>
          <h3>{items.length ? '没有匹配的任务' : '尚无网页任务'}</h3>
          <p>{items.length ? '尝试清除搜索和状态条件。' : '在工作台提交方案后，可在此核对任务的受信回执。'}</p>
          {items.length ? <Button onClick={() => { setSearch(''); setState('') }}>清除筛选</Button> : <Button href="#workbench">前往智能任务</Button>}
        </div>}
      </CleanCard>
      <div className="audit-sources">
        <details className="panel"><summary>后端可信审计与旧版回执</summary>
          <p>完整可信审计由具备相应授权的独立审计身份访问。</p>
          {records.legacy.length > 0 && <div className="table-wrap"><table><thead><tr><th>步骤</th><th>状态</th><th>时间</th></tr></thead>
            <tbody>{records.legacy.map((row, index) => <tr key={index}><td>{row.title}</td><td><Status state={row.status}/></td>
              <td>{dateLabel(row.created)}</td></tr>)}</tbody></table></div>}
        </details>
        {records.historical_v3 && <details className="panel"><summary>冻结实验参考</summary>
          <p>V3 严格验收 · 合成数据 · 历史离线指标</p>
          <p>规划正确 {records.historical_v3.planning_correct}/{records.historical_v3.planning_total}
            {' · '}常规任务 {records.historical_v3.normal_completed}/{records.historical_v3.normal_total}</p></details>}
      </div>
    </>}
    <Drawer title="任务审计明细" open={!!inspected} size="large" onClose={() => setInspected(null)}>
      {inspected && <div className="audit-detail"><div className="panel-heading"><div><h2>{title(inspected)}</h2>
        <p>任务 {inspected.id.slice(-8)} · 会话 {inspected.conversation.slice(-8)} · {dateLabel(inspected.created)}</p></div>
        <Status state={inspected.status}/></div>
        {inspected.steps.length === 0 && <p className="inline-empty">此任务没有已执行的步骤回执。</p>}
        <ol className="audit-step-list">{inspected.steps.map(step => <li key={step.index}>
          <div className="audit-step-status"><strong>{operationText(step.plan)}</strong><Status state={step.status}/></div>
          <p>{filterText(step.plan)}</p>
          {step.receipt && <AuditEvents receipt={step.receipt}/>}
          {step.replacements?.map((receipt, index) => <AuditEvents receipt={receipt} key={index}/>)}
        </li>)}</ol>
        <Button href={'#task/' + inspected.id}>打开原任务</Button>
      </div>}
    </Drawer>
  </div>
}
