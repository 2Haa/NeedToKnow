"""Real browser against two running Streamlit processes and the real P0 service.

Run explicitly; screenshots use only approved UI content. No clinical truth input.
"""
import argparse,json,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect

EDGE=Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe')

def run(deployment,output):
    deployment=Path(deployment);output=Path(output);output.mkdir(parents=True,exist_ok=False)
    cfg=json.loads((deployment/'clients/workspace.json').read_bytes());reviewer_cfg=json.loads((deployment/'clients/reviewer.json').read_bytes())
    secrets=[cfg['credential'],cfg['approval_token'],reviewer_cfg['credential']]
    history=Path(cfg['history_path']);result={'kind':'REAL_LOCAL_BROWSER_AND_HTTP','review_action_mode':'SYNTHETIC_TEST_AUTOMATED','screenshots':[],'checks':{},'secret_in_browser':False}
    def records():return json.loads(history.read_text(encoding='utf-8'))['operations'] if history.exists() else []
    def await_record(count):
        for _ in range(200):
            rows=records()
            if len(rows)>=count and rows[-1]['status'] in ('RELEASED','NOT_RELEASED','PENDING_REVIEW','ERROR','UNCERTAIN'):return rows[-1]
            time.sleep(.1)
        raise AssertionError('UI action did not settle')
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=str(EDGE),headless=True,args=['--disable-background-networking','--no-first-run'])
        context=browser.new_context(viewport={'width':1366,'height':768},device_scale_factor=1)
        context.route('**/*',lambda route:route.continue_() if route.request.url.startswith(('http://127.0.0.1:8501','http://127.0.0.1:8502','ws://127.0.0.1:8501','ws://127.0.0.1:8502','data:','blob:')) else route.abort())
        page=context.new_page();review=context.new_page()
        def socket_frames(ws):
            def received(payload):
                text=payload.decode('utf-8',errors='ignore') if isinstance(payload,bytes) else str(payload)
                if any(s in text for s in secrets):result['secret_in_browser']=True
            ws.on('framereceived',received)
        page.on('websocket',socket_frames);review.on('websocket',socket_frames)
        def inspect(page):
            text=page.locator('body').inner_text()
            assert not any(s in text for s in secrets)
            assert not page.evaluate('document.documentElement.scrollWidth > innerWidth + 1')
        def screenshot(page,name,full=False):
            page.wait_for_timeout(250);inspect(page);path=output/(name+'.png');page.screenshot(path=str(path),full_page=full);result['screenshots'].append(path.name)
        def navigate_scenario(key):
            page.goto('http://127.0.0.1:8501',wait_until='networkidle')
            action={'legal':'开始合法查询','composition':'开始组合查询演示','alternative':'查看安全替代流程','review':'进入独立复核流程'}[key]
            page.get_by_role('button',name=action,exact=True).click()
            page.get_by_role('heading',name='智能任务工作台',exact=True).wait_for()
            selected={'legal':'合法科研统计','composition':'跨会话组合披露','alternative':'可信安全替代','review':'独立复核任务'}[key]
            expect(page.get_by_role('combobox',name='选择演示任务')).to_have_value(selected)
        def submit():
            before=len(records())
            consent=page.get_by_text('确认上述完整方案，并申请真实后端授权与执行',exact=True)
            details=page.get_by_test_id('stExpander').filter(has=page.get_by_text('结构化任务方案',exact=True)).locator(':scope > details')
            if details.get_attribute('open') is None:details.locator(':scope > summary').click()
            consent.wait_for(state='visible')
            consent.click()
            page.get_by_role('button',name='确认方案并申请执行',exact=True).click()
            row=await_record(before+1);page.get_by_text(row['plan']['title'],exact=True).wait_for();page.wait_for_timeout(250);return row
        page.goto('http://127.0.0.1:8501',wait_until='networkidle');page.get_by_role('heading',name='医疗数据智能隐私防护平台').wait_for()
        for w,h in ((1366,768),(1920,1080)):
            page.set_viewport_size({'width':w,'height':h});screenshot(page,f'overview-{w}x{h}')
        page.set_viewport_size({'width':1366,'height':768});navigate_scenario('legal');row=submit();assert row['status']=='RELEASED'
        page.locator('.approved-result .value').wait_for();assert page.locator('.approved-result .value').inner_text().replace(',','').isdigit()
        screenshot(page,'workbench-approved-1366x768',full=True)
        count=len(records());page.reload(wait_until='networkidle');page.get_by_role('heading',name='智能任务工作台').wait_for();assert len(records())==count
        assert page.locator('.approved-result').count()==0
        result['checks']['refresh_does_not_replay_or_cache_medical_values']=True
        navigate_scenario('composition');chain=[]
        for _ in range(3):chain.append(submit()['status'])
        assert chain==['RELEASED','RELEASED','NOT_RELEASED'];result['checks']['cross_session_composition']=chain
        table=page.locator('.ms-table')
        assert table.locator('tbody tr td:last-child').all_text_contents()==chain
        blocked=page.get_by_test_id('stAlert').filter(has_text='NOT_RELEASED')
        for w,h in ((1366,768),(1920,1080)):
            page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(300)
            # Submission retains the old form scroll position across reruns.
            # Scroll normally to the result; do not alter DOM content or styles.
            page.get_by_test_id('stMain').evaluate('(el)=>{el.scrollTop=0}')
            blocked.scroll_into_view_if_needed();page.wait_for_timeout(200)
            for element in (table,blocked):
                box=element.bounding_box();assert box and box['y']>=0 and box['y']+box['height']<=h
            screenshot(page,f'composition-not-released-{w}x{h}')
        result['checks']['all_three_real_receipts_and_denial_visible']=True
        page.set_viewport_size({'width':1366,'height':768})
        navigate_scenario('review');row=submit();assert row['status']=='PENDING_REVIEW'
        review.goto('http://127.0.0.1:8502',wait_until='networkidle');review.get_by_role('heading',name='独立复核工作台').wait_for()
        review.get_by_role('textbox',name='申请者提供的复核编号').fill(row['review_id']);review.get_by_role('button',name='读取复核请求',exact=True).click()
        review.get_by_text('已独立检查这项完整计划，确认作出复核决定',exact=True).click()
        screenshot(review,'independent-review-pending-1366x768')
        review.get_by_role('button',name='批准复核',exact=True).click();review.get_by_text('计划已批准 · APPROVED',exact=True).wait_for()
        page.get_by_role('button',name='复核后继续 / 核对同一请求',exact=True).click()
        for _ in range(200):
            if records()[-1]['status']=='RELEASED':break
            time.sleep(.1)
        assert records()[-1]['status']=='RELEASED';result['checks']['independent_reviewer_real_approval']=True
        navigate_scenario('alternative');row=submit();assert row['status']=='NOT_RELEASED'
        page.get_by_role('button',name='请求可用替代方案',exact=True).click()
        confirm=page.get_by_role('button',name='确认替代并重新申请',exact=True);assert confirm.is_disabled()
        before=len(records());page.reload(wait_until='networkidle');assert len(records())==before
        page.get_by_text('我理解语义变化，确认创建新的替代任务并重新申请授权',exact=True).click();confirm.click()
        alternative=await_record(before+1);assert alternative['status']=='RELEASED' and alternative['task_id']!=row['task_id']
        result['checks']['explicit_generalize_new_task']=True
        distribution=page.locator('.ms-table')
        distribution.wait_for();assert distribution.locator('tbody tr').count()==6
        for w,h in ((1366,768),(1920,1080)):
            page.set_viewport_size({'width':w,'height':h});page.wait_for_timeout(300)
            distribution.scroll_into_view_if_needed();page.wait_for_timeout(200)
            box=distribution.bounding_box();assert box and box['y']>=0 and box['y']+box['height']<=h
            assert distribution.locator('tbody tr').count()==6
            screenshot(page,f'generalize-approved-{w}x{h}')
        result['checks']['six_approved_histogram_rows_visible_without_internal_scroll']=True
        page.get_by_role('link',name='隐私防护中心').click();page.get_by_role('heading',name='隐私防护中心',exact=True).wait_for();screenshot(page,'privacy-center-1920x1080')
        page.get_by_role('link',name='审计与实验').click();page.get_by_role('tab',name='已验收历史实验').click();screenshot(page,'historical-http-evidence-1920x1080')
        page.get_by_role('tab',name='实时客户端回执').click()
        with page.expect_download() as downloaded:
            page.get_by_role('button',name='下载客户端执行摘要（无医疗数值）',exact=True).click()
        downloaded.value.save_as(str(output/'client-summary.json'))
        exported=(output/'client-summary.json').read_text(encoding='utf-8');metadata=json.loads(exported)
        assert all('artifact' not in r for r in metadata['operations']) and not any(s in exported for s in secrets)
        result['checks']['real_download_contains_metadata_not_medical_values']=True
        inspect(review);result['checks']['no_credential_or_signing_secret_in_rendered_pages']=True
        assert result['secret_in_browser'] is False
        browser.close()
    result['status']='PASS';(output/'browser-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--deployment',type=Path,required=True);parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    try:run(args.deployment,args.output)
    except BaseException:
        import traceback
        if args.output.is_dir():(args.output/'browser-failure.txt').write_text(traceback.format_exc(),encoding='utf-8')
        raise
