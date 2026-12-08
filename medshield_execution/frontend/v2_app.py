"""Natural-language orchestration UI. No patient storage or trusted internals."""
import json,os,secrets
from html import escape
from pathlib import Path
import streamlit as st
from frontend import app as v1
from frontend.diagnostics import render_failure
from orchestration.runtime import Orchestrator,load_profile,record_planning,planning_records
from orchestration.algorithms import registry,schedule
from orchestration.models import SubmitPlan

ASSETS=Path(__file__).parent/'assets'

def summary_table(columns, rows, table_id):
    headings=''.join(f'<th scope="col">{escape(column)}</th>' for column in columns)
    body=''.join('<tr>'+''.join(f'<td>{escape(str(cell))}</td>' for cell in row)+'</tr>' for row in rows)
    st.html(f'<table id="{table_id}" class="v2-summary-table"><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table>')

def computation():
    v1.heading('PRIVACY COMPUTE','隐私计算','能力先验证，安全要求不降级。两套 BumbleBee 当前尚未由算法组交付。')
    cols=st.columns(2)
    for col,adapter,label in zip(cols,registry(),('BumbleBee 原版','团队轻量化 BumbleBee')):
        cap=adapter.capability()
        with col,st.container(border=True):
            st.markdown('### '+label);st.warning('UNAVAILABLE · 尚未接入')
            st.caption('没有经过核验的可执行服务、模型与安全参数。不会回退为明文推理。')
            summary_table(('项目','实际状态'), (
                ('算法 ID',cap.algorithm_id),
                ('已验证版本','尚未提供'),
                ('支持任务 / 模型','尚无经过运行验证的项目'),
                ('密文 / 份额边界','尚未连接'),
                ('精度 / 安全参数','尚未验证'),
                ('延迟 / 内存 / 通信','未实测，无性能对比'),
            ), cap.algorithm_id)
    st.info('普通医疗统计使用既有可信 HTTP 工具，经原审批、PDP/PEP 和 HCPG 后释放。这条路径不属于 BumbleBee，也不宣称数据全程加密计算。')
    for result in st.session_state.get('v2_results',[]):
        with st.expander('本次调度 / 运行回执 · '+result['status']):st.json(result['receipt'])

