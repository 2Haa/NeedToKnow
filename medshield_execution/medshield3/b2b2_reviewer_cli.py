"""Independent reviewer CLI. Uses a distinct authenticated reviewer account."""
import getpass,json
from .b2a_client import B2Client

def main():
    token=getpass.getpass('独立复核人员凭据：');client=B2Client(token)
    rid=input('复核编号：').strip()
    if not rid:return
    try:
        details=client.review_details(rid)
        print('待复核的申请范围（不含候选结果）：',json.dumps(details,ensure_ascii=False,indent=2))
        choice=input('批准输入 approve，拒绝输入 reject：').strip().lower()
        if choice not in ('approve','reject'):print('已取消。');return
        print('复核状态：',client.review_decision(rid,choice=='approve')['status'])
    except Exception:print('复核不可用或无权处理。')

if __name__=='__main__':main()
