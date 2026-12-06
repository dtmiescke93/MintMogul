/* Retail sourcing orchestration UI. All write actions remain paper/draft only. */
(function(){
"use strict";
const $=id=>document.getElementById(id);
const val=id=>$(id)?.value??"";
const num=id=>Math.max(0,Number(val(id))||0);
const pct=n=>(Number(n||0)*100).toFixed(1)+"%";
const escR=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let DATA={candidates:[],suppliers:[],handoffs:[],agents:[],runs:[]}, PROGRAMS=[];
const statusLabel=s=>String(s||"—").replace(/_/g," ");
async function retailLoad(){
  const d=await api("/api/retail"); DATA=d||DATA;
  try { const p=await api("/api/programs"); PROGRAMS=p?.programs||[]; } catch(e) { PROGRAMS=[]; }
  let LOOP={}; try { LOOP=await api("/api/commerce-loop")||{}; } catch(e) { LOOP={}; }
  const c=DATA.candidates||[],s=DATA.suppliers||[],h=DATA.handoffs||[];
  const counts=DATA.counts||{};
  const highTicket=c.filter(x=>String(x.category||"").startsWith("HIGH-TICKET | "));
  $("rt-kpis").innerHTML=[
    ["Candidates",c.length,"All marketplace candidates"],
    ["Needs evidence",counts.needs_evidence||0,"Not eligible for sourcing yet"],
    ["High-ticket leads",highTicket.length,"Premium product research queue"],
    ["Supplier offers",s.length,"Stock and identity need evidence"],
    ["Owner-review handoffs",h.filter(x=>["owner_review_required","approved_for_manual_review"].includes(x.status)).length,"No orders are placed"]
  ].map(x=>'<div class="card kpi"><div class="label">'+x[0]+'</div><div class="value">'+x[1]+'</div><div class="foot">'+x[2]+'</div></div>').join("");
  const groups=[...new Set((DATA.agents||[]).filter(x=>x.marketplace!=="all").map(x=>x.marketplace))];
  $("rt-agents").innerHTML=groups.map(m=>{
    const a=(DATA.agents||[]).filter(x=>x.marketplace===m);
    const standard=a.filter(x=>x.stage==="discovery"||x.stage==="sourcing");
    const premium=a.filter(x=>x.stage==="high_ticket_discovery"||x.stage==="high_ticket_sourcing");
    return '<div class="rt-agent-group"><b>'+m.replace(/_/g," ").toUpperCase()+' · STANDARD</b><div>'+standard.map(x=>'<span title="'+escR(x.job)+'">'+escR(x.name)+'</span>').join("")+'</div></div>'+
      '<div class="rt-agent-group premium-agent-group"><b>'+m.replace(/_/g," ").toUpperCase()+' · HIGH TICKET</b><div>'+premium.map(x=>'<span title="'+escR(x.job)+'">'+escR(x.name)+'</span>').join("")+'</div></div>';
  }).join("")+'<div class="rt-agent-group"><b>SHARED CONTROL</b><div>'+(DATA.agents||[]).filter(x=>x.marketplace==="all").map(x=>'<span title="'+escR(x.job)+'">'+escR(x.name)+'</span>').join("")+'</div></div>';
  const con=DATA.connections||{};
  const labels=[["Amazon catalog research API",con.amazon_product_research],["Walmart Assortment Growth API",con.walmart_assortment_growth],["eBay completed-sale research API",con.ebay_completed_sales_research],["eBay seller listing API",con.ebay_seller_api],["CJ Dropshipping supplier API",con.cj_supplier_api]];
  $("rt-connectors").innerHTML='<div class="table-wrap"><table class="tbl"><tr><th>Connection</th><th>Status</th><th>What it enables</th></tr>'+labels.map((x,i)=>'<tr><td class="name">'+x[0]+'</td><td>'+(x[1]?'<span class="pill good">Credentials found</span>':'<span class="pill warn">Not configured</span>')+'</td><td>'+(i===0?'Amazon product research feed':i===1?'Seller-account demand and assortment gaps':i===2?'Completed-sale research adapter not integrated':i===3?'eBay seller listing / order operations':'CJ catalog is used by the Walmart gap scanner')+'</td></tr>').join("")+'</table></div><div class="sub">Important: Amazon product-catalog research and eBay completed-sale research adapters are not integrated yet. eBay seller credentials are not sold-comps data. No API secrets are displayed here.</div>';
  const st=LOOP.stages||{}, lp=LOOP.programs||{}, pol=LOOP.policy||{};
  const stages=[["Discovered",st.discovered||0],["Needs evidence",st.evidence_pending||0],["Sourcing",st.sourcing||0],["Owner review",st.owner_review||0],["Pending handoffs",st.handoffs_pending||0],["Actual outcomes",st.outcomes_recorded||0],["Rejected",st.rejected||0]];
  $("rt-commerce-loop").innerHTML='<div class="grid g-4">'+stages.map(x=>'<div class="card kpi"><div class="label">'+x[0]+'</div><div class="value">'+fmtN(x[1])+'</div><div class="foot">Current pipeline</div></div>').join("")+'</div>'+
    '<div class="grid g-2 mt"><div class="card"><b>Program engine</b><div class="sub">'+fmtN(lp.tracked||0)+' tracked · '+fmtN(lp.locally_qualified||0)+' local eligibility matches · '+fmtN(lp.owner_tasks_queued||0)+' owner tasks queued</div></div>'+
    '<div class="card"><b>Actual sales ledger</b><div class="sub">Real revenue '+fmt$(LOOP.actual_sales_ledger?.real_revenue||0,2)+' · recorded costs '+fmt$(LOOP.actual_sales_ledger?.real_costs||0,2)+'</div></div></div>'+
    '<div class="sub mt">Latest run '+(LOOP.last_run?.id?'#'+LOOP.last_run.id:'not yet run')+' · '+fmtN(LOOP.learning_categories||0)+' learned marketplace/category segments. '+(pol.auction_sources===false?'Auction sources excluded. ':'')+(pol.zero_spend_research?'Zero-spend research. ':'')+'Purchasing, supplier contact and listing publication remain disabled.</div>';
  const pg=PROGRAMS;
  const howLabel={setup:"Owner enrollment",api:"API / credentials",auto:"Platform-metric tracked",wallet:"Paid / owner approval"};
  $("rt-programs").innerHTML='<div class="sub">Existing MIDAS program tracker. “Eligible” means only that its local rule passes; it does not mean the retailer approved the application or the API is connected.</div>'+
    '<div class="table-wrap"><table class="tbl"><tr><th>Retailer</th><th>Program</th><th>Purpose</th><th>Activation path</th><th>Status</th></tr>'+
    pg.map(p=>'<tr><td>'+escR(p.site)+'</td><td class="name">'+escR(p.program)+'</td><td>'+escR(p.what)+'</td><td>'+escR(howLabel[p.how]||p.how)+'</td><td>'+(p.asked?'<span class="pill good">Owner task queued</span>':p.qualifies?'<span class="pill info">Local rule qualifies</span>':'<span class="pill warn">Not yet eligible</span>')+'</td></tr>').join("")+
    '</table></div><div class="sub mt">'+pg.length+' tracked program records. See COMMERCE_PROGRAM_ECOSYSTEM.md for additional programs and integrations not yet in this tracker. No enrollment or paid action is submitted automatically.</div>';
  const wg=DATA.walmart_gaps||[];
  $("rt-external-walmart").innerHTML=wg.length?'<div class="table-wrap"><table class="tbl"><tr><th>Walmart recommendation</th><th>Supplier lead</th><th class="num">Price</th><th class="num">Supplier margin</th><th>Status</th></tr>'+wg.slice(-30).reverse().map(x=>'<tr><td class="name">'+escR(x.title)+'<div class="sub">'+escR(x.gap||"Assortment gap")+' · GTIN '+escR(x.gtin||"—")+'</div></td><td>'+escR(x.best_source?.source||"—")+'</td><td class="num">'+fmt$(x.price,2)+'</td><td class="num">'+pct(x.best_source?.margin)+'</td><td>'+escR(statusLabel(x.status))+'</td></tr>').join("")+'</table></div>':'<div class="empty">No Walmart gap recommendations saved. Run the loop; the Seller Center scanner will run only if its API credentials are configured.</div>';
  $("rt-high-ticket-candidates").innerHTML='<tr><th>Marketplace / premium product</th><th class="num">Price</th><th class="num">Sold 30d</th><th class="num">Scarcity days</th><th>Status</th></tr>'+
    (highTicket.map(x=>'<tr><td class="name">'+escR(x.marketplace.toUpperCase())+' · '+escR(x.title)+(x.product_url?' <a target="_blank" rel="noopener" href="'+escR(x.product_url)+'">↗</a>':'')+'</td><td class="num">'+fmt$(x.sale_price,2)+'</td><td class="num">'+fmtN(x.sold_30d)+'</td><td class="num">'+fmtN(x.stockout_days)+'</td><td>'+escR(statusLabel(x.status))+'</td></tr>').join("")||'<tr><td colspan="5" class="empty">No high-ticket leads yet. Use the high-ticket intake toggle or run external discovery.</td></tr>');
  const old=val("rt-candidate-select");
  $("rt-candidate-select").innerHTML='<option value="">Select a product candidate</option>'+c.map(x=>'<option value="'+x.id+'">#'+x.id+' · '+(String(x.category||"").startsWith("HIGH-TICKET | ")?"HIGH TICKET · ":"")+escR(x.marketplace.toUpperCase())+' · '+escR(x.title)+'</option>').join("");
  if(c.some(x=>String(x.id)===old))$("rt-candidate-select").value=old;
  $("rt-candidates").innerHTML='<tr><th>Marketplace / product</th><th class="num">Demand</th><th class="num">Sold 30d</th><th class="num">OOS days</th><th>Status</th></tr>'+
    (c.map(x=>'<tr><td class="name">'+escR(x.marketplace.toUpperCase())+' · '+escR(x.title)+(x.product_url?' <a target="_blank" rel="noopener" href="'+escR(x.product_url)+'">↗</a>':'')+'</td><td class="num">'+pct(x.demand_score)+'</td><td class="num">'+fmtN(x.sold_30d)+'</td><td class="num">'+fmtN(x.stockout_days)+'</td><td>'+escR(statusLabel(x.status))+(x.rejection_reason?' · '+escR(x.rejection_reason):'')+'</td></tr>').join("")||'<tr><td colspan="5" class="empty">No product candidates yet. Add one with evidence above.</td></tr>');
  $("rt-suppliers").innerHTML='<tr><th>Supplier</th><th>Product</th><th class="num">Stock</th><th class="num">Landed / unit</th><th class="num">Net / unit</th><th class="num">Margin</th><th class="num">Downside / unit</th><th>Owner verification</th><th>Status</th></tr>'+
    (s.map(x=>{const c0=c.find(y=>y.id===x.candidate_id);const fresh=!!x.verified&&!!x.verified_at&&(Date.now()/1000-Number(x.verified_at)<=72*3600);return '<tr><td class="name">'+escR(x.supplier_name)+(x.supplier_url?' <a target="_blank" rel="noopener" href="'+escR(x.supplier_url)+'">↗</a>':'')+'</td><td>'+escR(c0?c0.title:"#"+x.candidate_id)+'</td><td class="num">'+fmtN(x.stock_qty)+'</td><td class="num">'+fmt$(x.unit_cost+(x.stock_qty?x.shipping_total/Math.min(x.stock_qty,Math.max(x.moq,Math.ceil((c0?.sold_30d||0)*.2))):0),2)+'</td><td class="num">'+fmt$(x.profit_unit,2)+'</td><td class="num">'+pct(x.margin)+'</td><td class="num">'+(x.downside_profit_unit==null?'Run analysis':fmt$(x.downside_profit_unit,2))+'</td><td>'+ (fresh?'Checked within 72h':'Recheck required')+'</td><td>'+escR(statusLabel(x.status))+'</td></tr>';}).join("")||'<tr><td colspan="9" class="empty">No supplier offers yet.</td></tr>');
  $("rt-handoffs").innerHTML=h.length?h.map(x=>{
    const c0=c.find(y=>y.id===x.candidate_id), s0=s.find(y=>y.id===x.supplier_id);
    let draft=x.listing_draft||{};if(typeof draft==="string"){try{draft=JSON.parse(draft)}catch(e){draft={}}}
    const premium=String(c0?.category||"").startsWith("HIGH-TICKET | ");
    return '<article class="rt-handoff"><div class="rt-handoff-head"><div><b>'+escR(c0?.title||"Candidate #"+x.candidate_id)+'</b><div class="sub">'+(premium?'<span class="pill info">HIGH TICKET</span> ':'')+escR(x.marketplace.toUpperCase())+' · '+escR(s0?.supplier_name||"Supplier #"+x.supplier_id)+'</div></div><span class="pill '+(x.status==="rejected"?"bad":x.status==="outcome_recorded"?"good":"warn")+'">'+escR(statusLabel(x.status))+'</span></div>'+
      '<div class="rt-econ"><span>Plan quantity <b>'+fmtN(x.quantity)+'</b></span><span>Expected revenue <b>'+fmt$(x.expected_revenue,2)+'</b></span><span>Expected profit <b>'+fmt$(x.expected_profit,2)+'</b></span></div>'+
      '<details><summary>View listing draft & fulfillment checklist</summary><pre>'+escR(JSON.stringify(draft,null,2))+'</pre></details>'+
      (x.status==="owner_review_required"?'<button class="btn sm" onclick="retailDecide('+x.id+',\'approve_for_manual_review\')">Approve manual review</button> <button class="btn sm danger" onclick="retailDecide('+x.id+',\'reject\')">Reject</button>':'')+
      (x.status!=="outcome_recorded"&&x.status!=="rejected"?'<button class="btn sm ghost" onclick="retailOutcome('+x.id+')">Record actual results</button>':'')+
      (x.outcome?'<div class="sub">Actual: '+fmtN(x.outcome.units_sold)+' sold · '+fmt$(x.outcome.actual_revenue,2)+' revenue · '+fmt$(x.outcome.actual_profit,2)+' profit</div>':'')+
      '</article>';
  }).join(""):'<div class="empty">No qualified supplier matches yet. A candidate must have demand evidence and a supplier offer that passes verification and margin checks.</div>';
  $("rt-learning").innerHTML=(DATA.runs||[]).length?'<div class="table-wrap"><table class="tbl"><tr><th>Run</th><th>Products</th><th>Supplier checks</th><th>Qualified</th><th>Handoffs</th></tr>'+
    DATA.runs.map(r=>'<tr><td>#'+r.id+'</td><td>'+r.candidates_seen+'</td><td>'+r.suppliers_checked+'</td><td>'+r.candidates_qualified+'</td><td>'+r.handoffs_created+'</td></tr>').join("")+'</table></div>'+
    '<div class="sub mt">Actual sales and costs are recorded separately from estimates. '+(DATA.policy?.marketplace_api_connections||0)+' live marketplace API connections currently configured.</div>':
    '<div class="empty">No sourcing runs yet. Run the loop after adding candidates and supplier offers.</div>';
    $("rt-learning").innerHTML += '<h4 class="mt">Actual results by marketplace and category</h4>'+
      ((DATA.learning||[]).map(x=>'<div class="rt-learning-row"><b>'+escR(x.marketplace.toUpperCase())+' · '+escR(x.category||'uncategorized')+'</b><span>'+fmtN(x.samples)+' samples · '+fmtN(x.units_sold)+' / '+fmtN(x.planned_units)+' units sold ('+pct(x.sell_through)+')</span><strong>'+fmt$(x.profit,2)+' actual profit</strong></div>').join("")||'<div class="sub">No actual sales recorded yet. Estimates do not train the model; only owner-entered actual outcomes do.</div>');
  $("rt-run-status").textContent=(DATA.policy?.zero_spend?"Zero-spend protection active. ":"")+
    "Live marketplace API connections: "+(DATA.policy?.marketplace_api_connections||0)+". No autonomous purchasing or listing publication.";
}
async function retailAddCandidate(){
 try{
  const evidence=val("rt-evidence").split(/\n+/).map(x=>x.trim()).filter(Boolean);
  const b={action:"add_candidate",marketplace:val("rt-market"),title:val("rt-title"),category:val("rt-category"),segment:$("rt-high-ticket").checked?"high_ticket":"standard",product_url:val("rt-product-url"),image_url:val("rt-image-url"),sale_price:num("rt-sale-price"),sold_30d:num("rt-sold"),stockout_days:num("rt-oos"),seller_count:num("rt-sellers"),price_trend_pct:Number(val("rt-trend"))||0,evidence_urls:evidence,notes:val("rt-notes")};
  const r=await api("/api/retail",b);if(!r.ok)throw new Error(r.error||"Could not add candidate");
  $("rt-candidate-note").textContent="Candidate #"+r.candidate.id+" added to the "+(b.segment==="high_ticket"?"HIGH-TICKET":"standard")+" lane. It must pass all evidence and risk gates before handoff.";
  ["rt-title","rt-category","rt-product-url","rt-image-url","rt-evidence","rt-notes"].forEach(id=>$(id).value=""); $("rt-high-ticket").checked=false;
  await retailLoad();
 }catch(e){toast("Candidate: "+e.message);}
}
async function retailAddSupplier(){
 try{
  const b={action:"add_supplier",candidate_id:Number(val("rt-candidate-select")),supplier_name:val("rt-supplier-name"),supplier_url:val("rt-supplier-url"),unit_cost:num("rt-unit-cost"),shipping_total:num("rt-shipping"),stock_qty:num("rt-stock"),moq:Math.max(1,num("rt-moq")),lead_days:num("rt-lead"),evidence_url:val("rt-supplier-evidence"),verified:$("rt-verified").checked,exact_match:$("rt-exact-match").checked,notes:val("rt-supplier-notes")};
  const r=await api("/api/retail",b);if(!r.ok)throw new Error(r.error||"Could not add supplier");
  toast("Supplier offer added; run the loop to analyse it.");
  await retailLoad();
 }catch(e){toast("Supplier: "+e.message);}
}
async function retailRun(){
 const b=$("rt-run-status");b.textContent="Running all research, sourcing, audit and handoff teams…";
 try{const r=await api("/api/retail",{action:"run"});b.textContent="Run #"+r.run_id+" complete · "+r.candidates_seen+" candidates · "+r.suppliers_checked+" supplier offers checked · "+r.qualified_supplier_matches+" qualified matches · "+r.handoffs_created+" handoffs. External scans: "+JSON.stringify(r.summary?.external_scans||{})+". No orders or listings were submitted.";await retailLoad();}
 catch(e){b.textContent="Run failed: "+e.message;}
}
async function retailDecide(id,action){
 try{const r=await api("/api/retail",{action:"decide",handoff_id:id,decision:action});toast(r.message||r.status);await retailLoad();}
 catch(e){toast(e.message);}
}
async function retailOutcome(id){
 const units=Number(prompt("Actual units sold?","0"));if(!Number.isFinite(units)||units<0)return;
 const revenue=Number(prompt("Actual revenue in USD?","0"));if(!Number.isFinite(revenue)||revenue<0)return;
 const cost=Number(prompt("Actual total cost in USD?","0"));if(!Number.isFinite(cost)||cost<0)return;
 const returns=Number(prompt("Number of returns?","0"));if(!Number.isFinite(returns)||returns<0)return;
 try{await api("/api/retail",{action:"outcome",handoff_id:id,units_sold:units,actual_revenue:revenue,actual_cost:cost,returns});toast("Actual outcome saved separately from estimates.");await retailLoad();}
 catch(e){toast(e.message);}
}
async function retailSupplierLinks(){
 const id=Number(val("rt-candidate-select"));if(!id){$("rt-supplier-links").innerHTML="";return;}
 try{const r=await api("/api/retail",{action:"supplier_links",candidate_id:id});$("rt-supplier-links").innerHTML=Object.entries(r).map(([k,u])=>'<a target="_blank" rel="noopener" href="'+escR(u)+'">'+escR(k.replace(/_/g," "))+' ↗</a>').join("");}
 catch(e){$("rt-supplier-links").textContent=e.message;}
}
window.retailLoad=retailLoad;window.retailAddCandidate=retailAddCandidate;window.retailAddSupplier=retailAddSupplier;
window.retailRun=retailRun;window.retailDecide=retailDecide;window.retailOutcome=retailOutcome;
if(typeof TITLES!=="undefined")TITLES.retail="Retail Operations";
if(typeof LOADERS!=="undefined")LOADERS.retail=retailLoad;
document.addEventListener("change",e=>{if(e.target&&e.target.id==="rt-candidate-select")retailSupplierLinks();});
})();
