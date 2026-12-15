# Workbook implementation map and learning path

| Workbook milestone | Implemented files / experience | Verification status |
|---|---|---|
| Input, image preprocessing, cropping, perspective and OCR | src/vision.py, Scan receipt; PNG/JPG/PDF, manual crop/rotation, OpenCV automatic contour and warp; Pillow fallback; four threshold variants; native Tesseract deu+eng | Native OCR, PDF decoding and fallback tested. OpenCV and German pack need runtime verification. |
| Receipt extraction, schema, reconciliation | src/receipt.py Pydantic/Decimal; printed total, date, tax suffix, discounts, preserved raw text, explicit review | Unit and API tests pass on labelled sample data. Real-world layouts need testing. |
| Dictionary and product normalization | src/products.py; German-English aliases; fuzzy matching, user correction, brand/pack/unit product keys | Core tests pass; RapidFuzz optional branch and pgvector matching pending integration tests. |
| Persistent purchase and inventory | src/storage.py SQLite or PostgreSQL; unique receipt digest, atomic transaction, movements, balance, expiry | SQLite tested including rollback and duplicate prevention. PostgreSQL integration not run here. |
| UI / validation gate | frontend and app.py; editable extraction, evidence, approval, blocked inconsistent receipts | API tests and JavaScript syntax checked. Full browser E2E and alternate Streamlit execution not available in build environment. |
| Dashboard and extensions | Summary, expense list, price history, budget, stock, waste, restock, manual shopping and expiry | Core API and storage tests. Expiry is manually entered; not inferred food safety advice. |
| LLM structured extraction + fallback | src/ai.py and src/workflow.py; consent, redaction, schema validation with conservative evidence checks | Deterministic path tested; Gemini live call needs API credentials. |
| Agent workflow | src/workflow.py; optional LangGraph extract→validate→review; approved save is a separate transaction | Deterministic implementation tested; LangGraph library not installed here. |
| Assistant / read-only SQL / RAG | src/assistant.py and src/vector.py; bounded known query tools, docs lexical retrieval, optional vector index | Local answers and documentation retrieval tested; pgvector and Gemini need setup. |
| n8n rules | automation/n8n-budget-alert.json, read-only alert API and adjustable rule settings | Export included; external n8n runtime and notification provider are not connected. |
| Reproducible benchmark, deployment, tests | fixtures/, benchmarks/, benchmark-results.json, GitHub workflow, Dockerfile, render.yaml, frontend/vercel.json | Local tests pass; hosted deployment and CI run in user's own account. |

## Learn in this order
1. **OCR:** Read vision.py. Run the benchmark and inspect the original vs thresholded output. Understand perspective transform and why the printed total is independent evidence.
2. **Extraction:** Follow parse() from receipt.py. Add a German product alias and a regression fixture. Build your own ground truth for a receipt.
3. **Validation:** Trace validate(), Decimal money, and cents. Deliberately edit one item incorrectly and verify that approval cannot bypass reconciliation.
4. **Database:** Follow Store.save() and Store.move(). Inspect receipts, items, movements and drafts tables using a local SQLite browser. Learn why a single transaction matters.
5. **API:** Learn request validation, auth and the scan/parse → drafts → save flow in api.py. Test missing consent and duplicate inputs.
6. **Frontend:** Learn the fetch wrapper and render functions in frontend/assets/app.js. Add a filter or expense chart after understanding the data contracts.
7. **LLM/agents:** Review ai.py and workflow.py. Compare regex output and optional LLM output against labels, not superficial visual accuracy. Connect the optional graph and inspect state.
8. **RAG:** Study assistant.py and vector.py. Compare lexical, vector and SQL lookup. Never give the model arbitrary write access.
9. **Operations:** Run tests, push your own repo, check CI, deploy, monitor API logs, and test using a dedicated database.

## Boundaries
This is a functional single-owner development project, not a production multi-tenant SaaS. It uses a static web frontend and Python API in addition to the workbook-native Streamlit alternative. It does not claim OCR accuracy on actual receipts, universal parsing of store formats, commercial product catalogue coverage, automatic expiry predictions, or completed hosted infrastructure. There is no model training on user receipts. Product alias corrections and persisted history are stored; embeddings are optional retrieval, not learning by weight updates. Do not use personal receipts as public test fixtures. Use manual review for OCR uncertainties, including weighted or split receipt lines and products with ambiguous pack sizes. Exact duplicates are detected by input SHA-256, not near-duplicate photographs. Prices compare identified product keys, not all store prices on the internet. Secrets, persistent data and external accounts are not bundled.