def home(cfg,client,journal,profile):
    v1.heading('MEDSHIELD AGENT / PRIVATE BY DESIGN','让医疗数据任务安全地执行','面向医疗数据处理的隐私感知型 AI Agent 安全编排平台')
    left,right=st.columns([7,3],gap='large')
    with right:
        with st.container(border=True):
            st.markdown('**可信执行上下文**');v1.badge(st.session_state.get('connection','OFFLINE'))
            st.caption(cfg.display_name+' · '+cfg.role_label+'（宿主配置标签）')
            st.caption('D1 合成医疗数据 · P0 历史连续性由后端维护')
            st.caption('Qwen 只提出计划；权限、证据、复核和释放由可信服务决定。')
            st.caption('BumbleBee 两版本：未接入；无虚构性能或加密成功状态。')
            if st.button('重新检查可信服务',key='v2_connect'):v1.check_connection(client);st.rerun()
    with left:
        mode=st.radio('任务入口',['真实 Qwen Agent','结构化演示'],horizontal=True,key='v2_mode')
        if mode=='结构化演示':
            st.info('结构化演示是独立的 V1 流程，不计作模型自主规划。请从侧栏进入结构化工作台。');return
        with st.form('v2_goal_form'):
            st.selectbox('可信合成数据源',['D1 · 合成医疗研究快照'],disabled=True)
            goal=st.text_area('你希望完成什么医疗数据任务？',placeholder='例如：统计心内科合成患者的人数和平均年龄。',height=140,max_chars=2000)
            privacy=st.checkbox('这项任务必须使用二方隐私计算，不能改成普通明文统计',key='v2_privacy_floor')
            synthetic=st.checkbox('我确认输入仅涉及合成数据，不包含真实患者明文或密钥',key='v2_synthetic_consent')
            requested=st.form_submit_button('让 Agent 规划任务',type='primary',disabled=st.session_state.get('connection')!='ONLINE')
        if requested:
            if not synthetic or not goal.strip():st.warning('请填写任务，并确认合成数据输入范围。')
            else:
                from orchestration.planner import make_plan
                with st.spinner('本地 Qwen 正在选择受控工具并形成候选计划…'):
                    result=make_plan(goal,snapshot=profile.snapshot,expected_digest=profile.model_digest,privacy_required=privacy)
                st.session_state['v2_planning']=result;st.session_state['v2_operation']=secrets.token_hex(12)
                record_planning(journal,st.session_state['v2_operation'],result)
                st.session_state['v2_floor']=privacy;st.session_state['v2_results']=[]
                st.session_state.pop('v2_submitted',None)
        result=st.session_state.get('v2_planning')
        if not result:return
        st.markdown('### Agent 执行计划')
        if result['status']!='READY':
            messages={'CLARIFY':'需要澄清：请明确范围、指标或病例引用。','UNSUPPORTED':'当前工具不支持该任务，未执行统计。','MODEL_UNAVAILABLE':'本地 Qwen 未连接或版本核验失败，未使用规则回退。','INVALID_PLAN':'模型候选未通过契约校验，未发起执行。'}
            st.warning(messages.get(result['status'],'当前计划不可执行。'));st.caption(result['status'])
        else:
            plan=SubmitPlan.model_validate(result['plan'])
            rows=[]
            for index,task in enumerate(plan.tasks, start=1):
                scope=task.data_reference.cohort.model_dump(exclude_none=True)
                rows.append((index, task.operation, task.data_reference.field or task.model or '模型推理',
                             json.dumps(scope, ensure_ascii=False), task.required_security))
            summary_table(('步骤','操作','字段 / 模型','范围','要求'), rows, 'v2-plan-table')
            with st.expander('完整结构化计划（目的、快照、精度与审批要求）'):st.json(plan.model_dump(mode='json'))
            st.caption('候选计划仍需核对所有指标与筛选条件。申请目的不等于授权；每个步骤将独立创建任务并审批，可能部分完成。')
            for task in plan.tasks:
                route=schedule(task)
                if route['status']=='ALGORITHM_UNAVAILABLE':st.info('ALGORITHM_UNAVAILABLE · 两个 BumbleBee 后端均未验证可用；不会执行普通统计来替代这个要求。')
            agreed=st.checkbox('我已核对完整计划，确认申请真实授权与执行',key='v2_confirm_'+st.session_state['v2_operation'])
            submitted=st.session_state.get('v2_submitted')==st.session_state['v2_operation']
            if st.button('确认计划并执行',type='primary',disabled=not agreed or submitted or st.session_state.get('connection')!='ONLINE',key='v2_execute'):
                st.session_state['v2_submitted']=st.session_state['v2_operation']
                with st.spinner('通过可信服务核验证据、审批、隐私风险与工具结果…'):
                    answers=Orchestrator(client,journal,profile).execute_confirmed(result['plan'],st.session_state['v2_operation'],st.session_state['chat'],privacy_required=st.session_state['v2_floor'])
                st.session_state['v2_results']=answers
                for answer in answers:
                    if answer['artifact'] is not None:st.session_state['approved_artifacts'][answer['operation_id']]=answer['artifact']
                st.rerun()
        with st.expander('真实模型调用记录（不含思维链或原始输入）'):st.json(result.get('events',[]))
        answers=st.session_state.get('v2_results',[])
        if answers:
            st.markdown('### 执行与结果')
            for answer in answers:
                row=journal.get(answer['operation_id'])
                if answer['status']=='ALGORITHM_UNAVAILABLE':
                    st.warning('ALGORITHM_UNAVAILABLE · 未启动算法，授权与 HCPG 未进入执行阶段。')
                    with st.expander('实际能力筛选依据'):st.json(answer['receipt'])
                else:
                    with st.expander('任务执行时间线 · '+row['plan']['title'],expanded=True):
                        st.html('<div class="timeline">'+''.join('<div class="timeline-item"><strong>'+escape(e['stage'])+'</strong><small>'+escape(e['state'])+'</small></div>' for e in row['events'])+'</div>')
                        st.caption('真实客户端回执；细分 PDP/HCPG 证据未对普通客户端开放。')
                    v1.render_record(row,Orchestrator(client,journal,profile).controller)
                    answer['receipt'].update(status=row['status'],elapsed_ms=row.get('elapsed_ms'),result_source='APPROVED_HTTP_ARTIFACT' if row['status']=='RELEASED' else 'NO_APPROVED_ARTIFACT')
                st.caption('计算路径：'+str(answer['receipt'].get('algorithm_id') or '未选中')+' · '+str(answer['receipt'].get('result_source','NO_RESULT')))
            with st.expander('运行回执（真实来源与耗时）'):st.json([a['receipt'] for a in answers])
            active=st.session_state.get('current_operation')
            parents=[journal.get(a['operation_id']) for a in answers]
            if active and any(active=='alternative-'+option['id'] for parent in parents for option in parent.get('alternatives',[])):
                st.markdown('### 已确认的替代任务')
                v1.render_record(journal.get(active),Orchestrator(client,journal,profile).controller)

