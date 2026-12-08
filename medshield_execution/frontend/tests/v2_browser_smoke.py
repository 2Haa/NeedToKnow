"""Actual Edge -> Streamlit -> Qwen + protected HTTP. No model fixtures."""
import argparse,json,time,traceback
from pathlib import Path
from playwright.sync_api import sync_playwright

def run(deployment,output):
    deployment=Path(deployment);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    cfg=json.loads((deployment/'clients/workspace.json').read_bytes());rcfg=json.loads((deployment/'clients/reviewer.json').read_bytes())
    secrets=[cfg['credential'],cfg['approval_token'],rcfg['credential']];history=Path(cfg['history_path'])
    def data():return json.loads(history.read_bytes()) if history.exists() else {'operations':[],'planning_events':[]}
    def rows():return data()['operations']
    def settled(before):
        for _ in range(250):
            current=rows()
            if len(current)>before and current[-1]['status'] in ('RELEASED','NOT_RELEASED','PENDING_REVIEW','ALGORITHM_UNAVAILABLE','ERROR','UNCERTAIN'):return current[-1]
            time.sleep(.1)
        raise AssertionError('Real protected task did not settle')
    result={'kind':'REAL_LOCAL_QWEN_BROWSER_HTTP','source':'REAL_QWEN_NO_RULE_FALLBACK','review_mode':'SYNTHETIC_TEST_AUTOMATED','screenshots':[],'checks':{},'credential_in_browser':False}
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',headless=True,args=['--disable-background-networking','--no-first-run'])
        context=browser.new_context(viewport={'width':1366,'height':768})
        context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(('http://127.0.0.1:8501','http://127.0.0.1:8502','ws://127.0.0.1:8501','ws://127.0.0.1:8502','data:','blob:')) else r.abort())
        page=context.new_page();review=context.new_page()
        def socket(ws):
            def receive(payload):
                body=payload.decode('utf-8',errors='ignore') if isinstance(payload,bytes) else str(payload)
                if any(s in body for s in secrets):result['credential_in_browser']=True
            ws.on('framereceived',receive)
        page.on('websocket',socket);review.on('websocket',socket)
        def shot(name):
            page.wait_for_timeout(250)
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            assert not any(s in page.locator('body').inner_text() for s in secrets)
            page.screenshot(path=str(output/(name+'.png')));result['screenshots'].append(name+'.png')
        def checkbox(text,value=True):
            widget=page.get_by_role('checkbox',name=text,exact=True)
            if widget.is_checked()!=value:page.get_by_text(text,exact=True).click()
        def proposal(goal,operation,tags=None,privacy=False):
            if page.get_by_role('button',name='新建任务会话',exact=True).is_visible():page.get_by_role('button',name='新建任务会话',exact=True).click()
            page.get_by_role('textbox',name='你希望完成什么医疗数据任务？',exact=True).fill(goal)
            checkbox('这项任务必须使用二方隐私计算，不能改成普通明文统计',privacy)
            checkbox('我确认输入仅涉及合成数据，不包含真实患者明文或密钥')
            before=len(data().get('planning_events',[]))
            page.get_by_role('button',name='让 Agent 规划任务',exact=True).click()
            deadline=time.monotonic()+240
            while len(data().get('planning_events',[]))==before and time.monotonic()<deadline:
                page.wait_for_timeout(250)
            events=data().get('planning_events',[]);assert len(events)==before+1
            result.setdefault('planning_attempts',[]).append({'operation':operation,'tags':tags,'status':events[-1]['status']})
            assert events[-1]['status']=='READY',f'Model planning ended with {events[-1]["status"]}'
            page.get_by_role('button',name='确认计划并执行',exact=True).wait_for()
            actual=events[-1]['plan']['tasks']
            assert len(actual)==1 and actual[0]['operation']==operation
            assert actual[0]['data_reference']['cohort'].get('tags')==tags
            assert events[-1]['source']=='REAL_LOCAL_QWEN'
            return actual[0]
        def execute():
            before=len(rows());checkbox('我已核对完整计划，确认申请真实授权与执行')
            page.get_by_role('button',name='确认计划并执行',exact=True).click();row=settled(before)
            if row['status']=='ALGORITHM_UNAVAILABLE':page.get_by_test_id('stAlert').filter(has_text='未启动算法').wait_for()
            else:page.get_by_text(row['plan']['title'],exact=True).wait_for()
            assert page.get_by_role('button',name='确认计划并执行',exact=True).is_disabled()
            return row
        try:
            page.goto('http://127.0.0.1:8501',wait_until='networkidle');page.get_by_role('heading',name='让医疗数据任务安全地执行',exact=True).wait_for()
            for w,h in ((1366,768),(1920,1080)):
                page.set_viewport_size({'width':w,'height':h});shot(f'v2-home-{w}x{h}')
            page.set_viewport_size({'width':1366,'height':768})
            proposal('请统计全部合成患者的人数。','count')
            page.locator('#v2-plan-table').scroll_into_view_if_needed();shot('v2-real-qwen-plan-1366x768')
            row=execute();assert row['status']=='RELEASED'
            page.locator('.approved-result').scroll_into_view_if_needed();shot('v2-real-result-1366x768')
            before=(len(rows()),len(data()['planning_events']));page.reload(wait_until='networkidle');page.get_by_role('heading',name='让医疗数据任务安全地执行',exact=True).wait_for()
            assert before==(len(rows()),len(data()['planning_events'])) and page.locator('.approved-result').count()==0
            result['checks']['refresh_no_replan_or_replay']=True
            states=[]
            for tags,goal in (('XAB','请统计标签为 XAB 的合成患者人数。'),('XAC','统计 XAC 标签组的合成病例总人数。'),('XBC','换一种表述：我想知道标签 XBC 的合成病例总人数。')):
                proposal(goal,'count',tags);row=execute();states.append(row['status'])
            assert states==['RELEASED','RELEASED','NOT_RELEASED'];result['checks']['real_qwen_cross_session_history']=states
            page.get_by_test_id('stAlert').filter(has_text='NOT_RELEASED').scroll_into_view_if_needed();shot('v2-real-risk-not-released-1366x768')
            proposal('请统计全部合成患者的平均年龄。','mean');row=execute();assert row['status']=='PENDING_REVIEW'
            review.goto('http://127.0.0.1:8502',wait_until='networkidle');review.get_by_role('textbox',name='申请者提供的复核编号').fill(row['review_id']);review.get_by_role('button',name='读取复核请求',exact=True).click()
            review.get_by_text('已独立检查这项完整计划，确认作出复核决定',exact=True).click();review.get_by_role('button',name='批准复核',exact=True).click();review.get_by_text('计划已批准 · APPROVED',exact=True).wait_for()
            page.get_by_role('button',name='复核后继续 / 核对同一请求',exact=True).click();page.locator('.approved-result').wait_for()
            page.locator('.approved-result').scroll_into_view_if_needed();shot('v2-reviewed-result-1366x768');result['checks']['independent_reviewer_after_qwen_plan']=True
            task=proposal('请使用 BumbleBee 对合成数据执行 BERT 二方隐私推理。','inference',privacy=True)
            assert task['required_security']=='two_party_mpc';row=execute();assert row['status']=='ALGORITHM_UNAVAILABLE' and not row.get('task_id')
            page.get_by_test_id('stAlert').filter(has_text='未启动算法').scroll_into_view_if_needed();shot('v2-algorithm-unavailable-1366x768')
            result['checks']['crypto_unavailable_no_plaintext_fallback']=True
            page.get_by_role('link',name='隐私计算',exact=True).click();page.get_by_role('heading',name='隐私计算',exact=True).wait_for()
            page.set_viewport_size({'width':1920,'height':1080});shot('v2-capability-registry-1920x1080')
            assert not result['credential_in_browser'];result['status']='PASS'
        except BaseException:
            result['status']='FAIL'
            (output/'browser-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
            page.screenshot(path=str(output/'failure-page.png'));(output/'failure.txt').write_text(traceback.format_exc(),encoding='utf-8');raise
        finally:browser.close()
    (output/'browser-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--deployment',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.deployment,a.output)
