"""Streamlit entrypoint. All clinical data comes from the restricted HTTP client."""
from datetime import datetime
from fractions import Fraction
from html import escape
import hashlib,json,os,secrets,sys
from pathlib import Path
import streamlit as st

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from frontend.config import load_config
from frontend.client import Client,ClientError,MESSAGES
from frontend.journal import Journal
from frontend.tables import show_dicts
from frontend.diagnostics import render_failure
from frontend.controller import Controller
from frontend.scenarios import SCENARIOS,plan,clean_query

ASSETS=Path(__file__).parent/'assets'
LABELS={'PLANNED':'已准备','CREATING':'申请已发起','CREATED':'任务已创建','APPROVING':'等待审批响应','APPROVED':'计划已批准','PENDING_REVIEW':'待独立复核','EXECUTING':'执行请求已发起','RELEASED':'结果已释放','NOT_RELEASED':'未获释放','ERROR':'请求未完成','UNCERTAIN':'交付状态未知','CONFIRMING':'替代确认已发起'}

def badge(status):
    color='ok' if status in ('RELEASED','APPROVED','ONLINE') else 'warn' if status in ('PENDING_REVIEW','UNCERTAIN') else 'no' if status in ('NOT_RELEASED','ERROR','OFFLINE') else ''
    text={'ONLINE':'认证连接已通过','OFFLINE':'连接检查未通过'}.get(status,LABELS.get(status,status))
    st.html(f'<span class="status {color}">{escape(text)} · {escape(status)}</span>')

def heading(kicker,title,description):
    st.html(f'<div class="eyebrow">{escape(kicker)}</div>')
    st.title(title);st.html(f'<div class="intro">{escape(description)}</div>')

@st.cache_resource
def resources(path):
    cfg=load_config(path)
    scope=hashlib.sha256((cfg.base_url+'|'+cfg.deployment_label+'|'+cfg.credential.get_secret_value()).encode()).hexdigest()
    client=Client(cfg);journal=Journal(cfg.history_path,scope)
    return cfg,client,journal

def check_connection(client):
    try:client.catalog();st.session_state['connection']='ONLINE';st.session_state['connection_error']=None
    except ClientError as error:st.session_state['connection']='OFFLINE';st.session_state['connection_error']=error.code
    st.session_state['connection_at']=datetime.now().strftime('%H:%M:%S')

def error_box(error):st.error(MESSAGES.get(error.code,'当前请求未完成。请检查可信服务。'))

def identity_panel(cfg):
    with st.container(border=True,key='context-panel'):
        st.markdown('**当前执行上下文**')
        parts=[]
        for label,value in (('演示身份',cfg.display_name),('配置角色标签',cfg.role_label),('任务目的标签',cfg.purpose_label),('后端连接',st.session_state.get('connection','OFFLINE'))):
            parts.append(f'<div class="side-label">{escape(label)}</div><div class="side-value">{escape(value)}</div>')
        st.html(''.join(parts))
        st.caption('标签来自宿主配置。权限以实际认证、审批及执行响应为准；目录接口不返回角色证明。')
        st.divider();st.markdown('**授权与隐私检查**')
        st.caption('任务创建、审批及 HCPG 由后端执行。客户端不取得证据正文、候选值或内部风险证书。')

def current_record(journal):
    records=journal.operations();oid=st.session_state.get('current_operation')
    if st.session_state.get('empty_current') and not oid:return None
    return next((r for r in records if r['id']==oid),records[-1] if records else None)

def render_artifact(artifact):
    op=artifact['statistic']
    if op=='histogram':
        rows=[{'疾病标签':k,'人数':v} for k,v in artifact['distribution'].items()]
        show_dicts(rows)
        st.caption(f"实际获批分布 · 群体人数 {artifact['count']}")
    elif op=='membership':st.write('获批成员关系：属于该群体' if artifact['member'] else '获批成员关系：不属于该群体')
    elif op in ('fact','patient'):st.text(artifact['field']+'：'+artifact['value'])
    else:
        value=str(artifact['count']) if op=='count' else str(artifact['value'])
        if op in ('sum','mean'):
            exact=Fraction(value);value=f'{float(exact):,.2f}' if exact.denominator!=1 else f'{int(exact):,}'
        unit='人' if op=='count' else '年龄' if artifact.get('field')=='age' else '血糖值'
        st.html(f'<div class="approved-result"><span class="value">{escape(value)}</span><span class="unit">{escape(unit)}</span></div>')
        if op in ('sum','mean'):st.caption(f"{artifact['field']} · 精确值 {artifact['value']} · 实际披露人数 {artifact['count']}")

