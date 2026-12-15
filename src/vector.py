"""Optional pgvector semantic retrieval; run python -m src.vector to index docs."""
import os,json
from urllib.parse import quote
import httpx
from .assistant import chunks
def embed(text):
    model=os.environ["GEMINI_EMBEDDING_MODEL"].removeprefix("models/")
    r=httpx.post("https://generativelanguage.googleapis.com/v1beta/models/"+quote(model,safe="")+":embedContent",headers={"x-goog-api-key":os.environ["GEMINI_API_KEY"]},json={"content":{"parts":[{"text":text}]}},timeout=30)
    r.raise_for_status();return r.json()["embedding"]["values"]
def connect():
    import psycopg
    return psycopg.connect(os.environ["DATABASE_URL"])
def index():
    model=os.environ["GEMINI_EMBEDDING_MODEL"]
    docs=chunks()
    vectors=[(d,embed(d["text"])) for d in docs]
    with connect() as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        c.execute("CREATE TABLE IF NOT EXISTS studbud_docs(source TEXT PRIMARY KEY,content TEXT NOT NULL,model TEXT NOT NULL,embedding vector NOT NULL)")
        c.execute("DELETE FROM studbud_docs")
        for d,v in vectors:c.execute("INSERT INTO studbud_docs VALUES(%s,%s,%s,%s::vector)",(d["source"],d["text"],model,json.dumps(v)))
    print("Indexed",len(docs),"documentation chunks")
def search(q,k=3):
    v=embed(q)
    with connect() as c:
        return [{"source":r[0],"text":r[1]} for r in c.execute("SELECT source,content FROM studbud_docs WHERE model=%s AND vector_dims(embedding)=%s ORDER BY embedding <=> %s::vector LIMIT %s",(os.environ["GEMINI_EMBEDDING_MODEL"],len(v),json.dumps(v),k))]

def index_products():
    """Index the editable bilingual master-data aliases (not personal receipts)."""
    from .products import ALIASES
    model=os.environ["GEMINI_EMBEDDING_MODEL"]
    entries=[(alias,en,cat,embed(f"{alias} | {en} | {cat}")) for alias,(en,cat) in ALIASES.items()]
    with connect() as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
        c.execute("CREATE TABLE IF NOT EXISTS studbud_product_aliases(alias TEXT PRIMARY KEY,english TEXT NOT NULL,category TEXT NOT NULL,model TEXT NOT NULL,embedding vector NOT NULL)")
        c.execute("DELETE FROM studbud_product_aliases")
        for a,en,cat,v in entries:c.execute("INSERT INTO studbud_product_aliases VALUES(%s,%s,%s,%s,%s::vector)",(a,en,cat,model,json.dumps(v)))
    print("Indexed",len(entries),"product aliases")
def product_candidates(name,k=3):
    """Family-level semantic suggestions only; brand/pack size remain distinct."""
    v=embed(name)
    with connect() as c:
        rows=c.execute("SELECT alias,english,category,1-(embedding <=> %s::vector) AS similarity FROM studbud_product_aliases WHERE model=%s AND vector_dims(embedding)=%s ORDER BY embedding <=> %s::vector LIMIT %s",(json.dumps(v),os.environ["GEMINI_EMBEDDING_MODEL"],len(v),json.dumps(v),k))
        return [{"alias":r[0],"english":r[1],"category":r[2],"similarity":round(float(r[3]),4)} for r in rows]

if __name__=="__main__":
    import argparse
    from dotenv import load_dotenv
    load_dotenv()
    p=argparse.ArgumentParser();p.add_argument("--products",action="store_true");a=p.parse_args()
    index_products() if a.products else index()
