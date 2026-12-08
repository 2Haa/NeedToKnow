# MedShield Agent 3.0 · 正式产品网站

从封版后的前端检查点 `285715f` 新建 `frontend/competition-product-site`。先完成官网首页，在真实 Edge 检查首屏、长页及进入工作台的链接，修正宽屏标题换行，再在 `099da59` 保存首页检查点。随后完善四个业务页面与统一平台导航。

## 参考核验与原创视觉

实际访问了用户指定的模板详情及在线预览。详情与外框返回 HTTP 200。内嵌示例是 **Staybari** 酒店网站，实际页面返回 200；官方桌面长图也返回 200，图像为 1280×9173。已核对大标题与主视觉、深色底和统一强调色、图文段落、成组场景及页脚组织。MedShield 将这套页面节奏转为原创深海蓝与青绿色品牌、SVG 信任边界图、两项技术能力、四步架构、应用场景和入口；参考站的图像、文字与源码均未进入交付。 [参考详情](https://www.mobanwang.com/mb/202606/23173.html) · [在线预览](https://www.mobanwang.com/mb/demo/23173/) · [实际内嵌页面](https://demo.mobanwang.com/mb/lo202602/202602098/html/index.html)

## 真实 Edge 截图

| 页面 | 1366×768 | 1920×1080 |
| --- | --- | --- |
| 产品首页 | [截图](../verification/product-site/screens/product-home-1366x768.png) | [截图](../verification/product-site/screens/product-home-1920x1080.png) |
| 智能任务工作台 | [截图](../verification/product-site/screens/web-workbench-1366x768.png) | [截图](../verification/product-site/screens/web-workbench-1920x1080.png) |
| 跨会话隐私防护 | [截图](../verification/product-site/screens/web-privacy-receipts-1366x768.png) | [截图](../verification/product-site/screens/web-privacy-receipts-1920x1080.png) |
| 隐私计算中心 | [截图](../verification/product-site/screens/web-capabilities-1366x768.png) | [截图](../verification/product-site/screens/web-capabilities-1920x1080.png) |
| 任务与隐私记录 | [截图](../verification/product-site/screens/web-records-1366x768.png) | [截图](../verification/product-site/screens/web-records-1920x1080.png) |

[官网完整长图](../verification/product-site/screens/product-home-full-1920.png) · [390×844 移动版](../verification/product-site/screens/product-home-mobile-390x844.png) · [独立复核入口](../verification/product-site/screens/platform-reviewer-1366x768.png) · [任务审计明细](../verification/product-site/screens/web-record-details-1366x768.png)

官网为工作台端口的默认入口。点击进入工作台后，沿用原同源 BFF 的会话、健康状态及业务 API。独立复核仍由 8502 上的真实受信身份提供。工作台加入三阶段导航与当前方案的定位；隐私页保留按会话筛选的真实披露时间线，并突出模型意见和确定性核验；计算页并排核对两种执行器的安装、可运行和验证状态，显示真实 BERT 任务的筛选依据；记录页提供任务概况、筛选、回执和只读审计明细。

## 验收与运行边界

- TypeScript 与 Vite 构建通过，BFF 10 项、Node 3 项通过。保留 Vite 的 Ant Design 模块指令与主包体积提示。
- Edge 首页验收在独立合成部署中运行，核对两种桌面尺寸、移动导航和入口。首页到工作台只读取实际服务状态，POST 与账本事件均为零。
- 真实业务回归覆盖 Qwen 双指标、独立复核、GENERALIZE、批准报告、598/599 澄清、跨会话阻断、审计筛选和双引擎资格对照。正常重启、独立病例和受控模型故障分别记录。
- 两套 BumbleBee 的真实登记仍为待接入，页面以现有 API 状态及已核验证据为准。无已验证性能时显示空状态。
- 首轮隔离启动发现原演示端口被占用。先在原服务上完成 GET-only 实拍与入口核对；用户确认后通过原启动器正常停服，再用新目录运行端到端验收。汇总命令曾因 PowerShell 保留变量名报告赋值错误，各浏览器阶段以各自 PASS 记录和日志复核。

[首页验收](../verification/product-site/edge-homepage.json) · [主流程](../verification/product-site/edge-live.json) · [重启](../verification/product-site/edge-restart.json) · [病例](../verification/product-site/edge-cases.json) · [故障](../verification/product-site/edge-fault.json)

## 启动

启动 Ollama 后，在原项目目录运行普通启动命令。前端产物已构建，现有演示继续使用原部署目录。

```powershell
Set-Location -LiteralPath 'D:\research software\python\MedShield-Agent-3.0'
.\scripts\dev.ps1
```

打开 [产品首页](http://127.0.0.1:8501/) 或 [独立复核](http://127.0.0.1:8502/)。正常停止使用 `./scripts/dev.ps1 -Stop`。