def alternatives(row,controller):
    if not row.get('task_id') or row['plan'].get('scenario')!='alternative':return
    st.divider();st.markdown('**安全替代任务**')
    st.caption('方案来自真实 API，不代表已经获得新的授权。整月与精确日期的统计语义不同。')
    if st.button('请求可用替代方案',key='options-'+row['id']):
        try:
            with st.spinner('读取可信替代方案…'):controller.alternatives(row['id'])
        except ClientError as error:error_box(error)
    row=controller.journal.get(row['id'])
    for option in row.get('alternatives',[]):
        cols=st.columns(2)
        with cols[0]:st.caption('原任务');st.json(clean_query(option['original']),expanded=True)
        with cols[1]:st.caption('候选替代任务');st.json(clean_query(option['alternative']),expanded=True)
        confirmed=st.checkbox('我理解语义变化，确认创建新的替代任务并重新申请授权',key='confirm-'+option['id'])
        existing=any(r['id']=='alternative-'+option['id'] for r in controller.journal.operations())
        if st.button('确认替代并重新申请',type='primary',disabled=not confirmed or existing,key='alternative-'+option['id']):
            with st.spinner('申请新任务、新审批与安全释放…'):oid,artifact=controller.confirm(row['id'],option)
            st.session_state['current_operation']=oid
            if artifact is not None:st.session_state['approved_artifacts'][oid]=artifact
            st.rerun()

def render_record(row,controller,*,result_first=False):
    if row is None:st.info('尚未发起任务。选择结构化方案后确认执行。');return
    st.markdown('### 当前任务')
    st.markdown('**'+row['plan']['title']+'**');badge(row['status'])
    if result_first:render_result(row)
    if row.get('error_code'):st.warning(MESSAGES.get(row['error_code'],'请求未完成。'))
    if row['status']=='PENDING_REVIEW':
        st.info('后端返回 PENDING_REVIEW。请由另一个受信身份在独立复核窗口处理，然后继续此任务。')
    if row.get('review_id'):
        st.caption('复核编号（交给独立 Reviewer）');st.code(row['review_id'],language=None)
        st.caption('后端未向申请者开放复核详情。继续执行时仍由后端重验复核、证据、PDP 与 HCPG。')
    if row.get('review_id') and row['status'] in ('PENDING_REVIEW','NOT_RELEASED','UNCERTAIN') or row['status']=='UNCERTAIN' and row.get('pending_stage')=='execute':
        if st.button('复核后继续 / 核对同一请求',key='resume-'+row['id']):
            with st.spinner('使用原任务及原请求标识检查执行…'):artifact=controller.execute(row['id'])
            if artifact is not None:st.session_state['approved_artifacts'][row['id']]=artifact
            st.rerun()
    with st.expander('执行时间线',expanded=False):
        items=''.join(f'<div class="timeline-item"><strong>{escape(e["stage"])}</strong><small>{escape(LABELS.get(e["state"],e["state"]))} · {datetime.fromtimestamp(e["at"]).strftime("%H:%M:%S")}</small></div>' for e in row['events'])
        st.html('<div class="timeline">'+items+'</div>')
    if not result_first:render_result(row)
    with st.expander('结构化任务详情'):
        st.json({'template':row['plan']['template'],'proposal':clean_query(row['plan']['proposal']),'task_id':row.get('task_id'),'session_id':row['session'],'request_id':row['request_id']})
        st.caption('时间线来自客户端实际响应，属于客户端回执，不是权威审计日志。')
    alternatives(row,controller)

