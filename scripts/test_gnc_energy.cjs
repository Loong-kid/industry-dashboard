const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
  const src=fs.readFileSync(path.join(__dirname,'../assets/gnc-energy.js'),'utf8');
  const {filingRows,contractRows}=await import('data:text/javascript;base64,'+Buffer.from(src).toString('base64'));
  const doc=JSON.parse(fs.readFileSync(path.join(__dirname,'../data/datacenter/gnc_disclosures.json'),'utf8'));
  assert.equal(filingRows(doc.filings,{category:'전체'}).length,doc.filings.length);
  assert(filingRows(doc.filings).every(r=>!['지분·임원','기타'].includes(r.category)));
  const contracts=filingRows(doc.filings,{category:'공급계약'});
  assert.equal(contracts.length,doc.filings.filter(r=>r.category==='공급계약').length);
  assert(contracts.length>doc.contracts.length,'amended filings remain individually available');
  assert(filingRows(doc.filings,{year:'2026',corrections:true}).every(r=>r.filed.startsWith('2026')&&r.is_correction));
  assert.equal(filingRows(doc.filings,{query:'20261127900213'}).length,1);
  assert.equal(filingRows(doc.filings,{query:'no-such-filing'}).length,0);
  assert.equal(contractRows(doc.contracts,{query:'안산 AIDC'}).length,1);
  assert.equal(contractRows(doc.contracts,{query:'20260730900138'}).length,1);
  assert(contractRows(doc.contracts,{year:'2026'}).every(c=>c.latest.filed.startsWith('2026')));
  assert.equal(contractRows(doc.contracts,{query:'no-such-contract'}).length,0);
  console.log('PASS GNC disclosure categories, combined filters, unique filing IDs and contract history searches');
})().catch(error=>{console.error(error);process.exit(1)});
