function initSearch(){
  const q=document.getElementById("q"),body=document.getElementById("results"),empty=document.getElementById("empty");
  if(!q||!body)return;
  let t;
  async function run(){
    const url=new URL(q.dataset.url,location.origin);
    new URLSearchParams(location.search).forEach((value,key)=>{
      if(["school","department","level","school_class"].includes(key))url.searchParams.set(key,value);
    });
    url.searchParams.set("q",q.value);
    const r=await fetch(url);
    const {results}=await r.json();
    body.innerHTML="";empty.hidden=results.length>0;
    results.forEach(s=>{
      const tr=document.createElement("tr"),owing=parseFloat(s.balance)>0;
      const cells=[s.no,null,s.programme,s.status,CUR+s.balance];
      cells.forEach((c,i)=>{const td=document.createElement("td");
        if(i===1){const a=document.createElement("a");a.href=BASE+s.id+"/";a.textContent=s.name;td.appendChild(a)}
        else td.textContent=c;
        if(i===4){td.className="r";td.style.color=owing?"var(--bad)":"var(--ok)";td.style.fontWeight="600"}
        tr.appendChild(td)});
      body.appendChild(tr)});
  }
  q.addEventListener("input",()=>{clearTimeout(t);t=setTimeout(run,200)});run();
}

/* ------------------------------------------------------------------
   Table wrappers and chart defaults. The navigation shell lives in
   navigation.js; nothing here changes what a form, link or button does.
   ------------------------------------------------------------------ */
(function () {
  function wrapTables() {
    document.querySelectorAll("table.tbl").forEach(function (table) {
      const parent = table.parentElement;
      if (!parent || parent.classList.contains("tbl-wrap")) return;
      if (getComputedStyle(parent).overflowX !== "visible") return;
      if (table.closest(".tbl-wrap")) return;
      const wrapper = document.createElement("div");
      wrapper.className = "tbl-wrap";
      parent.insertBefore(wrapper, table);
      wrapper.appendChild(table);
    });
  }

  function chartDefaults() {
    if (!window.Chart) return;
    window.Chart.defaults.font.family =
      "'Figtree', ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif";
    window.Chart.defaults.color = "#64748B";
    window.Chart.defaults.borderColor = "#E2E8F0";
  }

  document.addEventListener("DOMContentLoaded", function () {
    wrapTables();
    chartDefaults();
  });
})();

/* Keep the app shell on the device for repeat visits on slow connections. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/sw.js').catch(function () { /* offline support is optional */ });
  });
}
