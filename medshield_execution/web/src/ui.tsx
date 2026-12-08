import {Alert, Button, Checkbox} from 'antd'
import {useState} from 'react'
import type {ReactNode} from 'react'
import type {Artifact, DraftStep, Receipt, Selection, Task} from './api'

export const operations: Record<string, string> = {
  count: '患者人数', mean: '平均值', sum: '求和', histogram: '疾病分布',
  fact: '病例事实', patient: '诊疗字段', membership: '群体成员关系', inference: '隐私推理',
}
export const fields: Record<string, string> = {
  age: '年龄', glucose_mg_dl: '血糖', department: '科室', age_band: '年龄段', visit_week: '就诊周',
  disease_label: '疾病标签', month: '月份', visit_date: '日期', tags: '群体标签', exclude_protected: '排除受保护组',
  research: '科研统计', privacy_evaluation: '隐私评估', treatment: '合成病例诊疗',
}
export const paths: Record<string, string> = {
  trusted_http_statistics: '可信统计', bumblebee_baseline: 'BumbleBee 原版', bumblebee_lightweight: '轻量化 BumbleBee',
}
export const reasons: Record<string, string> = {
  INPUT_FORMAT_NOT_VALIDATED: '输入保护句柄未验证', UNAVAILABLE: '未接入已核验的执行器', TASK_NOT_VALIDATED: '任务或模型尚未验证',
  SECURITY_NOT_VALIDATED: '缺少对应的安全证据', ACCURACY_NOT_VALIDATED: '缺少满足要求的精度证据',
  MATCHING_BENCHMARK_REQUIRED: '缺少与版本和负载匹配的实测数据',
}
const states: Record<string, [string, string, string?]> = {
  READY: ['已就绪', 'good'], OFFLINE: ['离线', 'danger'], PLANNED: ['已规划', 'neutral'],
  WAITING_CONFIRMATION: ['待确认方案', 'warn', '请核对指标、范围、任务目的与计算要求，然后确认提交。'],
  PARTIALLY_COMPLETED: ['部分完成', 'warn', '部分步骤已取得获批结果，请逐步查看其余步骤。'],
  PENDING_REVIEW: ['待独立复核', 'warn', '请在独立复核窗口处理申请，然后继续原步骤。'],
  RELEASED: ['已获准交付', 'good'], NOT_RELEASED: ['结果未获释放', 'danger', '可信流程没有交付此步骤的结果。可查看回执，或在支持时请求安全替代。'],
  ALGORITHM_UNAVAILABLE: ['所需算法未接入', 'warn', '当前无满足要求的二方计算路径。此步骤不会改走普通统计。'],
  EXECUTION_UNCERTAIN: ['交付状态待核实', 'warn', '可读取原任务状态。只有提供继续入口的步骤才可以沿用原请求。'],
  UNCERTAIN: ['交付状态待核实', 'warn'], CLARIFY: ['需要澄清', 'warn', '请补充明确的指标、群体、日期或所需模型。'],
  INVALID_PLAN: ['方案未通过校验', 'danger', '请核对指标、数据范围与权限表述，然后重新描述任务。'],
  INVALID_INPUT: ['任务描述无效', 'danger'], UNSUPPORTED: ['当前任务类型未支持', 'warn'],
  MODEL_UNAVAILABLE: ['本地模型不可用', 'danger', '请检查本机 Ollama 与锁定的 Qwen3:4b。'],
  APPROVED: ['已批准', 'good'], REJECTED: ['已拒绝', 'danger'], CONSUMED: ['已使用', 'neutral'],
  CANCELLED: ['已取消', 'neutral'], EXPIRED: ['已过期', 'danger'], ERROR: ['步骤未完成', 'danger'],
  CREATED: ['任务已创建', 'good'], CREATING: ['正在创建', 'neutral'],
  APPROVING: ['正在申请授权', 'neutral'], EXECUTING: ['正在执行', 'neutral'], CONFIRMING: ['正在确认', 'neutral'],
  UNAVAILABLE: ['待接入', 'warn'], RUNNING: ['运行中', 'neutral'], COMPLETED: ['已完成', 'good'], FAILED: ['运行失败', 'danger'],
}
export function stateLabel(state: string) { return states[state]?.[0] ?? state }
export function taskMessage(state: string) { return states[state]?.[2] }
export function Status({state}: {state: string}) {
  const [name, tone] = states[state] ?? [state, 'neutral']
  return <span className={'status status-' + tone} data-state={state}><i/>{name}</span>
}
export function dateLabel(stamp: number) { return new Date(stamp * 1000).toLocaleString('zh-CN', {hour12: false}) }
export function filterText(selection: Selection) {
  if (selection.operation === "inference") return "合成数据集 D1"
  const values = Object.entries(selection.filters).map(([key, value]) =>
    (fields[key] ?? key) + ' ' + (value === 'true' ? '是' : value))
  if (selection.entity) values.unshift('合成病例 ' + selection.entity)
  return values.join(' · ') || '全体合成患者'
}
export function operationText(step: Selection) {
  const label = operations[step.operation] ?? step.operation
  return ['mean', 'sum', 'fact', 'patient'].includes(step.operation) && step.field
    ? (fields[step.field] ?? step.field) + label : label
}
export function Glyph({name, size = 18}: {name: string; size?: number}) {
  const items: Record<string, React.ReactNode> = {
    task: <><rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 9h8m-8 4h6m-6 4h3"/></>,
    record: <path d="M5 4h14v16H5zM8 8h8m-8 4h8m-8 4h5"/>,
    clock: <><circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/></>,
    link: <><path d="m9 15 6-6m-7 8-1 1a3 3 0 0 1-4-4l4-4a3 3 0 0 1 4 0m2 4a3 3 0 0 0 4 0l4-4a3 3 0 0 0-4-4l-1 1"/></>,
    spark: <path d="M12 2l2.6 7.4L22 12l-7.4 2.6L12 22l-2.6-7.4L2 12l7.4-2.6L12 2Z"/>,
    chip: <><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/></>,
    arrow: <path d="M5 12h14m-6-6 6 6-6 6"/>,
    external: <path d="M13 5h6v6m0-6-9 9m7-1v6H5V7h6"/>,
    shield: <><path d="M12 2 4 5v6c0 5 3 8 8 11 5-3 8-6 8-11V5z"/><path d="m8.5 11.5 2.2 2.2 4.8-5"/></>,
    check: <path d="m5 12 4 4L19 6"/>, plus: <path d="M12 5v14M5 12h14"/>,
    refresh: <path d="M20 10a8 8 0 1 0-1.6 7.5M20 4v6h-6"/>,
  }
  return <svg aria-hidden="true" viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor"
    strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">{items[name]}</svg>
}
export function DeskHeading({icon, section, title, description, actions}: {
  icon: string; section: string; title: string; description: string; actions?: ReactNode
}) {
  return <header className="desk-heading">
    <div className="desk-identity">
      <span className="desk-emblem"><Glyph name={icon} size={24}/></span>
      <div><p className="eyebrow">{section}</p><h1>{title}</h1><p className="desk-description">{description}</p></div>
    </div>
    {actions && <div className="desk-actions">{actions}</div>}
  </header>
}

