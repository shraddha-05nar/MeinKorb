"""HTTP API. Local single-user by default; hosted mode requires an owner access token."""
import os,secrets,json,hashlib,hmac,re
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Optional
from fastapi import FastAPI,UploadFile,File,Form,HTTPException,Request,Depends
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel,Field
from .receipt import Receipt,validate,cents
from .storage import Store
from .vision import scan,available_languages,cv2
from .workflow import process
from .assistant import answer
from .ai import configured
from .products import suggest
from dotenv import load_dotenv
load_dotenv()
ROOT=Path(__file__).resolve().parents[1]
def create_app(store=None,token=None):
    store=store or Store()
    token=os.getenv("STUDBUD_ACCESS_TOKEN","") if token is None else token
    if os.getenv("STUDBUD_HOSTED")=="1" and (len(token)<24 or not store.pg):raise RuntimeError("Hosted mode requires a long owner token and DATABASE_URL (persistent Postgres)")
    app=FastAPI(title="StudBud AI",version="2.0")
    origins=[x.strip() for x in os.getenv("STUDBUD_FRONTEND_ORIGINS","").split(",") if x.strip()]
    if origins:app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=["GET","POST","DELETE","PATCH"],allow_headers=["Authorization","Content-Type","X-Webhook-Token"])
    def authorize(req:Request):
        if token and not hmac.compare_digest(req.headers.get("Authorization",""),"Bearer "+token):raise HTTPException(401,"Access token required")
        if not token and req.client and req.client.host not in ("127.0.0.1","::1","localhost","testclient"):raise HTTPException(403,"Set an access token before exposing backend")
    def month_check(month):
        if not re.fullmatch(r"20\d{2}-(0[1-9]|1[0-2])",month):raise HTTPException(422,"Month must be YYYY-MM")
        return month
    def draft(r,meta,use_ai=False,consent=False):
        warning=""
        if use_ai and not consent:raise HTTPException(400,"Explicit permission required for remote AI")
        if use_ai:
            state=process(r.raw_text,True,consent);a=Receipt.model_validate(state["result"])
            a.digest=r.digest;a.source=r.source+"+"+a.source;r=a;warning=state.get("warning","")
        _,issues=validate(r)
        return {"draft_id":store.create_draft(r),"receipt":r.model_dump(mode="json"),"issues":issues,"meta":meta,"warning":warning}
    @app.get("/api/health")
    def health():return {"ok":True,"authentication_required":bool(token)}
    @app.get("/api/status",dependencies=[Depends(authorize)])
    def status():return {"languages":available_languages(),"opencv":cv2 is not None,"gemini":configured(),"storage":"PostgreSQL" if store.pg else "SQLite"}
    @app.post("/api/scan",dependencies=[Depends(authorize)])
    def scan_file(file:UploadFile=File(...),method:str=Form("adaptive"),language:str=Form("deu+eng"),rotate:int=Form(0),crop:str=Form(""),auto:bool=Form(True),use_ai:bool=Form(False),consent:bool=Form(False)):
        try:
            if rotate not in (0,90,180,270):raise ValueError("Invalid rotation")
            if language not in ("deu+eng","eng","deu"):raise ValueError("Invalid language")
            data=file.file.read(15*1024*1024+1)
            r,meta=scan(data,file.filename or "",method,language,rotate,json.loads(crop) if crop else None,auto)
            return draft(r,meta,use_ai,consent)
        except HTTPException:raise
        except Exception as e:raise HTTPException(422,str(e)[:250])
    class TextInput(BaseModel):
        text:str=Field(max_length=100000,min_length=1)
        use_ai:bool=False
        consent:bool=False
    @app.post("/api/parse",dependencies=[Depends(authorize)])
    def parse_text(body:TextInput):
        from .receipt import parse
        r=parse(body.text,source="manual-text",digest=hashlib.sha256(body.text.encode()).hexdigest())
        return draft(r,{},body.use_ai,body.consent)
    @app.get("/api/drafts",dependencies=[Depends(authorize)])
    def drafts():return store.pending_drafts()
    @app.get("/api/drafts/{id}",dependencies=[Depends(authorize)])
    def resume(id:str):
        try:return store.get_draft(id)
        except ValueError as e:raise HTTPException(404,str(e))
    class SaveBody(BaseModel):
        receipt:Receipt
        approved:bool=False
        draft_id:Optional[str]=None
    @app.post("/api/receipts",dependencies=[Depends(authorize)])
    def save_receipt(body:SaveBody):
        try:return {"id":store.save(body.receipt,body.approved,body.draft_id)}
        except ValueError as e:raise HTTPException(409 if "Duplicate" in str(e) else 422,str(e))
    @app.get("/api/receipts",dependencies=[Depends(authorize)])
    def expenses(month:str=""):return store.receipts(month_check(month) if month else None)
    @app.get("/api/receipts/{id}",dependencies=[Depends(authorize)])
    def receipt(id:str):
        try:return store.detail(id)
        except ValueError as e:raise HTTPException(404,str(e))
    @app.get("/api/summary",dependencies=[Depends(authorize)])
    def summary(month:str=""):return store.summary(month_check(month or date.today().strftime("%Y-%m")))
    class Budget(BaseModel):
        month:str
        amount:Decimal=Field(ge=0,le=1000000)
    @app.post("/api/budget",dependencies=[Depends(authorize)])
    def budget(b:Budget):
        try:store.set_setting("budget:"+month_check(b.month),cents(b.amount))
        except ValueError as e:raise HTTPException(422,str(e))
        return {"ok":True}
    @app.get("/api/inventory",dependencies=[Depends(authorize)])
    def inventory():return store.inventory()
    class Movement(BaseModel):
        batch_id:str
        quantity:Decimal=Field(gt=0,le=100000)
        reason:str
    @app.post("/api/movements",dependencies=[Depends(authorize)])
    def movement(m:Movement):
        try:store.move(m.batch_id,m.quantity,m.reason)
        except ValueError as e:raise HTTPException(422,str(e))
        return {"ok":True}
    @app.get("/api/movements",dependencies=[Depends(authorize)])
    def movements():return store.movements()
    @app.get("/api/prices",dependencies=[Depends(authorize)])
    def prices():return store.prices()
    @app.get("/api/shopping",dependencies=[Depends(authorize)])
    def shopping():return store.shopping()
    class Shopping(BaseModel):
        name:str=Field(min_length=1,max_length=300)
        quantity:Decimal=Field(gt=0,le=100000)
        unit:str=Field(min_length=1,max_length=40)
    @app.post("/api/shopping",dependencies=[Depends(authorize)])
    def add_shop(s:Shopping):
        try:store.add_shopping(s.name,s.quantity,s.unit)
        except ValueError as e:raise HTTPException(422,str(e))
        return {"ok":True}
    class Toggle(BaseModel):done:bool
    @app.patch("/api/shopping/{id}",dependencies=[Depends(authorize)])
    def toggle(id:str,s:Toggle):store.toggle_shopping(id,s.done);return {"ok":True}
    @app.delete("/api/shopping/{id}",dependencies=[Depends(authorize)])
    def delete_shop(id:str):store.delete_shopping(id);return {"ok":True}
    class Ask(BaseModel):
        question:str=Field(min_length=1,max_length=1000)
        use_ai:bool=False
        consent:bool=False
    @app.post("/api/ask",dependencies=[Depends(authorize)])
    def ask(a:Ask):
        if a.use_ai and not a.consent:raise HTTPException(400,"Explicit remote AI permission required")
        return answer(store,a.question,a.use_ai,a.consent)
    @app.get("/api/suggest",dependencies=[Depends(authorize)])
    def product(name:str):return suggest(name[:300])
    class SemanticRequest(BaseModel):
        name:str=Field(min_length=1,max_length=300)
        consent:bool=False
    @app.post("/api/suggest/semantic",dependencies=[Depends(authorize)])
    def semantic(body:SemanticRequest):
        if not body.consent:raise HTTPException(400,"Permission required to send product name")
        try:
            from .vector import product_candidates
            return product_candidates(body.name)
        except Exception:raise HTTPException(503,"Semantic product index is not configured or available")
    @app.get("/api/rules",dependencies=[Depends(authorize)])
    def get_rules():
        with store.connect() as c:
            settings={x["key"]:x["value"] for x in store.rows(c,"SELECT * FROM settings WHERE key IN ('budget_alert_pct','low_stock_qty')")}
        return {"budget_alert_pct":int(settings.get("budget_alert_pct",80)),"low_stock_quantity":int(settings.get("low_stock_qty",1000))/1000}
    @app.get("/api/alerts")
    def alerts(req:Request,month:str=""):
        month=month or date.today().strftime("%Y-%m")
        webhook=os.getenv("STUDBUD_WEBHOOK_TOKEN","")
        if not webhook or not hmac.compare_digest(req.headers.get("X-Webhook-Token",""),webhook):raise HTTPException(401,"Webhook not authorized")
        s=store.summary(month_check(month))
        with store.connect() as c:
            settings={x["key"]:x["value"] for x in store.rows(c,"SELECT * FROM settings WHERE key IN ('budget_alert_pct','low_stock_qty')")}
        limit=int(settings.get("budget_alert_pct",80));low=int(settings.get("low_stock_qty",1000))
        inventory=store.inventory()
        grouped={}
        for i in inventory:
            grouped[i["product_key"]]=grouped.get(i["product_key"],0)+i["balance"]
        return {"budget_threshold_reached":s["spent"]*100>=s["budget"]*limit,"low_stock_count":sum(v<=low for v in grouped.values()),"month":month,"budget_alert_pct":limit}
    class Rules(BaseModel):
        budget_alert_pct:int=Field(ge=1,le=100)
        low_stock_quantity:Decimal=Field(gt=0,le=100000)
    @app.post("/api/rules",dependencies=[Depends(authorize)])
    def rules(r:Rules):
        from .storage import qty_int
        store.set_setting("budget_alert_pct",r.budget_alert_pct);store.set_setting("low_stock_qty",qty_int(r.low_stock_quantity));return {"ok":True}
    @app.get("/")
    def root():return FileResponse(ROOT/"frontend/index.html")
    app.mount("/assets",StaticFiles(directory=ROOT/"frontend/assets"),name="assets")
    return app
app=create_app()
