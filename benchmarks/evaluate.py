"""Reproducible labelled fixture evaluation. Synthetic examples are not real-world accuracy."""
import argparse,json,time
from pathlib import Path
from decimal import Decimal
from collections import Counter
from src.vision import scan
from src.receipt import validate,money
from src.products import normalize
from src.ai import extract_with_llm
def ratio(a,b):return round(a/b,4) if b else 0
def evaluate(fixtures,language,allow_ai=False):
    rows=[]
    for f in sorted(Path(fixtures).glob("*.json")):
        img=f.with_suffix(".png")
        if not img.exists():continue
        gold=json.loads(f.read_text());expected=Counter((normalize(i["name"]),money(i["price"]),Decimal(i["quantity"])) for i in gold["items"])
        for method in ["original","gray","fixed","adaptive"]+ (["hybrid"] if allow_ai else []):
            start=time.monotonic()
            try:
                r,meta=scan(img.read_bytes(),img.name,"adaptive" if method=="hybrid" else method,language)
                if method=="hybrid":r=extract_with_llm(r.raw_text,True)
                predicted=Counter((normalize(i.name),i.price,i.quantity) for i in r.items)
                tp=sum((expected&predicted).values());fp=sum(predicted.values())-tp;fn=sum(expected.values())-tp
                e_names=Counter((normalize(i["name"]),Decimal(i["quantity"])) for i in gold["items"]);p_names=Counter((normalize(i.name),i.quantity) for i in r.items)
                matched=sum((e_names&p_names).values())
                rows.append(dict(fixture=f.stem,method=method,language=meta["languages"],tp=tp,fp=fp,fn=fn,precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),f1=ratio(2*tp,2*tp+fp+fn),price_accuracy_on_name_qty_matches=ratio(tp,matched),correct_printed_total=r.total==money(gold["total"]),reconciled=not validate(r)[1],seconds=round(time.monotonic()-start,3),issues=validate(r)[1]))
            except Exception as e:rows.append(dict(fixture=f.stem,method=method,error=type(e).__name__+": "+str(e)[:200]))
    aggregate={}
    for m in sorted(set(r["method"] for r in rows)):
        rs=[x for x in rows if x["method"]==m and "tp" in x];tp=sum(x["tp"] for x in rs);fp=sum(x["fp"] for x in rs);fn=sum(x["fn"] for x in rs)
        aggregate[m]={"successful_fixtures":len(rs),"errors":sum(x["method"]==m and "error" in x for x in rows),"precision":ratio(tp,tp+fp),"recall":ratio(tp,tp+fn),"f1":ratio(2*tp,2*tp+fp+fn),"total_accuracy":ratio(sum(r["correct_printed_total"] for r in rs),len(rs)),"reconciliation_rate":ratio(sum(r["reconciled"] for r in rs),len(rs)),"mean_seconds":ratio(sum(r["seconds"] for r in rs),len(rs))}
    return {"scope":"Synthetic receipts only; not a real-world performance claim","sample_size":len(set(r["fixture"] for r in rows)),"requested_languages":language,"results":rows,"aggregate":aggregate}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--fixtures",default="fixtures");p.add_argument("--output",default="benchmark-results.json");p.add_argument("--language",default="deu+eng");p.add_argument("--allow-ai",action="store_true",help="Send fixture OCR text to configured Gemini (synthetic only)");a=p.parse_args()
    from dotenv import load_dotenv
    load_dotenv()
    result=evaluate(a.fixtures,a.language,a.allow_ai);Path(a.output).write_text(json.dumps(result,indent=2));print(json.dumps(result["aggregate"],indent=2))
