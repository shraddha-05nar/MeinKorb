import os,tempfile,unittest,hashlib
from pathlib import Path
from decimal import Decimal
from datetime import date
from pydantic import ValidationError
from src.receipt import parse,validate,Receipt,Item,money
from src.products import suggest
from src.storage import Store
from src.workflow import process
from src.assistant import answer
from src.vision import available_languages,scan,variants,decode
from fastapi.testclient import TestClient
from src.api import create_app
SAMPLE="ALDI\n09.12.2026\nVollmilch 1,29 A\nHaferflocken 0,99 B\nBananen 2,49 A\nRabatt -0,20 A\nSumme 4,57\nKartenzahlung 4,57"
class Core(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory();self.db=Store(Path(self.tmp.name)/"test.db",url="")
 def tearDown(self): self.tmp.cleanup()
 def receipt(self):
    r=parse(SAMPLE,digest="a"*64);r.items[0].stock=True;r.items[0].quantity=Decimal("1.5");r.items[0].unit="l";return r
 def test_money(self):
    self.assertEqual(money("1.234,56"),Decimal("1234.56"));self.assertEqual(money("0,20-"),Decimal("-0.20"))
    with self.assertRaises(ValueError):money("nan")
 def test_receipt(self):
    r=self.receipt();self.assertEqual(r.store,"ALDI");self.assertEqual(str(r.date),"2026-12-09");self.assertEqual(validate(r),(Decimal("4.57"),[]));self.assertEqual(len(r.items),4)
 def test_missing_total(self):
    r=parse("ALDI\n09.12.2026\nRice 2,49");self.assertIsNone(r.total);self.assertIn("Missing printed total",validate(r)[1])
 def test_mismatch_and_confirmation(self):
    r=self.receipt();r.total=Decimal("7.00")
    with self.assertRaises(ValueError):self.db.save(r,True)
    with self.assertRaises(ValueError):self.db.save(self.receipt(),False)
    self.assertEqual(self.db.receipts(),[])
 def test_invalid_stock(self):
    r=self.receipt();r.items[-1].stock=True
    with self.assertRaises(ValueError):self.db.save(r,True)
 def test_aliases(self):
    self.assertEqual(suggest("Vollmilch 1L")["english"],"Whole milk");self.assertEqual(suggest("BASMATI REIS")["category"],"Grains")
 def test_transaction_stock_duplicate(self):
    r=self.receipt();d=self.db.create_draft(r);self.db.save(r,True,d)
    self.assertEqual(self.db.get_draft(d)["status"],"saved")
    self.assertEqual(self.db.summary("2026-12")["spent"],457)
    batch=self.db.inventory()[0];self.assertEqual(batch["balance"],1500)
    self.db.move(batch["batch_id"],".25","consumed");self.assertEqual(self.db.inventory()[0]["balance"],1250)
    self.db.move(batch["batch_id"],".5","wasted");self.assertEqual(self.db.inventory()[0]["balance"],750)
    with self.assertRaises(ValueError):self.db.move(batch["batch_id"],"1","consumed")
    with self.assertRaises(ValueError):self.db.save(r,True)
    self.assertEqual(self.db.summary("2026-12")["spent"],457)
    self.assertEqual(len(self.db.receipts()),1)
 def test_rollback(self):
    r=self.receipt();r.items[1].quantity=Decimal("-1") # simulate internal write fault after first item
    with self.assertRaises(ValueError):self.db.save(r,True)
    self.assertEqual(self.db.receipts(),[]);self.assertEqual(self.db.inventory(),[])
 def test_draft_original_evidence(self):
    r=self.receipt();d=self.db.create_draft(r);r.raw_text="tampered";rid=self.db.save(r,True,d)
    self.assertEqual(self.db.detail(rid)["raw_text"],SAMPLE)
 def test_persistence(self):
    self.db.save(self.receipt(),True);again=Store(self.db.path,url="")
    self.assertEqual(again.summary("2026-12")["count"],1)
 def test_shopping(self):
    self.db.add_shopping("Milk","2","l");r=self.db.shopping()[0];self.assertEqual(r["qty"],2000)
    self.db.toggle_shopping(r["id"],True);self.assertEqual(self.db.shopping()[0]["done"],1);self.db.delete_shopping(r["id"]);self.assertEqual(self.db.shopping(),[])
 def test_workflow_and_assistant(self):
    self.assertEqual(process(SAMPLE)["status"],"review");self.db.save(self.receipt(),True)
    ans=answer(self.db,"What did I spend in 2026-12?");self.assertEqual(ans["data"]["spent"],457)
    self.assertTrue(answer(self.db,"How does adaptive threshold work?")["sources"])
 def test_api_end_to_end(self):
    client=TestClient(create_app(self.db,token="test-secret"));self.assertEqual(client.get("/api/summary").status_code,401)
    headers={"Authorization":"Bearer test-secret"}
    response=client.post("/api/parse",json={"text":SAMPLE},headers=headers);self.assertEqual(response.status_code,200,response.text)
    draft=response.json();draft["receipt"]["items"][0]["stock"]=True
    body={"receipt":draft["receipt"],"approved":True,"draft_id":draft["draft_id"]}
    res=client.post("/api/receipts",json=body,headers=headers);self.assertEqual(res.status_code,200,res.text)
    self.assertEqual(client.post("/api/receipts",json=body,headers=headers).status_code,422)
    self.assertEqual(client.get("/api/summary?month=2026-12",headers=headers).json()["spent"],457)
    self.assertEqual(client.get("/api/inventory",headers=headers).json()[0]["balance"],1000)
    self.assertEqual(client.get("/",headers=headers).status_code,200)
    self.assertEqual(client.post("/api/parse",json={"text":SAMPLE,"use_ai":True},headers=headers).status_code,400)
 @unittest.skipUnless("eng" in available_languages(),"Tesseract English required")
 def test_api_image_upload_and_rules(self):
    from unittest.mock import patch
    client=TestClient(create_app(self.db,token="test-secret"));h={"Authorization":"Bearer test-secret"}
    path=Path(__file__).resolve().parents[1]/"fixtures"/"aldi.png"
    response=client.post("/api/scan",files={"file":(path.name,path.read_bytes(),"image/png")},data={"method":"original","language":"eng","auto":"false"},headers=h)
    self.assertEqual(response.status_code,200,response.text);draft=response.json()
    self.assertEqual(draft["receipt"]["total"],"4.57")
    draft["receipt"]["items"][0]["stock"]=True
    result=client.post("/api/receipts",json={"receipt":draft["receipt"],"approved":True,"draft_id":draft["draft_id"]},headers=h)
    self.assertEqual(result.status_code,200,result.text)
    self.assertEqual(client.post("/api/rules",json={"budget_alert_pct":90,"low_stock_quantity":2},headers=h).status_code,200)
    self.assertEqual(client.get("/api/rules",headers=h).json(),{"budget_alert_pct":90,"low_stock_quantity":2})
    with patch.dict(os.environ,{"STUDBUD_WEBHOOK_TOKEN":"webhook-test"}):
        self.assertEqual(client.get("/api/alerts?month=2026-12").status_code,401)
        alert=client.get("/api/alerts?month=2026-12",headers={"X-Webhook-Token":"webhook-test"})
        self.assertEqual(alert.status_code,200,alert.text);self.assertEqual(alert.json()["low_stock_count"],1)
 @unittest.skipUnless("eng" in available_languages(),"Tesseract English required")
 def test_real_ocr(self):
    path=Path(__file__).resolve().parents[1]/"fixtures"/"aldi.png"
    r,meta=scan(path.read_bytes(),path.name,"original","eng",auto=False)
    self.assertEqual(r.total,Decimal("4.57"),r.raw_text);self.assertEqual(len(r.items),4,r.raw_text)
    self.assertEqual(meta["languages"],"eng")
 def test_pdf(self):
    import fitz
    doc=fitz.open();p=doc.new_page();p.insert_text((60,60),"ALDI");data=doc.tobytes();doc.close()
    self.assertEqual(len(decode(data,"test.pdf")),1)
if __name__=="__main__":unittest.main()
