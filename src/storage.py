"""Transactional SQLite by default, optional PostgreSQL (Supabase connection URL)."""
import os, sqlite3, hashlib, json, uuid
from contextlib import contextmanager
from datetime import datetime, timezone, date
from decimal import Decimal
from pathlib import Path
from .receipt import Receipt,validate,cents
from .products import normalize
def now(): return datetime.now(timezone.utc).isoformat()
def uid(): return uuid.uuid4().hex
def qty_int(q):
    d=Decimal(str(q))
    if not d.is_finite() or d<=0 or d>100000 or d!=d.quantize(Decimal(".001")):raise ValueError("Invalid quantity")
    return int(d*1000)
def product_key(i):
    # Keep specific products separate; only aggregate identical corrected names, brand, pack and unit.
    return hashlib.sha256("|".join(normalize(s) for s in (i.name,i.brand,i.pack_size,i.unit)).encode()).hexdigest()
SCHEMA=[
"""CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,digest TEXT UNIQUE NOT NULL,store TEXT NOT NULL,day TEXT NOT NULL,cents INTEGER NOT NULL,raw_text TEXT NOT NULL,source TEXT NOT NULL,created TEXT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS items(id TEXT PRIMARY KEY,receipt_id TEXT NOT NULL REFERENCES receipts(id),original_name TEXT NOT NULL,name TEXT NOT NULL,english TEXT NOT NULL,category TEXT NOT NULL,cents INTEGER NOT NULL,qty INTEGER NOT NULL,unit TEXT NOT NULL,brand TEXT NOT NULL,pack_size TEXT NOT NULL,product_key TEXT NOT NULL,stock INTEGER NOT NULL,expiry TEXT)""",
"""CREATE TABLE IF NOT EXISTS movements(id TEXT PRIMARY KEY,item_id TEXT NOT NULL REFERENCES items(id),delta INTEGER NOT NULL,reason TEXT NOT NULL,created TEXT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS drafts(id TEXT PRIMARY KEY,digest TEXT NOT NULL,receipt_json TEXT NOT NULL,status TEXT NOT NULL,created TEXT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL)""",
"""CREATE TABLE IF NOT EXISTS shopping(id TEXT PRIMARY KEY,name TEXT NOT NULL,qty INTEGER NOT NULL,unit TEXT NOT NULL,done INTEGER NOT NULL DEFAULT 0)""",
"""CREATE INDEX IF NOT EXISTS items_product_idx ON items(product_key)""",
"""CREATE INDEX IF NOT EXISTS movements_item_idx ON movements(item_id)""",
"""CREATE INDEX IF NOT EXISTS receipts_day_idx ON receipts(day)"""]
class Store:
    def __init__(self,path=None,url=None):
        self.url=url if url is not None else os.getenv("DATABASE_URL","")
        self.path=str(path or os.getenv("STUDBUD_DB","data/studbud.db"))
        self.pg=bool(self.url)
        if not self.pg: Path(self.path).parent.mkdir(parents=True,exist_ok=True)
        self.init()
    @contextmanager
    def connect(self,write=False):
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            c=psycopg.connect(self.url,row_factory=dict_row)
        else:
            c=sqlite3.connect(self.path,timeout=10)
            c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON")
        try:
            if write and not self.pg:c.execute("BEGIN IMMEDIATE")
            yield c
            c.commit()
        except BaseException:
            c.rollback();raise
        finally:c.close()
    def sql(self,c,query,params=()):
        return c.execute(query.replace("?","%s") if self.pg else query,params)
    def rows(self,c,query,params=()): return [dict(row) for row in self.sql(c,query,params).fetchall()]
    def init(self):
        with self.connect(True) as c:
            for q in SCHEMA:self.sql(c,q)
    def create_draft(self,r):
        draft=uid()
        with self.connect(True) as c:self.sql(c,"INSERT INTO drafts VALUES(?,?,?,?,?)",(draft,r.digest,r.model_dump_json(),"review",now()))
        return draft
    def get_draft(self,draft):
        with self.connect() as c:
            rows=self.rows(c,"SELECT * FROM drafts WHERE id=?",(draft,))
        if not rows:raise ValueError("Draft not found")
        return {"id":draft,"status":rows[0]["status"],"receipt":json.loads(rows[0]["receipt_json"])}
    def pending_drafts(self):
        with self.connect() as c:return [{"id":x["id"],"created":x["created"],"store":json.loads(x["receipt_json"])["store"]} for x in self.rows(c,"SELECT * FROM drafts WHERE status='review' ORDER BY created DESC LIMIT 50")]
    def save(self,r:Receipt,approved:bool,draft_id=None):
        subtotal,issues=validate(r)
        if not approved:issues.append("Review confirmation is required")
        if issues:raise ValueError("; ".join(issues))
        with self.connect(True) as c:
            if draft_id:
                q="SELECT * FROM drafts WHERE id=?"+(" FOR UPDATE" if self.pg else "")
                rows=self.rows(c,q,(draft_id,))
                if not rows or rows[0]["status"]!="review":raise ValueError("Draft missing or already saved")
                draft=rows[0];original=Receipt.model_validate_json(draft["receipt_json"])
                r=r.model_copy(update={"digest":draft["digest"],"raw_text":original.raw_text,"source":original.source})
            digest=r.digest or hashlib.sha256(json.dumps([r.store,str(r.date),str(r.total),[(i.name,str(i.price),str(i.quantity),i.unit) for i in r.items]],ensure_ascii=False).encode()).hexdigest()
            if self.rows(c,"SELECT id FROM receipts WHERE digest=?",(digest,)):raise ValueError("Duplicate receipt")
            rid=uid()
            try:self.sql(c,"INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?)",(rid,digest,r.store,str(r.date),cents(r.total),r.raw_text,r.source,now()))
            except Exception as e:
                if "unique" in str(e).lower() or "duplicate" in str(e).lower():raise ValueError("Duplicate receipt") from e
                raise
            for i in r.items:
                iid=uid()
                self.sql(c,"INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(iid,rid,i.original_name or i.name,i.name,i.english,i.category,cents(i.price),qty_int(i.quantity),i.unit,i.brand,i.pack_size,product_key(i),int(i.stock),str(i.expiry) if i.expiry else None))
                if i.stock:self.sql(c,"INSERT INTO movements VALUES(?,?,?,?,?)",(uid(),iid,qty_int(i.quantity),"purchase",now()))
            if draft_id:self.sql(c,"UPDATE drafts SET status='saved',receipt_json=? WHERE id=?",(r.model_dump_json(),draft_id))
        return rid
    def receipts(self,month=None):
        with self.connect() as c:
            return self.rows(c,"SELECT id,store,day,cents,source,created FROM receipts"+(" WHERE substr(day,1,7)=?" if month else "")+" ORDER BY day DESC,created DESC",(month,) if month else ())
    def detail(self,rid):
        with self.connect() as c:
            rows=self.rows(c,"SELECT * FROM receipts WHERE id=?",(rid,))
            if not rows:raise ValueError("Receipt not found")
            return {**rows[0],"items":self.rows(c,"SELECT * FROM items WHERE receipt_id=? ORDER BY id",(rid,))}
    def inventory(self):
        with self.connect() as c:return self.rows(c,"""SELECT i.id AS batch_id,i.product_key,i.name,i.english,i.category,i.brand,i.pack_size,i.unit,i.expiry,r.store,r.day,COALESCE(SUM(m.delta),0) AS balance FROM items i JOIN receipts r ON r.id=i.receipt_id LEFT JOIN movements m ON i.id=m.item_id WHERE i.stock=1 GROUP BY i.id,i.product_key,i.name,i.english,i.category,i.brand,i.pack_size,i.unit,i.expiry,r.store,r.day ORDER BY i.name,i.expiry,r.day""")
    def move(self,batch_id,qty,reason):
        if reason not in ("consumed","wasted","adjust_in","adjust_out"):raise ValueError("Invalid movement reason")
        value=qty_int(qty);delta=value if reason=="adjust_in" else -value
        with self.connect(True) as c:
            q="SELECT id FROM items WHERE id=? AND stock=1"+(" FOR UPDATE" if self.pg else "")
            if not self.rows(c,q,(batch_id,)):raise ValueError("Stock batch not found")
            b=self.rows(c,"SELECT COALESCE(SUM(delta),0) AS balance FROM movements WHERE item_id=?",(batch_id,))[0]["balance"]
            if b+delta<0:raise ValueError("Not enough stock")
            self.sql(c,"INSERT INTO movements VALUES(?,?,?,?,?)",(uid(),batch_id,delta,reason,now()))
    def movements(self):
        with self.connect() as c:return self.rows(c,"SELECT m.*,i.name,i.unit FROM movements m JOIN items i ON i.id=m.item_id ORDER BY m.created DESC LIMIT 100")
    def summary(self,month):
        with self.connect() as c:
            spent=self.rows(c,"SELECT COALESCE(SUM(cents),0) AS spent,COUNT(*) AS count FROM receipts WHERE substr(day,1,7)=?",(month,))[0]
            cats=self.rows(c,"SELECT i.category,SUM(i.cents) AS cents FROM items i JOIN receipts r ON r.id=i.receipt_id WHERE substr(r.day,1,7)=? GROUP BY i.category ORDER BY SUM(i.cents) DESC",(month,))
            budget=self.rows(c,"SELECT value FROM settings WHERE key=?",("budget:"+month,))
            waste=self.rows(c,"SELECT i.name,i.unit,SUM(-m.delta) AS qty FROM movements m JOIN items i ON i.id=m.item_id WHERE reason='wasted' AND substr(m.created,1,7)=? GROUP BY i.name,i.unit",(month,))
        b=int(budget[0]["value"]) if budget else 25000
        return {**spent,"budget":b,"remaining":b-spent["spent"],"categories":cats,"waste":waste,"month":month}
    def set_setting(self,key,value):
        with self.connect(True) as c:self.sql(c,"INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,str(value)))
    def prices(self):
        with self.connect() as c:return self.rows(c,"SELECT i.product_key,i.name,i.english,i.unit,i.brand,i.pack_size,i.qty,i.cents,r.store,r.day FROM items i JOIN receipts r ON r.id=i.receipt_id WHERE i.cents>=0 AND i.category<>'Adjustment' ORDER BY r.day DESC")
    def shopping(self):
        with self.connect() as c:return self.rows(c,"SELECT * FROM shopping ORDER BY done,name")
    def add_shopping(self,name,qty,unit):
        if not name.strip() or not unit.strip():raise ValueError("Name and unit required")
        with self.connect(True) as c:self.sql(c,"INSERT INTO shopping VALUES(?,?,?,?,0)",(uid(),name.strip(),qty_int(qty),unit.strip()))
    def toggle_shopping(self,id,done):
        with self.connect(True) as c:self.sql(c,"UPDATE shopping SET done=? WHERE id=?",(int(done),id))
    def delete_shopping(self,id):
        with self.connect(True) as c:self.sql(c,"DELETE FROM shopping WHERE id=?",(id,))