def render_result(row):
    with st.container(border=True,key='result-'+row['id']):
        st.markdown('**最终结果**')
        artifact=st.session_state['approved_artifacts'].get(row['id'])
        if row['status']=='RELEASED' and artifact is not None:
            render_artifact(artifact);st.caption('来源：实际 HTTP 获批工件；本窗口未重新解释或生成医疗事实。')
        elif row['status']=='RELEASED':st.info('历史元数据记录为已释放。页面刷新后不从本地文件缓存或重放医疗数值。')
        elif row['status']=='NOT_RELEASED':st.warning('NOT_RELEASED · 未展示候选结果。接口未返回细分原因，不能区分 HCPG 拒绝、未完成复核或其他未获释放条件。')
        else:st.caption('当前没有获批工件。待复核或请求失败不计作任务成功。')
        if row.get('elapsed_ms') is not None:st.caption(f"HTTP 执行耗时：{row['elapsed_ms']:,.1f} ms（非算法单独耗时）")

def overview(cfg,client,journal,pages):
    heading('MEDSHIELD AGENT / OVERVIEW','医疗数据智能隐私防护平台','让每一项医疗数据分析，都经过有据可查的授权与隐私释放检查。')
    a,b=st.columns([3,1])
    with a:badge(st.session_state.get('connection','OFFLINE'));st.caption(cfg.deployment_label+' · 宿主配置声明 · 全部为合成数据')
    with b:
        if st.button('检查服务连接',width='stretch',key='connect_home'):check_connection(client);st.rerun()
    st.markdown('### 安全能力')
    cols=st.columns(3)
    for col,num,title,text in zip(cols,('01','02','03'),('任务上下文动态授权','跨会话组合隐私防护','安全替代与可信执行'),('由可信身份、任务目的和证据共同约束每次请求。','同一认证主体的历史由后端保留，不随聊天或任务变化清空。','用户明确确认替代计划，重新授权后才申请新的结果释放。')):
        with col:st.html(f'<div class="surface"><div class="cap-no">CAPABILITY {num}</div><h3>{title}</h3><p>{text}</p></div>')
    st.markdown('### 开始一项真实演示')
    cols=st.columns(2)
    for i,key in enumerate(('legal','composition','alternative','review')):
        with cols[i%2],st.container(border=True):
            st.markdown('**'+SCENARIOS[key]['title']+'**');st.caption(SCENARIOS[key]['subtitle'])
            action={'legal':'开始合法查询','composition':'开始组合查询演示','alternative':'查看安全替代流程','review':'进入独立复核流程'}[key]
            if st.button(action,key='go_'+key):
                st.session_state['scenario']=key;st.session_state['scenario_selector']=key;st.session_state['empty_current']=True;st.session_state.pop('current_operation',None);st.switch_page(pages['workbench'])
    st.markdown('### 最近任务')
    records=journal.operations()
    if not records:st.caption('暂无任务记录。此处不会填入模拟成功数据。')
    else:show_records(records[-4:])

def show_records(records):
    show_dicts([{'任务':r['plan']['title'],'状态':LABELS.get(r['status'],r['status']),'对话':r['session'][-12:],'时间':datetime.fromtimestamp(r['created']).strftime('%m-%d %H:%M:%S')} for r in reversed(records)])

def composition_receipts(row,journal):
    if row['plan'].get('scenario')!='composition' or not row['plan'].get('chain_id'):return
    records=[r for r in journal.operations() if r['plan'].get('scenario')=='composition' and r['plan'].get('chain_id')==row['plan']['chain_id']]
    st.caption('本次组合查询回执 · 来自实际 HTTP 状态；不同任务/会话仍保留同一主体历史')
    show_dicts([{'轮次':i+1,'查询群体':r['plan']['proposal']['cohort'].get('tags','—'),'实际回执':r['status']} for i,r in enumerate(records)])

