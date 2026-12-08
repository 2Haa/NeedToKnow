import {useEffect, useRef, useState} from 'react'
import type {FormEvent} from 'react'
import {Button, Checkbox, Input, Spin} from 'antd'
import {api} from './api'
import type {ApprovedReport, Artifact, Health, Session, Task, Update} from './api'
import {DeskHeading, DraftTable, Glyph, Notice, paths, Process, reasons, Status, StepReceipt, taskMessage} from './ui'
import {CleanCard} from './clean'

const examples = [
  ['人数与平均年龄', '请统计全体合成患者的人数和平均年龄。'],
  ['科室统计', '请统计心内科合成患者人数。'],
  ['BERT 隐私推理', '在合成数据集 D1 上使用 BERT 进行二方隐私推理。'],
  ['安全摘要', '统计全体合成患者人数并给出安全摘要'],
  ['安全替代演示', '请统计内分泌科 2026-08-26 的合成患者疾病分布。'],
]
const confirmed = {confirmed: true}
const coverageText: Record<string, string> = {
  EXACT_MEMBERSHIP_REQUIRED: '请提供可验证的具体成员定义。仅指定人数不会改为全集统计。',
  DATASET_SCOPE_REQUIRED: '请明确推理的数据范围，例如合成数据集 D1。',
  MODEL_REQUIRED: '请明确模型，例如 BERT 或 GPT-2。',
  MODEL_NOT_IN_CATALOG: '所请求模型不在可信目录内。',
  INFERENCE_SCOPE_UNSUPPORTED: '推理工具无法核验这些筛选或互斥条件。',
  CONFLICTING_SECURITY: '二方计算要求和允许明文的条件冲突。',
  ALIAS_AMBIGUOUS: '请用一个明确的登记别名或一个病例引用。',
  ALIAS_UNVERIFIED: '本次没有核验到明确的登记别名，请重新描述。',
}
function downloadReport(report: ApprovedReport) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: 'application/json'}))
  const link = document.createElement('a')
  link.href = url
  link.download = 'medshield-approved-report.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}
export const message = (error: unknown) => error instanceof Error ? error.message : '当前操作未完成。'

export function Context({session, health}: {session: Session; health: Health | null}) {
  return <CleanCard className="context">
    <div className="panel-heading"><div><h2>执行环境</h2><p>{session.display_name} · 本地合成部署</p></div></div>
    <div className="context-row"><span>FastAPI 可信服务</span>{health ? <Status state={health.trusted}/> : <small>检测中</small>}</div>
    {session.role === 'workspace' && <div className="context-row"><span>本地 {health?.model_id ?? 'Qwen3:4b'}</span>
      {health ? <Status state={health.model === 'READY' ? 'READY' : 'MODEL_UNAVAILABLE'}/> : <small>检测中</small>}</div>}
    <div className="context-row"><span>数据模式</span><span className="context-value">合成研究快照 D1</span></div>
  </CleanCard>
}

