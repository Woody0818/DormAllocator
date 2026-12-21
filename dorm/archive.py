"""本机档案：问卷显式导入，方案只有点击保存才持久化；不检查设置重复。"""
import json,sqlite3,uuid
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime,timezone,timedelta
def now(): return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
def encode(value):
    def convert(v):
        if hasattr(v,'item'): return v.item()
        if hasattr(v,'tolist'): return v.tolist()
        raise TypeError(type(v).__name__)
    return json.dumps(value,ensure_ascii=False,default=convert,allow_nan=False)
class Archive:
    def __init__(self,path):
        self.path=Path(path);self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS datasets(id TEXT PRIMARY KEY,name TEXT NOT NULL,created TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS schemes(id TEXT PRIMARY KEY,dataset_id TEXT NOT NULL REFERENCES datasets(id),name TEXT NOT NULL,created TEXT NOT NULL,kind TEXT NOT NULL,parent_id TEXT,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS drafts(base_id TEXT PRIMARY KEY REFERENCES schemes(id),updated TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS adjustment_tasks(base_id TEXT PRIMARY KEY REFERENCES schemes(id),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS participation_scopes(dataset_id TEXT PRIMARY KEY REFERENCES datasets(id),payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS application_configs(id TEXT PRIMARY KEY,dataset_id TEXT NOT NULL REFERENCES datasets(id),base_id TEXT REFERENCES schemes(id),name TEXT NOT NULL,created TEXT NOT NULL,payload TEXT NOT NULL);""")
    @contextmanager
    def connect(self):
        db=sqlite3.connect(str(self.path),timeout=20);db.row_factory=sqlite3.Row;db.execute('PRAGMA foreign_keys=ON')
        try:
            with db: yield db
        finally: db.close()
    def add_dataset(self,name,payload):
        if not name.strip(): raise ValueError('请给问卷命名')
        sid=uuid.uuid4().hex
        with self.connect() as db: db.execute('INSERT INTO datasets VALUES(?,?,?,?)',(sid,name.strip(),now(),encode(payload)))
        return sid
    def datasets(self):
        with self.connect() as db: return [dict(r) for r in db.execute('SELECT id,name,created FROM datasets ORDER BY created DESC,rowid DESC')]
    def dataset(self,sid):
        with self.connect() as db: row=db.execute('SELECT * FROM datasets WHERE id=?',(sid,)).fetchone()
        if row is None: raise ValueError('问卷不存在')
        out=dict(row);out['payload']=json.loads(out['payload']);return out
    def save_scheme(self,dataset_id,name,payload,kind='initial',parent_id=None):
        if not name.strip(): raise ValueError('请给方案命名')
        sid=uuid.uuid4().hex
        with self.connect() as db:
            if parent_id:
                parent=db.execute('SELECT dataset_id FROM schemes WHERE id=?',(parent_id,)).fetchone()
                if parent is None or parent['dataset_id']!=dataset_id: raise ValueError('来源方案与问卷不对应')
            db.execute('INSERT INTO schemes VALUES(?,?,?,?,?,?,?)',(sid,dataset_id,name.strip(),now(),kind,parent_id,encode(payload)))
        return sid
    def schemes(self,dataset_id):
        with self.connect() as db: return [dict(r) for r in db.execute('SELECT id,dataset_id,name,created,kind,parent_id FROM schemes WHERE dataset_id=? ORDER BY created,rowid',(dataset_id,))]
    def scheme(self,sid):
        with self.connect() as db: row=db.execute('SELECT * FROM schemes WHERE id=?',(sid,)).fetchone()
        if row is None: raise ValueError('方案不存在')
        out=dict(row);out['payload']=json.loads(out['payload']);return out
    def save_draft(self,base_id,payload):
        with self.connect() as db: db.execute('INSERT INTO drafts VALUES(?,?,?) ON CONFLICT(base_id) DO UPDATE SET updated=excluded.updated,payload=excluded.payload',(base_id,now(),encode(payload)))
    def draft(self,base_id):
        with self.connect() as db: row=db.execute('SELECT payload FROM drafts WHERE base_id=?',(base_id,)).fetchone()
        return json.loads(row['payload']) if row else None
    def delete_scheme(self,sid):
        """只删除被明确选择的方案及其草稿；派生方案和问卷保留。"""
        with self.connect() as db:
            target=db.execute('SELECT name FROM schemes WHERE id=?',(sid,)).fetchone()
            if target is None: return False
            children=db.execute('SELECT id,payload FROM schemes WHERE parent_id=?',(sid,)).fetchall()
            for child in children:
                payload=json.loads(child['payload']);payload['parent_id']=None
                payload['deleted_parent']={'id':sid,'name':target['name']}
                db.execute('UPDATE schemes SET parent_id=NULL,payload=? WHERE id=?',(encode(payload),child['id']))
            db.execute('DELETE FROM adjustment_tasks WHERE base_id=?',(sid,))
            db.execute('UPDATE application_configs SET base_id=NULL WHERE base_id=?',(sid,))
            db.execute('DELETE FROM drafts WHERE base_id=?',(sid,))
            db.execute('DELETE FROM schemes WHERE id=?',(sid,))
        return True
    def task_spec(self,base_id):
        with self.connect() as db: row=db.execute('SELECT payload FROM adjustment_tasks WHERE base_id=?',(base_id,)).fetchone()
        return json.loads(row['payload']) if row else dict(tasks=[],revisions=[],pairs=[],groups=[],volunteers=[],restrict_rooms=True)
    def save_task_spec(self,base_id,payload):
        with self.connect() as db: db.execute('INSERT INTO adjustment_tasks VALUES(?,?) ON CONFLICT(base_id) DO UPDATE SET payload=excluded.payload',(base_id,encode(payload)))
    def participation_scope(self,dataset_id):
        with self.connect() as db: row=db.execute('SELECT payload FROM participation_scopes WHERE dataset_id=?',(dataset_id,)).fetchone()
        return json.loads(row['payload']) if row else None
    def save_participation_scope(self,dataset_id,payload):
        with self.connect() as db: db.execute('INSERT INTO participation_scopes VALUES(?,?) ON CONFLICT(dataset_id) DO UPDATE SET payload=excluded.payload',(dataset_id,encode(payload)))
    def delete_participation_scope(self,dataset_id):
        with self.connect() as db: db.execute('DELETE FROM participation_scopes WHERE dataset_id=?',(dataset_id,))
    def save_application_config(self,dataset_id,base_id,name,payload):
        if not name.strip(): raise ValueError('请输入申请配置名称')
        sid=uuid.uuid4().hex
        with self.connect() as db:
            base=db.execute('SELECT dataset_id FROM schemes WHERE id=?',(base_id,)).fetchone()
            if base is None or base['dataset_id']!=dataset_id: raise ValueError('配置来源方案与问卷不对应')
            db.execute('INSERT INTO application_configs VALUES(?,?,?,?,?,?)',(sid,dataset_id,base_id,name.strip(),now(),encode(payload)))
        return sid
    def application_configs(self,dataset_id):
        with self.connect() as db: return [dict(r) for r in db.execute('SELECT id,dataset_id,base_id,name,created FROM application_configs WHERE dataset_id=? ORDER BY created DESC,rowid DESC',(dataset_id,))]
    def application_config(self,sid):
        with self.connect() as db: row=db.execute('SELECT * FROM application_configs WHERE id=?',(sid,)).fetchone()
        if row is None: raise ValueError('申请配置不存在')
        out=dict(row);out['payload']=json.loads(out['payload']);return out
    def delete_application_config(self,sid):
        with self.connect() as db: db.execute('DELETE FROM application_configs WHERE id=?',(sid,))