def workspace(cfg,client,journal,*,structured_only=False):
    if cfg.mode=='reviewer':reviewer(cfg,client);return
    heading('WORKSPACE / STRUCTURED EXECUTION','智能任务工作台','该入口只执行可检查的结构化方案。' if structured_only else 'V1 使用可检查的结构化方案执行真实任务。自然语言规划器尚未接通。')
    left,right=st.columns([7,3],gap='large');controller=Controller(client,journal)
    with right:identity_panel(cfg)
    with left:
        row=current_record(journal)
        if row is not None:composition_receipts(row,journal);render_record(row,controller)
        with st.expander('结构化任务方案',expanded=row is None):
            st.caption('结构化演示模式')
            if not structured_only:st.toggle('真实模型模式（未接通）',value=False,disabled=True)
            if st.button('新建对话',key='new_chat'):
                st.session_state['chat']='chat-'+secrets.token_hex(8);st.session_state.pop('current_operation',None);st.session_state['empty_current']=True;st.rerun()
            key=st.selectbox('选择演示任务',list(SCENARIOS),index=list(SCENARIOS).index(st.session_state.get('scenario','legal')),format_func=lambda k:SCENARIOS[k]['title'],key='scenario_selector')
            st.session_state['scenario']=key
            st.text_area('任务描述 / 备注',placeholder='可记录展示说明。V1 不解析此处文本，不会将其当作 Qwen 已理解的任务。',height=80,key='task_note')
            records=journal.operations();chat=st.session_state['chat']
            chain=[r for r in records if r['plan'].get('chain_id')==chat and r['plan'].get('scenario')==key and r['status'] in ('RELEASED','NOT_RELEASED')]
            index=min(len(chain),2) if key=='composition' else 0
            p={**plan(key,index),'scenario':key,'chain_id':chat}
            if key=='composition':st.caption(f'当前第 {index+1} / 3 轮。每轮独立任务与会话，后端主体历史保留；结果由实际历史决定。')
            st.caption(p['proposal']['statistic']+' / '+p['proposal']['field']+' · '+('全部群体' if not p['proposal'].get('cohort') else json.dumps(p['proposal']['cohort'],ensure_ascii=False)))
            with st.expander('检查完整结构化计划',expanded=False):st.json({'template':p['template'],'proposal':p['proposal']},expanded=True)
            fingerprint=hashlib.sha256(json.dumps(p,sort_keys=True).encode()).hexdigest()
            intents=st.session_state.setdefault('intent_ids',{});oid=intents.setdefault(fingerprint,secrets.token_hex(16))
            exists=any(r['id']==oid for r in records)
            consent=st.checkbox('确认上述完整方案，并申请真实后端授权与执行',key='consent-'+oid)
            if st.button('确认方案并申请执行',type='primary',disabled=not consent or exists or st.session_state.get('connection')!='ONLINE',key='execute-'+oid,width='stretch'):
                with st.spinner('创建任务、核验证据并申请安全执行…'):artifact=controller.start(oid,p,chat+'-r'+str(index+1))
                st.session_state['current_operation']=oid
                st.session_state['empty_current']=False
                if artifact is not None:st.session_state['approved_artifacts'][oid]=artifact
                st.rerun()
            if exists and key!='composition':
                if st.button('准备另一项新任务（不清除历史）',key='fresh-'+oid):intents[fingerprint]=secrets.token_hex(16);st.rerun()
        if row is None:render_record(None,controller)

def privacy(cfg,client,journal,pages):
    heading('PRIVACY GUARD / CONTINUITY','隐私防护中心','展示本客户端收到的回执与跨会话任务。权威披露历史始终由可信后端维护。')
    st.info('当前接口不提供内部风险证书、未批准候选值或完整账本。NOT_RELEASED 的具体原因未对外开放。')
    records=journal.operations();released=[r for r in records if r['status']=='RELEASED']
    cols=st.columns([1,1,2])
    with cols[0]:st.metric('本客户端发起任务',len(records))
    with cols[1]:st.metric('收到获批状态',f'{len(released)} / {len(records)}' if records else '暂无记录')
    with cols[2]:st.caption('来源：本地客户端元数据；不是安全率、不是权威全量历史，也不包含其他客户端披露。')
    if records:show_records(records)
    else:st.caption('尚未收到任何任务回执。')
    for col,key in zip(st.columns(3),('legal','composition','alternative')):
        with col,st.container(border=True):
            st.markdown('**'+SCENARIOS[key]['title']+'**');st.caption(SCENARIOS[key]['subtitle'])
            if st.button('进入演示',key='privacy_'+key):st.session_state['scenario']=key;st.session_state['scenario_selector']=key;st.switch_page(pages['workbench'])
    row=current_record(journal)
    if row:render_record(row,Controller(client,journal))