def audit(cfg,client,journal):
    with st.expander('真实规划调用记录（客户端回执，非权威审计）'):
        records=planning_records(journal)
        if records:st.json(records[-10:])
        else:st.caption('尚无规划调用记录。')
    v1.audit(cfg,client,journal)

def main():
    st.set_page_config(page_title='MedShield Agent · 隐私感知安全编排',page_icon=str(ASSETS/'logo.svg'),layout='wide')
    st.html('<style>'+(ASSETS/'theme.css').read_text(encoding='utf-8')+'''
    .v2-summary-table{width:100%;border-collapse:collapse;background:white;font-size:.9rem}
    .v2-summary-table :is(th,td){padding:.55rem .65rem;border:1px solid #dbe4e7;text-align:left;overflow-wrap:anywhere}
    .v2-summary-table th{background:#f0f6f5;color:#244b46}
    </style>''');st.logo(str(ASSETS/'wordmark.svg'),size='large')
    try:
        cfg,client,journal=v1.resources(os.environ['MEDSHIELD_FRONTEND_CONFIG'])
        profile=load_profile(os.environ['MEDSHIELD_V2_PROFILE'],os.environ['MEDSHIELD_V2_PROFILE_PIN'])
    except Exception:render_failure('V2 受信配置未加载。请使用专用启动脚本；不会启动备用后端。');return
    st.session_state.setdefault('approved_artifacts',{});st.session_state.setdefault('chat','v2-'+secrets.token_hex(8))
    if 'connection' not in st.session_state:v1.check_connection(client)
    pages={}
    pages['home']=st.Page(lambda:home(cfg,client,journal,profile),title='Agent 任务中心',icon=':material/auto_awesome:',default=True,url_path='agent')
    pages['compute']=st.Page(computation,title='隐私计算',icon=':material/hub:',url_path='compute')
    pages['workbench']=st.Page(lambda:v1.workspace(cfg,client,journal),title='结构化工作台',icon=':material/assignment:',url_path='structured')
    pages['privacy']=st.Page(lambda:v1.privacy(cfg,client,journal,pages),title='披露与安全替代',icon=':material/shield:',url_path='disclosure')
    pages['audit']=st.Page(lambda:audit(cfg,client,journal),title='审计与验证',icon=':material/fact_check:',url_path='verification')
    selected=st.navigation(list(pages.values()))
    with st.sidebar:
        v1.badge(st.session_state['connection']);st.caption('真实 Qwen / 结构化模式分开记录')
        st.caption('仅本地合成数据 · D1');st.caption('新会话不清空同一主体披露历史')
        if st.button('新建任务会话',key='v2_new_session'):
            st.session_state['chat']='v2-'+secrets.token_hex(8)
            for k in ('v2_planning','v2_results','v2_submitted'):st.session_state.pop(k,None)
            st.rerun()
        st.link_button('打开独立 Reviewer','http://127.0.0.1:8502')
    try:selected.run()
    except v1.ClientError as error:v1.error_box(error)
    except Exception:render_failure('当前页面或操作未完成。请保留原任务编号并检查本机诊断日志。系统不会自动重发。')

if __name__=='__main__':main()
