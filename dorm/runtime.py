"""后台任务只处理普通Python数据；Streamlit界面在主线程轮询。"""
import copy,threading,time

def duration(seconds):
    seconds=max(0,int(seconds));minutes,remainder=divmod(seconds,60)
    return f'{seconds}秒（{minutes}分钟{remainder:02d}秒）'

class AllocationJob:
    def __init__(self,solver,people,cfg,seconds,locks,epsilon_values,caps=None,source_key=None):
        self.started=time.monotonic();self.finished=None
        self.context=copy.deepcopy(dict(people=people,cfg=cfg,seconds=seconds,locks=locks,epsilon_values=epsilon_values,caps=caps,source_key=source_key))
        self._lock=threading.Lock();self._done=threading.Event()
        self._progress=dict(stage='准备运行',state='preparing',index=1,total=1+len(epsilon_values),completed=0,stage_started=self.started)
        self._stages=[{'label':'阶段一','status':'waiting','start':None,'end':None}]+[{'label':f'ε={v:.2f}','status':'waiting','start':None,'end':None} for v in epsilon_values]
        self._result=None;self._error=None
        self.thread=threading.Thread(target=self._work,args=(solver,),daemon=True,name='dorm-allocation')
    def start(self):
        self.thread.start();return self
    def _update(self,event):
        with self._lock:
            if event.get('index')!=self._progress.get('index'):
                self._progress['stage_started']=time.monotonic()
            self._progress.update(event)
            index=event.get('index',1)-1
            if 0<=index<len(self._stages) and event.get('state')!='finished':
                stage=self._stages[index];stage['label']=event.get('stage',stage['label'])
                if stage['start'] is None: stage['start']=time.monotonic()
                stage['status']='done' if event.get('state')=='stage_complete' else 'running'
                if stage['status']=='done': stage['end']=time.monotonic()
            if event.get('state')=='finished':
                for stage in self._stages:
                    if stage['status']=='waiting': stage['status']='skipped'
    def _work(self,solver):
        try:
            ctx=self.context
            result=solver(ctx['people'],ctx['cfg'],ctx['seconds'],locks=ctx['locks'],epsilon_values=ctx['epsilon_values'],caps=ctx['caps'],progress=self._update)
            with self._lock: self._result=result
        except Exception as e:
            with self._lock:
                self._error=f'{type(e).__name__}：{e}'
                for stage in self._stages:
                    if stage['status']=='running': stage['status']='error';stage['end']=time.monotonic()
        finally:
            with self._lock: self.finished=time.monotonic()
            self._done.set()
    @property
    def done(self): return self._done.is_set()
    def snapshot(self):
        with self._lock:
            snapshot=copy.deepcopy(self._progress)
            now=self.finished or time.monotonic()
            snapshot.update(done=self.done,elapsed=now-self.started,stage_elapsed=now-snapshot['stage_started'],error=self._error)
            snapshot['stages']=[{'label':s['label'],'status':s['status'],'elapsed':(s['end'] or now)-s['start'] if s['start'] is not None else 0.,'value':int(s['status']=='done')} for s in self._stages]
            return snapshot
    def outcome(self):
        if not self.done: raise RuntimeError('任务尚未完成')
        with self._lock:
            if self._error: raise RuntimeError(self._error)
            return self._result
