/* Lightweight deterministic parser. OCR model is Tesseract LSTM, not an LLM. */
(function(root){
const categories=['Groceries','Dining','Transport','Education','Housing','Health','Shopping','Other'];
const moneyPattern=/(?:€\s*)?(-?\d{1,6}[.,]\d{2})(?:\s*€)?(?:\s+[A-Z*])?\s*$/;
function amount(s){return Math.round(Number(String(s).replace(',','.'))*100)/100}
function categoryFor(merchant){const m=merchant.toLowerCase();if(/aldi|lidl|rewe|edeka|penny|netto|kaufland|grocery|market|supermarket|walmart|tesco/.test(m))return 'Groceries';if(/restaurant|cafe|coffee|pizza|mcdonald|burger/.test(m))return 'Dining';if(/bahn|uber|ticket|train|bus/.test(m))return 'Transport';if(/apotheke|pharmacy|doctor/.test(m))return 'Health';return 'Other'}
function parseReceipt(text){
 const lines=text.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 const result={merchant:'',date:'',category:'Other',total:null,items:[]};
 result.merchant=lines.find(x=>/[A-Za-z]{2}/.test(x)&&!/receipt|kassenbon|invoice|welcome|beleg|^\d|^[-=]/i.test(x)&&!moneyPattern.test(x))||'';
 const d=text.match(/\b(\d{1,2})[./-](\d{1,2})[./-](\d{4}|\d{2})\b/);const iso=text.match(/\b(20\d{2})-(\d{2})-(\d{2})\b/);
 if(iso)result.date=iso[0];else if(d){const y=d[3].length===2?'20'+d[3]:d[3];result.date=y+'-'+d[2].padStart(2,'0')+'-'+d[1].padStart(2,'0');}
 let priority=-1;
 for(const line of lines){const match=line.match(moneyPattern);if(!match)continue;
 const value=amount(match[1]);const name=line.slice(0,match.index).trim().replace(/[:.]+$/,'').trim();if(!name||!Number.isFinite(value))continue;
 const label=name.toLowerCase();
 if(/grand total|gesamtbetrag|endbetrag|zu zahlen|amount due|zahlbetrag/.test(label)){if(priority<=3){result.total=value;priority=3}continue}
 if(/subtotal|zwischensumme|change|rückgeld|ruckgeld|wechselgeld|cash|barzahlung|kartenzahlung|mwst|ust|vat|tax|tender|gegeben|bezahlt|payment|visa|mastercard|savings|ersparnis|rabatt/.test(label))continue;
 if(/\b(total|summe|gesamt|betrag)\b/.test(label)){if(priority<=2){result.total=value;priority=2}continue}
 if(/[A-Za-zÄÖÜäöüß]/.test(name))result.items.push({name,amount:value});
 }
 if(result.total===null&&result.items.length)result.total=Math.round(result.items.reduce((s,i)=>s+i.amount,0)*100)/100;
 result.category=categoryFor(result.merchant);return result;
}
const api={parseReceipt,categoryFor,categories};if(typeof module!=='undefined')module.exports=api;else root.StudBudParser=api;
})(typeof globalThis!=='undefined'?globalThis:this);
