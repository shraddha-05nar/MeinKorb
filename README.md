# StudBud AI — runnable MVP
Student receipt-to-expense tracker. No account, external API key, npm install, or backend required. OCR is a bundled Tesseract.js 7 LSTM model running in a Web Worker; the English traineddata recognizes common Latin-character German receipts, but not a German-specific model.

## Run locally
From the extracted folder run `python3 -m http.server 8000`, then open http://localhost:8000. If cloning Site source, run `cd dist` first. Do not double-click index.html because OCR Workers need an HTTP origin.

## Deploy
Upload these static files to a new GitHub repository, then connect it to Vercel or Netlify as a static site, with no build/install command and root output directory (use dist if cloning the full Site source). Keep the ocr directory with WASM and traineddata. No secrets.

## Test
1. Open Scan receipt > Try sample receipt > Extract text. Sample is synthetic and totals €12.41 (five items).
2. Review merchant/date/total, adjust any OCR errors, then Save expense.
3. Check Overview and Budget insights; edit the expense and export CSV from Expenses.
4. Refresh: saved expenses persist in this browser.

## Architecture / what to learn
- index.html: UI, four views; style.css responsive visual layout.
- app.js: file image decode, rotation and downscale via Canvas, Tesseract worker recognition, editable fields, reconciliation, localStorage CRUD, CSV, monthly spending.
- parser.js: parse decimal commas/points, detect total and date, filter payment/tax lines, categorize known merchants.
- ocr/: locally hosted JS, WebAssembly, English traineddata model, licenses.
- sample-receipt.png: synthetic example, not real customer data.

Pipeline: photo -> resize/rotate -> OCR LSTM -> raw text -> rule-based structured JSON -> human review -> localStorage -> dashboard.
Limitations: English model, manual rotation rather than automatic deskew/corner detection; heuristic parsing is imperfect; date parser assumes day-month-year outside ISO; euro-only; no backend sync, sign-in or LLM; local browser data can be lost when storage is cleared. Images are not uploaded or persisted.
Next steps: add German model, image perspective correction, store-specific parsers and labeled receipt test set (measure item/total accuracy), then FastAPI/PostgreSQL backend and authentication if needed.