def reviewer(cfg,client):
    heading('INDEPENDENT REVIEW','独立复核工作台','使用独立受信凭据读取和复核完整计划。审批不能替代申请者后续 PDP 与 HCPG 检查。')
    st.caption('身份：'+cfg.display_name+' · '+cfg.role_label+'（宿主配置标签）')
    with st.form('review_lookup'):
        rid=st.text_input('申请者提供的复核编号',key='review_input')
        requested=st.form_submit_button('读取复核请求')
    if requested and not rid.strip():st.warning('请填写申请者提供的复核编号。')
    if requested and rid.strip():
        try:
            with st.spinner('以独立身份读取后端复核记录…'):d=client.review(rid)
            st.session_state['review_record']={'id':rid,**d}
        except ClientError as error:st.session_state.pop('review_record',None);error_box(error)
    record=st.session_state.get('review_record')
    if not record:return
    badge(record['status'])
    request=record['request'];proposal=clean_query(request['proposal'])
    with st.container(border=True):
        st.markdown('**完整计划摘要**')
        template={'research_stats':'科研统计','privacy_evaluation':'隐私评估','quality_stats':'质量分析','treatment_patient':'授权诊疗'}.get(request.get('template'),request.get('template','—'))
        operation={'mean':'平均值','sum':'求和','count':'人数','fact':'病例事实','histogram':'群体分布','membership':'成员关系','patient':'诊疗字段'}.get(proposal['statistic'],proposal['statistic'])
        field={'age':'年龄','glucose_mg_dl':'血糖'}.get(proposal['field'],proposal['field'])
        lines=['任务：'+template+' · 数据集：'+request.get('dataset','—'),'操作：'+operation+' · 字段：'+field,'筛选：'+(json.dumps(proposal['cohort'],ensure_ascii=False) if proposal['cohort'] else '全部群体')+(' · 病例：'+proposal['entity_ref'] if proposal.get('entity_ref') else '')]
        st.html('<div style="font-size:14px;line-height:1.9">'+'<br>'.join(escape(x) for x in lines)+'</div>')
    with st.expander('完整参数与计划绑定摘要'):st.json(record['request'],expanded=True)
    st.caption('计划有效期至 '+datetime.fromtimestamp(record['request']['expires_at']).strftime('%H:%M:%S')+'，以可信后端重新校验为准。')
    agreed=st.checkbox('已独立检查这项完整计划，确认作出复核决定',key='review_consent_'+record['id'])
    cols=st.columns(2)
    for col,allow,text in ((cols[0],True,'批准复核'),(cols[1],False,'拒绝复核')):
        with col:
            if st.button(text,key='review_decision_'+str(allow),type='primary' if allow else 'secondary',disabled=not agreed or record['status']!='PENDING_REVIEW'):
                try:
                    with st.spinner('提交独立身份的复核决定…'):d=client.review_decision(record['id'],allow)
                    st.session_state['review_record']['status']=d['status'];st.rerun()
                except ClientError as error:error_box(error)
    st.caption('APPROVED 仅表示复核通过，不代表已释放数据。这里没有通用审批令牌或复核签名密钥。')