export function Workbench({session, health, taskId}: {session: Session; health: Health | null; taskId?: string}) {
  const [goal, setGoal] = useState('')
  const [synthetic, setSynthetic] = useState(false)
  const [privateOnly, setPrivateOnly] = useState(false)
  const [trusted, setTrusted] = useState(true)
  const [alternative, setAlternative] = useState(false)
  const [task, setTask] = useState<Task | null>(null)
  const [results, setResults] = useState<Record<string, Artifact>>({})
  const [report, setReport] = useState<{task: string; value: ApprovedReport} | null>(null)
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const newPlan = useRef('')

  useEffect(() => {
    if (!taskId) return
    let active = true
    setChecked(false)
    api<Task>('/plans/' + taskId).then(item => {
      if (active) setTask(current => current?.id === item.id ? current : item)
    }).catch(e => { if (active) setError(message(e)) })
    return () => { active = false }
  }, [taskId])

  async function propose(event: FormEvent) {
    event.preventDefault()
    if (busy || !synthetic || !goal.trim()) return
    setError('')
    setBusy('planning')
    try {
      const next = await api<Task>('/plans', session.csrf, {
        goal: goal.trim(), synthetic: true, privacy_required: privateOnly,
        trusted_statistics: trusted, alternatives_allowed: alternative,
      })
      newPlan.current = next.id
      setTask(next)
      setResults({})
      setReport(null)
      setChecked(false)
      location.hash = 'task/' + next.id
    } catch (e) { setError(message(e)) }
    finally { setBusy('') }
  }

  async function dispatch(suffix: string) {
    if (!task || busy || taskId && taskId !== task.id) return
    setError('')
    setBusy('execution')
    try {
      const update = await api<Update>('/plans/' + task.id + suffix, session.csrf, confirmed)
      setTask(update.task)
      setResults(current => ({...current, ...update.results}))
      if (update.report) setReport({task: update.task.id, value: update.report})
    } catch (e) {
      setError(message(e) + ' 请读取原任务状态，避免重复提交。')
      try { setTask(await api<Task>('/plans/' + task.id)) } catch { /* Keep the visible task. */ }
    } finally { setBusy('') }
  }

  async function startConversation() {
    if (busy) return
    setBusy('conversation')
    setError('')
    try {
      await api('/conversation', session.csrf, confirmed)
      setTask(null)
      setResults({})
      setReport(null)
      setChecked(false)
      setGoal('')
      location.hash = 'workbench'
    } catch (e) { setError(message(e)) }
    finally { setBusy('') }
  }

  const online = health?.model === 'READY' && health.trusted === 'READY'
  const act = (action: string, id: string, option?: string) =>
    void dispatch('/steps/' + id + '/' + action + (option ? '/' + option : ''))

  const showTask = task && (!taskId || task.id === taskId)
  useEffect(() => {
    if (showTask && task.id === newPlan.current) {
      newPlan.current = ''
      document.getElementById('work-task')?.scrollIntoView({block: 'start'})
    }
  }, [task, showTask])

  const phase = !showTask ? 0 : task.steps.some(step => step.receipt) ? 2 : 1
  return <div className="desk work-desk">
    <DeskHeading icon="task" section="安全编排 / WORKSPACE" title="智能任务工作台"
      description="描述合成医疗任务，核对计划，再通过可信流程取得获批结果。"
      actions={<div className="desk-action-group">
        {showTask && <Button onClick={() => document.getElementById('goal')?.focus()} disabled={!!busy}>返回输入</Button>}
        <Button icon={<Glyph name="plus" size={16}/>} onClick={startConversation} disabled={!!busy}>新建会话</Button>
      </div>}/>
    <ol className="task-stages" aria-label="当前任务阶段">
      {['描述任务', '核对执行方案', '查看可信回执'].map((label, index) => <li key={label} aria-current={phase === index ? 'step' : undefined}>
        <span>0{index + 1}</span>{label}{index < 2 && <Glyph name="arrow" size={15}/>}
      </li>)}
    </ol>
    <div className={showTask ? "work-columns" : "work-columns work-start"}>
      <div className="work-primary">
        <Notice error={error}/>
        {showTask && <CleanCard className="task-panel" id="work-task" data-testid="task-panel">
          <div className="panel-heading result-heading"><div><span className="eyebrow">{task.status === 'WAITING_CONFIRMATION' ? '02 / PLAN REVIEW' : '03 / VERIFIED OUTCOME'}</span>
            <h2>{task.status === 'WAITING_CONFIRMATION' ? '执行方案' : '任务结果'}</h2>
            <p>{task.source === 'REAL_LOCAL_QWEN' ? '本地 Qwen 提案 · 确定性校验' : '任务输入检查'}</p></div><Status state={task.status}/></div>
          {taskMessage(task.status) && <p className="muted">{taskMessage(task.status)}</p>}
          {task.coverage && <div className="coverage" data-testid="task-coverage">
            <span>语义覆盖</span><strong>{task.coverage.executable ? '已核验' : '尚不可执行'}</strong>
            {task.coverage.reason_codes.map(code => coverageText[code] && <p key={code}>{coverageText[code]}</p>)}
          </div>}
          {report?.task === task.id && <section className="approved-report" data-testid="approved-report">
            <div className="panel-heading"><div><h3>已批准的统计摘要</h3><p>仅包含本次获批工件</p></div>
              <Button size="small" onClick={() => downloadReport(report.value)}>下载报告</Button></div>
            <dl>{report.value.facts.map(fact => <div key={fact.fact_ref}><dt>{fact.label}</dt><dd>{fact.value}</dd></div>)}</dl>
          </section>}
          {task.steps.length > 0 && <>
            {task.status === 'WAITING_CONFIRMATION' && <DraftTable steps={task.steps.map(s => s.plan)}/>}
            {task.status === 'WAITING_CONFIRMATION' && task.steps.some(s => s.plan.route.checks.length > 0) && <details className="details"><summary>计算路径筛选依据</summary>
              {task.steps.flatMap(s => s.plan.route.checks).map((check, i) => <p key={i}>
                <strong>{paths[check.algorithm_id] ?? check.algorithm_id}</strong> · {check.reasons.map(r => reasons[r] ?? r).join('；') || '满足能力筛选'}
              </p>)}</details>}
            {task.status === 'WAITING_CONFIRMATION' ?
              <div className="confirm-row"><Checkbox checked={checked} onChange={e => setChecked(e.target.checked)}>我已核对范围、目的与计算要求</Checkbox>
                <Button type="primary" disabled={!checked || !!busy || health?.trusted !== 'READY'} loading={busy === 'execution'} onClick={() => dispatch('/confirm')}>确认并申请执行</Button></div> :
              <div className="receipts">{task.steps.map(s => s.receipt ?
                <StepReceipt key={task.id + ':' + s.index} row={s.receipt} artifact={s.receipt.id ? results[s.receipt.id] : undefined}
                  replacements={s.replacements} results={results} busy={!!busy} act={act}/> :
                <p key={s.index}>步骤 {s.index} <Status state={s.status}/></p>)}</div>}
            {task.status !== 'WAITING_CONFIRMATION' && <details className="details plan-archive">
              <summary>核对原执行方案</summary><DraftTable steps={task.steps.map(s => s.plan)}/>
            </details>}
          </>}
          {busy === 'execution' && <p className="execution-progress" aria-live="polite"><Spin size="small"/> 等待可信服务回执</p>}
        </CleanCard>}
        <CleanCard className="compose platform-composer"><form className="composer-layout" onSubmit={propose}>
          <div className="composer-main">
            <div className="panel-heading composer-title"><div><span className="eyebrow">01 / TASK REQUEST</span>
              <h2>描述你的医疗数据任务</h2><p>用自然语言写明指标、数据范围和计算要求。</p></div>
              <span className="source-token"><Glyph name="spark" size={15}/> 本地 Qwen</span></div>
            <label className="visually-hidden" htmlFor="goal">任务描述</label>
            <Input.TextArea id="goal" value={goal} onChange={e => setGoal(e.target.value)} maxLength={2000}
              placeholder="例如，请统计全体合成患者的人数和平均年龄。" rows={4} disabled={!!busy}/>
            <div className="examples" aria-label="示例任务"><span>快速填入</span>
              {examples.map(([title, value]) => <button type="button" key={title} onClick={() => setGoal(value)} disabled={!!busy}>{title}</button>)}
            </div>
          </div>
          <div className="composer-controls">
            <details className="options" open>
              <summary>计算与交付偏好</summary>
              <div className="option-grid">
                <Checkbox checked={privateOnly} onChange={e => setPrivateOnly(e.target.checked)} disabled={!!busy}>必须使用二方隐私计算</Checkbox>
                <Checkbox checked={trusted && !privateOnly} onChange={e => setTrusted(e.target.checked)} disabled={privateOnly || !!busy}>允许受信统计路径</Checkbox>
                <Checkbox checked={alternative} onChange={e => setAlternative(e.target.checked)} disabled={!!busy}>可提出需重新确认的安全替代</Checkbox>
              </div>
            </details>
            <div className="compose-footer">
              <Checkbox checked={synthetic} onChange={e => setSynthetic(e.target.checked)} disabled={!!busy}>我确认任务仅涉及合成数据</Checkbox>
              <Button htmlType="submit" type="primary" size="large" loading={busy === 'planning'} disabled={!!busy || !goal.trim() || !synthetic || !online}>
                生成执行方案 <Glyph name="arrow" size={16}/>
              </Button>
            </div>
          </div>
        </form></CleanCard>
      </div>
      <aside className="work-side">
        <Process task={showTask ? task : null} planning={busy === 'planning'}/>
        <Context session={session} health={health}/>
      </aside>
    </div>
  </div>
}
