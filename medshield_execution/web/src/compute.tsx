import {useEffect, useState} from 'react'
import {Button, Spin} from 'antd'
import {api} from './api'
import type {Capability, History} from './api'
import {dateLabel, DeskHeading, Glyph, Notice, operations, paths, reasons, Status} from './ui'
import {CleanCard} from './clean'
import {message} from './workbench'

const formats: Record<string, string> = {
  AUTHORIZED_DATA_REFERENCE: '已授权的数据引用',
  APPROVED_ARTIFACT: '已批准工件',
  UNCONNECTED_OPAQUE_SECRET_SHARE_HANDLE: '份额句柄 · 待联调',
  UNCONNECTED_APPROVED_RESULT_HANDLE: '输出句柄 · 待联调',
}
const format = (value: string) => formats[value] ?? value
const capabilityName = (id: string) => paths[id] ?? id
const measures = (item: Capability) => item.benchmark
  ? `P95 ${item.benchmark.p95_ms} ms · 峰值内存 ${item.benchmark.peak_memory_bytes} B · 通信 ${item.benchmark.communication_bytes} B`
  : '暂无已核验实测'

export function Capabilities() {
  const [items, setItems] = useState<Capability[] | null>(null)
  const [history, setHistory] = useState<History | null>(null)
  const [error, setError] = useState('')
  const [historyError, setHistoryError] = useState('')
  useEffect(() => {
    api<{items: Capability[]}>('/capabilities').then(value => setItems(value.items)).catch(e => setError(message(e)))
    api<History>('/history').then(setHistory).catch(e => setHistoryError(message(e)))
  }, [])
  const crypto = (items ?? []).filter(item => item.algorithm_id !== 'trusted_http_statistics')
  const trusted = items?.find(item => item.algorithm_id === 'trusted_http_statistics')
  const lastCheck = [...(history?.items ?? [])].sort((a, b) => b.created - a.created)
    .flatMap(task => task.steps.map(step => ({task, step, route: step.receipt?.route ?? step.plan.route})))
    .find(item => item.route.checks.length > 0)
  const criteria: {label: string; read: (item: Capability) => string}[] = [
    {label: '接入与核验', read: item => [
      item.installed ? '已安装' : '待安装',
      item.executable ? '可运行' : '待验证执行',
      item.verified ? '已核验' : '待可信核验',
    ].join(' · ')},
    {label: '算法版本', read: item => item.version ?? '待提供'},
    {label: '模型与操作', read: item => [...item.models, ...item.operations.map(op => operations[op] ?? op)].join(' · ') || '待验证'},
    {label: '输入与输出', read: item => format(item.input_format) + ' → ' + format(item.output_format)},
    {label: '安全边界', read: item => item.verified ? [item.security_boundary, item.threat_model,
      item.security_bits !== null ? item.security_bits + ' 位' : null].filter(Boolean).join(' · ') : '待核验安全证据'},
    {label: '数值精度', read: item => item.max_absolute_error === null ? '待验证' : '最大绝对误差 ' + item.max_absolute_error},
    {label: '性能证据', read: measures},
  ]
  return <div className="desk">
    <DeskHeading icon="chip" section="能力与调度 / COMPUTE" title="隐私计算中心"
      description="横向核对算法能力，并查看真实任务在安全、精度和版本要求下的筛选结果。"
      actions={<Button href="#workbench" icon={<Glyph name="task" size={16}/>}>发起计算任务</Button>}/>
    <Notice error={error}/>
    {!items && !error && <div className="desk-loading"><Spin/></div>}
    {items && <div className="compute-workspace">
      <CleanCard className="compute-matrix">
        <div className="panel-heading"><div><span className="eyebrow">TWO-PARTY COMPUTE</span><h2>双引擎能力对照</h2>
          <p>能力由真实适配器登记，空缺项保留待验证状态。</p></div><span className="panel-icon"><Glyph name="chip"/></span></div>
        {crypto.length ? <div className="table-wrap"><table className="matrix-table">
          <thead><tr><th scope="col">资格条件</th>{crypto.map(item => <th scope="col" key={item.algorithm_id}>
            <div className="capability"><strong>{capabilityName(item.algorithm_id)}</strong><Status state={item.availability}/></div>
          </th>)}</tr></thead>
          <tbody>{criteria.map(({label, read}) => <tr key={label}><th scope="row">{label}</th>
            {crypto.map(item => <td key={item.algorithm_id}>{read(item)}</td>)}</tr>)}</tbody>
        </table></div> : <p className="inline-empty">可信目录未返回二方执行器登记。</p>}
      </CleanCard>
      <aside className="compute-side">
        <CleanCard className="route-inspector">
          <div className="panel-heading"><div><span className="eyebrow">TASK QUALIFICATION</span><h2>最近一次资格筛选</h2></div>
            <span className="panel-icon"><Glyph name="record"/></span></div>
          <Notice error={historyError}/>
          {!history && !historyError && <Spin/>}
          {history && !lastCheck && <p className="inline-empty">还没有二方计算筛选记录。可在工作台发起 BERT 二方隐私推理方案。</p>}
          {lastCheck && <>
            <div className="route-status"><strong>{lastCheck.step.plan.model?.toUpperCase() ?? '二方隐私计算'}</strong>
              <Status state={lastCheck.route.status}/><small>{lastCheck.step.receipt?.route ? '步骤回执' : '计划筛选'} · {dateLabel(lastCheck.task.created)}</small></div>
            <ul className="eligibility-list">{lastCheck.route.checks.map(check => <li key={check.algorithm_id}>
              <strong>{capabilityName(check.algorithm_id)}</strong>
              <p>{check.reasons.map(reason => reasons[reason] ?? reason).join('；') || '满足当前筛选条件'}</p>
            </li>)}</ul>
            <a href={'#task/' + lastCheck.task.id}>查看筛选任务 <Glyph name="arrow" size={14}/></a>
          </>}
        </CleanCard>
        {trusted && <CleanCard className="trusted-path">
          <div className="panel-heading"><div><h2>受信统计路径</h2><p>{trusted.version} · {trusted.security_boundary === 'TRUSTED_HTTP_HCPG' ? '受信 HTTP 与 HCPG' : trusted.security_boundary}</p></div>
            <Status state={trusted.availability}/></div>
          <p>{trusted.operations.map(op => operations[op] ?? op).join(' · ')}</p>
          <p className="muted">要求二方计算的任务仍绑定原计算要求。</p>
        </CleanCard>}
      </aside>
    </div>}
  </div>
}