def audit(cfg,client,journal):
    heading('AUDIT & EVIDENCE','审计与实验','实时客户端回执与冻结历史实验分别呈现，保留来源和适用条件。')
    realtime,historical=st.tabs(['实时客户端回执','已验收历史实验'])
    with realtime:
        st.caption('客户端记录，不是可信账本。这里不展示原始日志或 HCPG 内部证据。')
        records=journal.operations()
        if records:show_records(records)
        else:st.info('当前没有任务记录。')
        st.download_button('下载客户端执行摘要（无医疗数值）',data=journal.export(),file_name='medshield-client-receipts.json',mime='application/json',key='download_receipts')
        if cfg.role_label=='审计演示账号':
            if st.button('申请固定审计状态摘要',key='trusted_audit'):
                c=Controller(client,journal);oid='audit-'+secrets.token_hex(8)
                a=c.start(oid,{'title':'固定审计状态','template':'audit_review','proposal':{'statistic':'audit','field':'audit_status'}},st.session_state['chat'])
                if a:st.json(a)
                else:st.warning('未取得固定审计状态。')
        else:st.caption('可信审计状态只面向独立授权的审计账号；科研账号没有日志读取入口。')
    with historical:
        path=ROOT/'verification/P0_HTTP_RESULTS.json'
        if not path.is_file():st.warning('已验收的公开实验汇总未找到。');return
        d=json.loads(path.read_bytes())
        st.markdown('**P0 真实 HTTP 冻结验收**');st.caption('来源：verification/P0_HTTP_RESULTS.json · REAL_LOCAL_HTTP · 合成数据 · 历史记录，非当前在线指标')
        rows=[]
        for key,label in (('A','已登记 A'),('B','漏登记 B'),('C','新主体 C')):
            item=d['counts'][key];rows.append({'实验条件':'全局公开 N / P0','主体':label,'获批 / 请求':f"{sum(s['release']=='RELEASED' for s in item['steps'])} / {len(item['steps'])}",'独立 Oracle':'可恢复' if item['oracle']['recoverable'] else '该线性目标不可恢复'})
        original=d['counts']['old_original_counterexample'];rows.append({'实验条件':'原核心 / 已知公开 N','主体':'独立对照','获批 / 请求':f"{sum(s['release']=='RELEASED' for s in original['steps'])} / {len(original['steps'])}",'独立 Oracle':'该目标可恢复' if original['oracle']['recoverable'] else '不可恢复'})
        show_dicts(rows)
        st.caption('每条链三次请求；不把 DENY 直接计为防护成功。无独立接收签名，工件按 POSSIBLY_DELIVERED 处理。仅此公开 N 和线性组合条件，不宣称通用推断安全。')
        st.markdown('**正常业务（同次历史 HTTP 验收）**')
        st.write('获批且通过语义/真值核验的工件：'+str(d['business']['correct_artifacts'])+' 项；不可核验记录：'+str(d['business']['unverifiable'])+' 项。')
        st.caption('原始工件、私有 Oracle 输入和凭据不属于前端资源。其他离线或消融口径不合并为实时安全率。')

def main():
    st.set_page_config(page_title='MedShield Agent · 医疗数据智能隐私防护平台',page_icon=str(ASSETS/'logo.svg'),layout='wide')
    st.html('<style>'+ (ASSETS/'theme.css').read_text(encoding='utf-8')+'</style>')
    st.logo(str(ASSETS/'wordmark.svg'),size='large',icon_image=str(ASSETS/'logo.svg'))
    path=os.environ.get('MEDSHIELD_FRONTEND_CONFIG')
    if not path:
        heading('LOCAL DEMO','MedShield Agent','医疗数据智能隐私防护平台')
        st.info('尚未加载本地演示身份。请使用 frontend/start.ps1 指定仓库外的客户端配置。')
        st.caption('应用不会静默启动备用后端，也不会生成假任务或读取私有数据库。');return
    try:cfg,client,journal=resources(path)
    except Exception:
        render_failure('客户端配置不可用。请由受信宿主检查本机配置。');return
    st.session_state.setdefault('approved_artifacts',{});st.session_state.setdefault('chat','chat-'+secrets.token_hex(8))
    if 'connection' not in st.session_state:check_connection(client)
    pages={}
    pages['overview']=st.Page(lambda:overview(cfg,client,journal,pages),title='系统概览',icon=':material/space_dashboard:',default=cfg.mode!='reviewer',url_path='overview')
    pages['workbench']=st.Page(lambda:workspace(cfg,client,journal),title='任务工作台' if cfg.mode!='reviewer' else '独立复核',icon=':material/assignment:',default=cfg.mode=='reviewer',url_path='workbench')
    pages['privacy']=st.Page(lambda:privacy(cfg,client,journal,pages),title='隐私防护中心',icon=':material/shield:',url_path='privacy')
    pages['audit']=st.Page(lambda:audit(cfg,client,journal),title='审计与实验',icon=':material/fact_check:',url_path='audit')
    selected=st.navigation(list(pages.values()))
    with st.sidebar:
        badge(st.session_state['connection'])
        st.caption('最近连接检查：'+st.session_state.get('connection_at','—'))
        if st.button('重新检查连接',key='connect_sidebar',width='stretch'):check_connection(client);st.rerun()
        st.caption('127.0.0.1 · 合成数据演示')
        st.caption('独立身份配置 · '+cfg.display_name)
        st.html('<div class="footer-note">福建省大学生数据安全大赛<br>作品展示平台 V1</div>')
    try:selected.run()
    except ClientError as error:error_box(error)
    except Exception:render_failure('客户端记录不可用，已停止当前操作。不会自动重发或清空历史。')

if __name__=='__main__':main()
