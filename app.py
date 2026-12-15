"""Workbook-compatible Streamlit UI. Start with streamlit run app.py (local only)."""
import streamlit as st
from datetime import date
from decimal import Decimal
import pandas as pd
from src.vision import scan
from src.receipt import Receipt,Item,validate,parse
from src.storage import Store
from src.workflow import process
from src.products import suggest
from src.assistant import answer
import hashlib
from dotenv import load_dotenv
load_dotenv()
st.set_page_config(page_title="StudBud AI",page_icon="🛒",layout="wide")
st.title("StudBud AI")
st.caption("Local receipt-to-verified-inventory workspace")
db=Store()
tab1,tab2,tab3,tab4=st.tabs(["Scan & review","Expenses & budget","Inventory","Assistant"])
with tab1:
    file=st.file_uploader("Receipt image or PDF",type=["jpg","jpeg","png","webp","pdf"])
    method=st.selectbox("Preprocessing",["adaptive","original","straightened","gray","fixed"])
    language=st.selectbox("OCR languages",["deu+eng","eng","deu"])
    auto=st.checkbox("Detect and straighten receipt",True)
    rotate=st.selectbox("Rotate",[0,90,180,270])
    crop=st.checkbox("Manual crop")
    coords=None
    if crop:
        a,b=st.slider("Horizontal crop (%)",0,100,(0,100));c,d=st.slider("Vertical crop (%)",0,100,(0,100))
        coords=[a/100,c/100,b/100,d/100]
    text=st.text_area("Or paste OCR text")
    use_ai=st.checkbox("Use Gemini (optional)")
    consent=st.checkbox("I consent to sending redacted OCR text to Gemini")
    if st.button("Extract receipt"):
        try:
            if file:r,meta=scan(file.getvalue(),file.name,method,language,rotate,coords,auto);st.info(str(meta))
            elif text:r=parse(text,digest=hashlib.sha256(text.encode()).hexdigest())
            else:raise ValueError("Choose a receipt or paste text")
            if use_ai:
                if not consent:raise ValueError("Consent required")
                state=process(r.raw_text,True,True)
                a=Receipt.model_validate(state["result"]);a.digest=r.digest;r=a
                if state["warning"]:st.warning(state["warning"])
            st.session_state["draft"]=db.create_draft(r);st.session_state["receipt"]=r;st.session_state["version"]=st.session_state.get("version",0)+1
        except Exception as e:st.error(str(e))
    pending=db.pending_drafts()
    if pending:
        selected=st.selectbox("Resume stored review",pending,format_func=lambda x:x["store"]+" · "+x["created"][:10])
        if st.button("Resume review"):
            data=db.get_draft(selected["id"]);st.session_state["draft"]=data["id"];st.session_state["receipt"]=Receipt.model_validate(data["receipt"]);st.session_state["version"]=st.session_state.get("version",0)+1
    if "receipt" in st.session_state:
        r=st.session_state["receipt"];v=st.session_state["version"]
        st.text_area("Original OCR evidence",r.raw_text,disabled=True,key=f"raw{v}")
        merchant=st.text_input("Merchant",r.store,key=f"merchant{v}")
        day=st.text_input("Purchase date (YYYY-MM-DD)",str(r.date or ""),key=f"day{v}")
        total=st.text_input("Printed total (EUR)",str(r.total if r.total is not None else ""),key=f"total{v}")
        cols=list(Item.model_fields)
        entries=[i.model_dump(mode="json") for i in r.items]
        rows=st.data_editor(pd.DataFrame(entries,columns=cols),num_rows="dynamic",disabled=["original_name","match_score"],key=f"rows{v}")
        approved=st.checkbox("I reviewed all entries",key=f"approved{v}")
        try:
            items=[]
            for row in rows.to_dict("records"):
                clean={k:(None if pd.isna(val) else val) for k,val in row.items()}
                for k in ("original_name","english","brand","pack_size"):clean[k]=clean[k] or ""
                clean["category"]=clean["category"] or "Unclassified";clean["unit"]=clean["unit"] or "pack"
                clean["stock"]=bool(clean["stock"]);clean["match_score"]=clean["match_score"] or 0
                items.append(Item.model_validate(clean))
            corrected=r.model_copy(update={"store":merchant,"date":date.fromisoformat(day),"total":Decimal(total.replace(",",".")),"items":items})
            corrected=Receipt.model_validate(corrected.model_dump())
            subtotal,issues=validate(corrected);st.metric("Calculated subtotal",f"€{subtotal:.2f}")
            for issue in issues:st.warning(issue)
            if st.button("Save verified receipt",disabled=bool(issues) or not approved):
                db.save(corrected,approved,st.session_state["draft"]);del st.session_state["receipt"];st.success("Saved")
        except Exception as e:st.warning(f"Review incomplete: {e}")
with tab2:
    month=st.text_input("Month YYYY-MM",date.today().strftime("%Y-%m"))
    s=db.summary(month);budget=st.number_input("Budget €",min_value=0.,value=s["budget"]/100)
    if st.button("Update budget"):
        db.set_setting("budget:"+month,round(budget*100));st.rerun()
    col1,col2=st.columns(2);col1.metric("Spent",f"€{s['spent']/100:.2f}");col2.metric("Remaining",f"€{s['remaining']/100:.2f}")
    df=pd.DataFrame(db.receipts(month));st.dataframe(df)
    if not df.empty:st.download_button("Export expenses CSV",df.to_csv(index=False),"expenses.csv")
with tab3:
    i=db.inventory();st.dataframe(pd.DataFrame(i))
    if i:
        b=st.selectbox("Stock batch",i,format_func=lambda x:f"{x['name']} · {x['balance']/1000:g} {x['unit']} · {x['day']}")
        amount=st.number_input("Quantity",min_value=.001,step=.001,value=1.)
        reason=st.selectbox("Movement",["consumed","wasted","adjust_in","adjust_out"])
        if st.button("Record movement"):
            try:db.move(b["batch_id"],str(amount),reason);st.rerun()
            except ValueError as e:st.error(str(e))
    st.dataframe(pd.DataFrame(db.movements()))
with tab4:
    question=st.text_input("Ask about spending, stock, price history or receipt processing")
    if st.button("Ask") and question:
        result=answer(db,question);st.write(result["answer"]);st.json(result.get("data",result.get("sources",[])))
