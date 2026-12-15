"""Structured data, deterministic parser, and exact monetary reconciliation."""
from decimal import Decimal, InvalidOperation
from datetime import date as Date
import re
from typing import Optional
from pydantic import BaseModel, Field, field_validator, ConfigDict
from .products import suggest

CENT=Decimal("0.01")
def money(value):
    if value is None or value=="": return None
    s=str(value).strip().replace("€","").replace("EUR","").strip()
    if "," in s and "." in s: s=s.replace(".","").replace(",",".") if s.rfind(",")>s.rfind(".") else s.replace(",","")
    else: s=s.replace(",",".")
    if s.endswith("-"): s="-"+s[:-1]
    try: d=Decimal(s)
    except InvalidOperation as e: raise ValueError("Invalid money") from e
    if not d.is_finite() or abs(d)>Decimal("1000000") or d!=d.quantize(CENT): raise ValueError("Invalid money")
    return d.quantize(CENT)
def cents(d): return int(money(d)*100)
class Item(BaseModel):
    model_config=ConfigDict(extra="forbid")
    original_name: str=Field(default="",max_length=300)
    name: str=Field(min_length=1,max_length=300)
    english: str=Field(default="",max_length=300)
    category: str=Field(default="Unclassified",max_length=100)
    price: Optional[Decimal]=None
    quantity: Decimal=Field(default=Decimal(1),gt=0,le=100000)
    unit: str=Field(default="pack",min_length=1,max_length=40)
    brand: str=Field(default="",max_length=100)
    pack_size: str=Field(default="",max_length=100)
    stock: bool=False
    expiry: Optional[Date]=None
    match_score: int=Field(default=0,ge=0,le=100)
    @field_validator("price",mode="before")
    @classmethod
    def validate_money(cls,v): return money(v)
    @field_validator("quantity",mode="before")
    @classmethod
    def validate_qty(cls,v):
        try: d=Decimal(str(v).replace(",","."))
        except InvalidOperation as e: raise ValueError("Invalid quantity") from e
        if not d.is_finite() or d!=d.quantize(Decimal(".001")): raise ValueError("Quantity supports at most three decimals")
        return d
    @field_validator("name","unit")
    @classmethod
    def clean_required(cls,v):
        if not v.strip(): raise ValueError("Required")
        return v.strip()
class Receipt(BaseModel):
    model_config=ConfigDict(extra="forbid")
    store: str=Field(default="Unknown",max_length=200)
    date: Optional[Date]=None
    total: Optional[Decimal]=None
    items: list[Item]=Field(default_factory=list,max_length=500)
    raw_text: str=Field(default="",max_length=100000)
    unparsed_lines: list[str]=Field(default_factory=list,max_length=1000)
    source: str=Field(default="manual",max_length=100)
    digest: str=Field(default="",max_length=64)
    @field_validator("total",mode="before")
    @classmethod
    def validate_total(cls,v): return money(v)
PRICE=r"(?:-?\d{1,6}(?:[.,]\d{3})*[.,]\d{2}-?)"
LINE=re.compile(r"^(.+?)\s+("+PRICE+r")\s*(?:[ABCD*])?\s*(?:EUR|€)?$",re.I)
TOTAL=re.compile(r"^(?:\*+\s*)?(?:summe|gesamtsumme|gesamt(?:betrag)?|endbetrag|zu zahlen|zahlbetrag|total|amount due)\s*[:= ]*\s*(?:EUR|€)?\s*("+PRICE+r")\s*(?:EUR|€)?\s*$",re.I)
SKIP=re.compile(r"^(?:mwst|ust|vat|tax|bar(?:zahlung)?\b|karte(?:nzahlung)?\b|gegeben|r.ckgeld|wechselgeld|zahlung|ec.cash|visa|mastercard|datum|beleg|terminal|bonsumme|zwischensumme|subtotal|cash|change|payment|savings|ersparnis)\b",re.I)
STORES=["ALDI","Kaufland","Lidl","REWE","EDEKA","Netto","Penny","Globus"]
QTY=re.compile(r"^(\d+(?:[.,]\d+)?)\s*(kg|g|l|ml|stk|st|x|×)\b",re.I)
def parse(text,source="manual",digest=""):
    r=Receipt(raw_text=text[:100000],source=source,digest=digest)
    lines=[x.strip() for x in text.splitlines() if x.strip()][:1000]
    for store in STORES:
        if re.search(r"\b"+store+r"\b",text,re.I): r.store=store;break
    else:
        r.store=next((x for x in lines[:6] if re.search("[A-Za-zÄÖÜ]",x) and not re.search("receipt|kassenbon|beleg",x,re.I) and not LINE.match(x)), "Unknown")
    iso=re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b",text)
    de=re.search(r"\b(\d{1,2})[./](\d{1,2})[./](\d{2}|\d{4})\b",text)
    try:
        if iso: r.date=Date.fromisoformat(iso.group(0))
        elif de:
            d,m,y=de.groups();r.date=Date(int(y)+(2000 if len(y)==2 else 0),int(m),int(d))
    except ValueError: pass
    pending=None
    for line in lines:
        if t:=TOTAL.match(line):
            try: r.total=money(t[1])
            except (ValueError,InvalidOperation): pass
            break
        if SKIP.match(line): continue
        if m:=LINE.match(line):
            name=m[1].strip(" :")
            if not re.search(r"[A-Za-zÄÖÜäöüß]",name): r.unparsed_lines.append(line);continue
            if re.search(r"\b(?:preis|eur/kg)\b",name,re.I) and not pending: r.unparsed_lines.append(line);continue
            qty,unit=Decimal(1),"pack"
            if q:=QTY.match(name):
                qty=Decimal(q[1].replace(",","."));unit=q[2].lower();unit="pack" if unit in ("x","×","stk","st") else unit
                rest=name[q.end():].strip(" x×");name=rest or pending or name
            try:
                price=money(m[2]); suggested=suggest(name)
                nonstock=price<0 or bool(re.search(r"rabatt|pfand|coupon|discount|deposit|gutschein",name,re.I))
                r.items.append(Item(original_name=m[1],name=name,price=price,quantity=qty,unit=unit,english=suggested["english"],category="Adjustment" if nonstock else suggested["category"],match_score=suggested["score"],stock=False))
            except (InvalidOperation,ValueError): r.unparsed_lines.append(line)
            pending=None
        else:
            r.unparsed_lines.append(line)
            pending=line if re.search("[A-Za-zÄÖÜ]",line) else None
    return r
def validate(receipt):
    issues=[]
    if not receipt.store.strip() or receipt.store=="Unknown": issues.append("Confirm merchant")
    if receipt.date is None: issues.append("Confirm purchase date")
    if not receipt.items: issues.append("No items")
    if receipt.total is None: issues.append("Missing printed total")
    if any(i.price is None for i in receipt.items): issues.append("Missing line price")
    subtotal=sum((i.price for i in receipt.items if i.price is not None),Decimal(0))
    if receipt.total is not None and abs(subtotal-receipt.total)>CENT: issues.append("Total mismatch — correct items, adjustments or printed total")
    if receipt.total is not None and receipt.total<0: issues.append("Negative overall total is not supported")
    if any(i.stock and (i.price is None or i.price<0 or i.category=="Adjustment") for i in receipt.items): issues.append("Discounts and adjustments cannot enter inventory")
    return subtotal,issues
