import {useEffect, useState} from 'react'
import {Glyph} from './ui'
import './product.css'

export type HomeSection = 'capabilities' | 'architecture' | 'scenarios'
const sections: [HomeSection, string][] = [
  ['capabilities', '核心能力'], ['architecture', '技术架构'], ['scenarios', '应用场景'],
]

export function BrandLockup({href = '#home', caption}: {href?: string; caption?: string}) {
  return <a className="product-brand" href={href} aria-label="MedShield Agent">
    <img src="/mark.svg" width="38" height="38" alt=""/>
    <span>MedShield <strong>Agent</strong>{caption && <small>{caption}</small>}</span>
  </a>
}

function HeroDiagram() {
  return <svg className="hero-diagram" viewBox="0 0 640 570" role="img" aria-labelledby="hero-graphic-title">
    <title id="hero-graphic-title">围绕可信释放边界汇聚的医学数据与隐私核验路径</title>
    <defs>
      <pattern id="brand-grid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="#7bc5bb" strokeOpacity=".16"/></pattern>
      <radialGradient id="brand-halo"><stop stopColor="#36d9ba" stopOpacity=".32"/><stop offset="1" stopColor="#0e5a65" stopOpacity="0"/></radialGradient>
      <linearGradient id="brand-rim" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#bcffea"/><stop offset=".45" stopColor="#35cbb0"/><stop offset="1" stopColor="#377a9b"/></linearGradient>
      <linearGradient id="brand-chip" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#1e6a65"/><stop offset="1" stopColor="#071e2b"/></linearGradient>
      <linearGradient id="brand-front" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#154e55"/><stop offset="1" stopColor="#081e28"/></linearGradient>
    </defs>
    <circle cx="335" cy="280" r="273" fill="url(#brand-halo)"/>
    <path d="M61 54h518v456H61z" fill="url(#brand-grid)" opacity=".6"/>
    <g fill="none" stroke="#80ebd5">
      <ellipse cx="324" cy="287" rx="265" ry="173" transform="rotate(-16 324 287)" opacity=".24"/>
      <ellipse cx="324" cy="287" rx="237" ry="151" transform="rotate(-16 324 287)" opacity=".26" strokeDasharray="2 9"/>
      <ellipse cx="325" cy="280" rx="203" ry="204" opacity=".12"/>
      <path d="M83 318h48l43-29h73m190-72h54l30-25h49M151 418h56l42-28h71m83-242h30l28-26h50" opacity=".42"/>
    </g>
    <g fill="#9af5df">
      <circle cx="83" cy="318" r="3"/><circle cx="570" cy="192" r="3"/><circle cx="151" cy="418" r="3"/><circle cx="511" cy="122" r="3"/>
      <circle cx="531" cy="349" r="3"/><circle cx="151" cy="166" r="3"/><circle cx="476" cy="455" r="2"/>
    </g>
    <g strokeLinejoin="round">
      <path d="m136 340 190-107 192 107v40L326 487 136 380z" fill="url(#brand-front)" stroke="#357674"/>
      <path d="m136 340 190-107 192 107-192 107z" fill="url(#brand-chip)" stroke="#52a6a0"/>
      <path d="m167 341 159-89 159 89-159 89z" fill="none" stroke="#56c8b2" strokeOpacity=".7" strokeDasharray="2 6"/>
      <path d="m202 326 124-70 125 70v19l-125 71-124-71z" fill="#103f4c" stroke="#43968e"/>
      <path d="m202 326 124-70 125 70-125 71z" fill="url(#brand-chip)" stroke="#6ee2c6"/>
      <path d="m251 329 75-42 75 42-75 42z" fill="#164e52" stroke="#47a998"/>
      <path d="M326 447v40m-169-118 35 20m215 24 91-51" stroke="#53aca4" fill="none"/>
      <path d="m216 399 29 17m204-7 29-16m-169 71 13 7" stroke="#7bf7dc" fill="none" strokeWidth="2.5"/>
      <path d="M327 129c31 21 62 30 99 34v66c0 66-37 105-99 141-61-36-98-75-98-141v-66c36-4 67-13 98-34z"
        fill="#061f2d" stroke="#296d74" strokeWidth="2" transform="translate(11 5)"/>
      <path d="M327 129c31 21 62 30 99 34v66c0 66-37 105-99 141-61-36-98-75-98-141v-66c36-4 67-13 98-34z"
        fill="url(#brand-chip)" stroke="url(#brand-rim)" strokeWidth="2.5"/>
      <path d="M327 149c26 15 52 23 79 28v52c0 53-30 87-79 118-48-31-78-65-78-118v-52c27-5 53-13 78-28z"
        fill="none" stroke="#68ddc8" strokeOpacity=".38" strokeDasharray="3 5"/>
      <path d="m285 243 30 30 57-65" fill="none" stroke="#052c2e" strokeWidth="16" strokeLinecap="round" transform="translate(0 4)"/>
      <path d="m285 243 30 30 57-65" fill="none" stroke="url(#brand-rim)" strokeWidth="10" strokeLinecap="round"/>
    </g>
    <g fontFamily="monospace" letterSpacing="2.2" fontSize="11" fill="#b7e8e2">
      <text x="65" y="301">AGENT PLAN</text><text x="442" y="109">EVIDENCE</text>
      <text x="469" y="456">RELEASE GATE</text><text x="64" y="497" opacity=".6">MEDSHIELD / TRUST PLANE</text>
    </g>
    <path d="M64 475v37h38M546 58h35v37" stroke="#5cbab0" strokeOpacity=".5" fill="none"/>
  </svg>
}