export function Process({task, planning}: {task: Task | null; planning: boolean}) {
  const receipts = task?.steps.flatMap(step => [step.receipt, ...(step.replacements ?? [])]) ?? []
  const has = (predicate: (r: Receipt) => boolean) => receipts.some(row => row && predicate(row))
  const cleared = has(row => row.events.some(e => e.state === 'APPROVED'))
  const review = has(row => row.status === 'PENDING_REVIEW')
  const ran = has(row => row.events.some(e => e.stage === '可信执行与 HCPG 释放' && ['RELEASED', 'NOT_RELEASED'].includes(e.state)))
  const stage = [
    {title: '任务理解', detail: planning ? '正在等待本地 Agent' : task?.source === 'REAL_LOCAL_QWEN' ? '收到本地 Qwen 提案回执' : task ? '已完成输入检查' : '等待任务描述', done: !!task},
    {title: '计划校验', detail: task?.planning === 'READY' ? '结构化参数已通过校验' : '校验指标、范围与安全要求', done: task?.planning === 'READY'},
    {title: '计算路径筛选', detail: task?.steps.length ? '候选路径已列在执行方案中' : '按任务要求检查计算能力', done: !!task?.steps.length},
    {title: '可信授权', detail: cleared ? '已收到步骤审批回执' : review ? '有步骤等待独立复核' : '确认后申请可信服务授权', done: cleared},
    {title: '隐私检查与执行', detail: ran ? '已收到可信执行路径回执' : '等待实际受信执行请求', done: ran},
    {title: '结果交付', detail: task?.status === 'RELEASED' ? '所有步骤均已取得获批回执' :
      task?.status === 'PARTIALLY_COMPLETED' ? '部分步骤已交付' : '仅呈现通过释放检查的结果', done: task?.status === 'RELEASED'},
  ]
  return <section className="panel flow task-flow" aria-label="任务流程">
    <div className="panel-heading"><div><h2>任务流程</h2><p>{task ? '按本任务回执更新' : '确认计划后执行'}</p></div>
      {task && <Status state={task.status}/>}</div>
    <ol className="timeline">{stage.map((item, index) => <li key={item.title} className={item.done ? 'done' : ''}>
      <span className="step-dot">{item.done ? <Glyph name="check" size={14}/> : String(index + 1).padStart(2, '0')}</span>
      <div><strong>{item.title}</strong><p>{item.detail}</p></div>
    </li>)}</ol>
  </section>
}
export function DraftTable({steps}: {steps: DraftStep[]}) {
  return <div className="table-wrap"><table><thead><tr><th>操作</th><th>数据范围</th><th>申请目的</th><th>候选路径</th></tr></thead>
    <tbody>{steps.map((step, index) => <tr key={index}>
      <td><strong>{operationText(step)}</strong>{step.model && <small>{step.model.toUpperCase()}</small>}</td>
      <td>{filterText(step)}<small>合成研究快照 {step.dataset}</small></td>
      <td>{fields[step.purpose] ?? step.purpose}<small>{step.approval ? '须经可信审批，按策略决定复核' : '按服务策略'}</small></td>
      <td>{step.route.algorithm_id ? paths[step.route.algorithm_id] ?? step.route.algorithm_id : '二方计算待接入'}
        <small>{step.security === 'two_party_mpc' ? '要求二方隐私计算' : '受信 HTTP · HCPG'}</small></td>
    </tr>)}</tbody></table></div>
}
export function Result({artifact}: {artifact: Artifact}) {
  if (artifact.statistic === 'histogram' && artifact.distribution) {
    return <div className="table-wrap" data-testid="approved-distribution"><table><thead><tr><th>疾病标签</th><th>人数</th></tr></thead>
      <tbody>{Object.entries(artifact.distribution).map(([key, value]) => <tr key={key}><td>{key}</td><td>{value}</td></tr>)}</tbody>
    </table><small>获批合计 {artifact.count} 人</small></div>
  }
  const raw = artifact.value
  const fraction = raw?.match(/^(-?[0-9]+)\/([1-9][0-9]*)$/)
  const approx = fraction ? Number(fraction[1]) / Number(fraction[2]) : NaN
  const value = Number.isFinite(approx) ? approx.toLocaleString('zh-CN', {maximumFractionDigits: 2}) : raw
  return <div className="result-value" data-testid="approved-result">
    <strong>{artifact.statistic === 'membership' ? (artifact.member ? '属于群体' : '不属于群体') : value}</strong>
    <span>{artifact.statistic === 'count' ? '人' : (fields[artifact.field ?? ''] ?? '')}</span>
    {fraction && Number.isFinite(approx) && <small>精确获批值 {raw}</small>}</div>
}
export function StepReceipt({row, artifact, busy, act, replacements = [], results}: {
  row: Receipt; artifact?: Artifact; busy: boolean; act: (action: string, id: string, option?: string) => void
  replacements?: Receipt[]; results: Record<string, Artifact>
}) {
  const [accept, setAccept] = useState<string | null>(null)
  const id = row.id
  const explanation = row.error ?? taskMessage(row.status)
  return <article className="receipt">
    <div className="receipt-head"><h3>{row.title}</h3><Status state={row.status}/></div>
    {artifact ? <Result artifact={artifact}/> : row.status === 'RELEASED' ? <p className="muted">历史回执记录为已交付。</p> :
      explanation && <p className="muted">{explanation}</p>}
    {row.review_ref && <div className="review-link"><code>{row.review_ref}</code>
      <a href={'http://127.0.0.1:8502/#review/' + row.review_ref} target="_blank" rel="noreferrer">打开复核单 <Glyph name="external" size={14}/></a></div>}
    {row.can_resume && id && <Button disabled={busy} onClick={() => act('resume', id)}>继续原步骤</Button>}
    {row.can_request_alternative && id && !row.alternatives?.length &&
      <Button disabled={busy} onClick={() => act('alternatives', id)}>请求安全替代方案</Button>}
    {row.alternatives?.map(item => <div className="alternative" key={item.id}><h4>安全替代方案</h4>
      <p>{filterText(item.original)} → <strong>{filterText(item.alternative)}</strong></p>
      {replacements.some(r => r.id === 'alternative-' + item.id) ? <p className="muted">已单独发起替代任务</p> :
        <><Checkbox checked={accept === item.id} onChange={e => setAccept(e.target.checked ? item.id : null)}>我确认新的范围，并重新申请授权</Checkbox>
          <Button type="primary" disabled={accept !== item.id || busy || !id} onClick={() => id && act('alternatives', id, item.id)}>确认替代任务</Button></>}
    </div>)}
    {row.privacy && <p className="receipt-security"><Glyph name="shield" size={15}/>
      <span>{row.privacy.deterministic === 'BLOCKED' ? 'HCPG 确定性阻断' : '已收到可信审查回执'}</span>
      <a href="#privacy">查看隐私防护记录</a>
    </p>}
    {row.route?.checks.length ? <details className="details"><summary>实际能力筛选</summary>
      {row.route.checks.map(check => <p key={check.algorithm_id}>{paths[check.algorithm_id]} · {check.reasons.map(reason => reasons[reason] ?? reason).join(' · ')}</p>)}
    </details> : null}
    <details className="details"><summary>查看步骤回执</summary>
      <dl><dt>技术状态</dt><dd>{row.status}</dd>{row.elapsed_ms != null && <><dt>受信 HTTP 耗时</dt><dd>{row.elapsed_ms} ms</dd></>}</dl>
      {row.events.map((e, i) => <p key={i}>{new Date(e.at * 1000).toLocaleTimeString('zh-CN')} · {e.stage} · {stateLabel(e.state)}</p>)}
    </details>
    {replacements.map((item, i) => <div className="replacement" key={item.id ?? i}><span className="eyebrow">独立替代任务</span>
      <StepReceipt row={item} artifact={item.id ? results[item.id] : undefined} busy={busy} act={act} results={results}/>
    </div>)}
  </article>
}
export function Notice({error}: {error: string}) {
  return error ? <Alert type="warning" showIcon title={error} role="alert"/> : null
}
