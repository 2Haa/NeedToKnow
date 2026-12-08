"""Linux process-group RSS sampler. Sum RSS may double-count shared pages."""
import os,threading,time
from pathlib import Path

class GroupMemory:
    def __init__(self,interval=.5):
        self.group=os.getpgrp();self.interval=interval;self.stop_event=threading.Event();self.samples=[]
    def sample(self):
        rss=0;count=0;page=os.sysconf('SC_PAGE_SIZE')
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():continue
            try:
                fields=(p/'stat').read_text().rsplit(')',1)[1].split()
                if int(fields[2])!=self.group:continue
                rss+=int((p/'statm').read_text().split()[1])*page;count+=1
            except (OSError,ValueError,IndexError):continue
        return rss,count
    def loop(self):
        while not self.stop_event.is_set():
            value,count=self.sample();self.samples.append((time.monotonic(),value,count))
            self.stop_event.wait(self.interval)
    def __enter__(self):
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start();return self
    def __exit__(self,*args):
        self.stop_event.set();self.thread.join(timeout=2)
    def report(self):
        return {'process_group_peak_sum_rss_bytes':max((s[1] for s in self.samples),default=None),'rss_samples':len(self.samples),'sample_interval_seconds':self.interval,'memory_note':'Worker and both party descendants in owned process group; sum RSS double counts shared pages; not PSS, not host memory.'}