const architecture = [
  ['01', '语义入口', '本地 Qwen + LangGraph', '将自然语言转为受控计划，按指标、数据范围和计算要求核对。', 'task'],
  ['02', '可信执行', 'FastAPI · PDP / PEP', '由宿主校验身份、任务证据和批准状态，必要时进入独立复核。', 'link'],
  ['03', '隐私关口', 'EVCG · HCPG · SQLite', '用历史披露和可信证据检查组合风险，再决定当前结果能否释放。', 'shield'],
  ['04', '交付与审计', '获批工件 · 签名回执', '仅展示通过释放检查的信息，记录授权、复核和交付状态。', 'record'],
]
const scenarios = [
  ['task', '合成医学科研', '从自然语言生成计数、平均值或分组统计任务，确认范围后取得获批工件。'],
  ['shield', '病例事实最小披露', '按可信授权访问结构化事实，跨会话核对多轮线索和敏感属性风险。'],
  ['record', '过程追溯与复核', '按任务核对授权和释放回执，需要额外审批时由独立身份复核。'],
]

export function ProductHome({section}: {section?: HomeSection}) {
  const [expanded, setExpanded] = useState(false)
  useEffect(() => {
    if (section) document.getElementById('home-' + section)?.scrollIntoView({block: 'start'})
    else window.scrollTo(0, 0)
  }, [section])
  return <div className="product-site">
    <header className="product-header">
      <div className="product-wrap product-header-inner">
        <BrandLockup caption="医疗数据安全编排"/>
        <button className="product-menu" type="button" aria-expanded={expanded} aria-controls="product-links"
          onClick={() => setExpanded(open => !open)}>导航</button>
        <nav id="product-links" aria-label="产品导航" className={expanded ? 'is-open' : ''}>
          {sections.map(([id, name]) => <a href={'#home/' + id} key={id} onClick={() => setExpanded(false)}>{name}</a>)}
        </nav>
        <a className="product-header-cta" href="#workbench">打开平台 <Glyph name="arrow" size={16}/></a>
      </div>
    </header>
    <main>
      <section className="product-hero">
        <div className="product-wrap hero-grid">
          <div className="hero-copy">
            <p className="product-kicker"><i/> TRUSTED MEDICAL AI</p>
            <h1>让医疗数据任务<br/><em>在可信边界内运行。</em></h1>
            <p className="hero-description">MedShield Agent 将自然语言规划、独立授权与跨会话隐私核验串成一条可追溯的执行路径。</p>
            <div className="product-actions">
              <a className="product-button product-button-primary" href="#workbench">进入智能工作台 <Glyph name="arrow" size={19}/></a>
              <a className="product-button product-button-outline" href="#home/architecture">查看技术架构</a>
            </div>
            <p className="hero-note"><Glyph name="shield" size={16}/> 本机合成数据演示 · 受信流程校验后交付</p>
          </div>
          <div className="hero-figure"><HeroDiagram/></div>
        </div>
        <div className="product-wrap hero-foundation" aria-label="技术基础">
          <span>LOCAL AGENT <strong>Qwen · LangGraph</strong></span>
          <span>PRIVACY GATE <strong>EVCG · HCPG</strong></span>
          <span>TRUSTED SERVICE <strong>FastAPI · SQLite</strong></span>
        </div>
      </section>

      <section className="product-section product-wrap" id="home-capabilities">
        <div className="product-section-title"><p className="product-kicker">01 / CORE CAPABILITIES</p>
          <h2>把隐私约束落实到每一步。</h2>
          <p>规划先形成可核对的任务，计算路径须满足安全要求，结果经过可信核验再交付。</p></div>
        <div className="product-feature-grid">
          <article className="product-feature feature-privacy">
            <div className="feature-symbol"><Glyph name="shield" size={27}/></div><span className="feature-id">01 · TRUSTED EVIDENCE</span>
            <h3>EVCG-HCPG<br/>跨会话隐私防护</h3>
            <p>将实际披露累积到可信历史，在本次交付之前核对多轮统计、实体关联和敏感属性推断风险。</p>
            <div className="feature-path" aria-label="隐私核验流程"><span>披露历史</span><Glyph name="arrow" size={15}/><span>证据核验</span><Glyph name="arrow" size={15}/><span>释放决策</span></div>
            <a className="product-feature-link" href="#privacy">查看真实隐私回执 <Glyph name="arrow" size={16}/></a>
          </article>
          <article className="product-feature feature-compute">
            <div className="feature-symbol"><Glyph name="chip" size={27}/></div><span className="feature-id">02 · SECURE COMPUTE</span>
            <h3>双 BumbleBee<br/>安全计算调度</h3>
            <p>分别比较原版和轻量化执行器的能力、版本、精度与安全证据，二方任务绑定原计算要求。</p>
            <div className="feature-path" aria-label="计算路径筛选流程"><span>任务要求</span><Glyph name="arrow" size={15}/><span>双引擎筛选</span><Glyph name="arrow" size={15}/><span>路径判定</span></div>
            <a className="product-feature-link" href="#capabilities">查看实际引擎能力 <Glyph name="arrow" size={16}/></a>
          </article>
        </div>
      </section>

      <section className="product-architecture" id="home-architecture">
        <div className="product-wrap product-section">
          <div className="product-section-title"><p className="product-kicker">02 / SYSTEM ARCHITECTURE</p>
            <h2>从任务意图到获批交付。</h2><p>清楚分离 Agent 规划、可信服务与释放边界。</p></div>
          <ol className="architecture-map" aria-label="可信业务架构">
            {architecture.map(([index, title, stack, detail, icon]) => <li key={index}>
              <div className="arch-top"><span>{index}</span><Glyph name={icon} size={22}/></div>
              <h3>{title}</h3><strong>{stack}</strong><p>{detail}</p>
            </li>)}
          </ol>
          <p className="architecture-note"><Glyph name="shield" size={18}/> 调度器筛选计算路径，实际释放仍须经过可信授权与隐私检查。</p>
        </div>
      </section>

      <section className="product-wrap product-section" id="home-scenarios">
        <div className="product-section-title"><p className="product-kicker">03 / MEDICAL DATA WORKFLOWS</p>
          <h2>面向可验证的医疗数据任务。</h2><p>用合成数据演示任务提交、组合风险检查与安全审计。</p></div>
        <div className="scenario-grid">{scenarios.map(([icon, title, detail]) => <article key={title}>
          <span className="scenario-icon"><Glyph name={icon} size={23}/></span><h3>{title}</h3><p>{detail}</p>
        </article>)}</div>
      </section>

      <section className="product-wrap closing-wrap">
        <div className="product-closing">
          <div><p className="product-kicker">TRY MEDSHIELD</p><h2>从一项合成医疗任务开始。</h2><p>生成执行计划，查看真实授权、隐私判定与获批结果。</p></div>
          <a className="product-button product-button-primary" href="#workbench">打开智能工作台 <Glyph name="arrow" size={19}/></a>
        </div>
      </section>
    </main>
    <footer className="product-footer"><div className="product-wrap">
      <div className="product-footer-main"><div><BrandLockup caption="医疗数据安全编排平台"/><p>MedShield Agent 3.0 · 本机合成数据演示</p></div>
        <div><strong>了解产品</strong>{sections.map(([id, name]) => <a key={id} href={'#home/' + id}>{name}</a>)}</div>
        <div><strong>访问平台</strong><a href="#workbench">智能工作台</a><a href="#records">任务与隐私记录</a>
          <a href="http://127.0.0.1:8502/">独立复核</a></div></div>
      <div className="product-footer-meta"><span>MedShield Agent</span><span>福建省大学生数据安全大赛 · 合成数据展示</span></div>
    </div></footer>
  </div>
}
