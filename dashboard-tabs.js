/* Original four-page runtime: top-level links enter the cached dashboard;
   embedded pages continue to use the original live JSON endpoints. */
(() => {
  'use strict';
  const names = ['index.html','margin.html','futures-preview.html','risk-preview.html','market-cycle.html'];
  const page = location.pathname.split('/').pop() || 'index.html';
  if (!names.includes(page)) return;
  const embedded = new URLSearchParams(location.search).get('view') === 'embedded';
  if (window === window.top && !embedded) {
    const target = new URL('dashboard.html', location.href);
    target.search = location.search;
    if(page==='margin.html'&&location.hash==='#shareFlows')target.searchParams.set('section','shareFlows');target.hash = page;
    document.documentElement.style.visibility = 'hidden';
    location.replace(target.href);
    return;
  }
  // Same-origin public JSON only: share in-flight requests and revalidate stable URLs.
  // No storage of credentials or account data, and no stale-on-error substitution.
  const jsonRequests=new Map();
  window.dashboardVisible=window===window.top;
  window.dashboardReadJSON=(input)=>{
    const u=new URL(input,location.href);
    if(u.origin!==location.origin)return fetch(input,{cache:'no-store'}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()});
    u.searchParams.delete('t');const key=u.href,entry=jsonRequests.get(key);
    if(entry&&(entry.pending||Date.now()-entry.at<3000))return entry.promise;
    const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),12000),next={pending:true,at:0};
    next.promise=fetch(key,{cache:'no-cache',signal:ctl.signal}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()}).then(data=>{next.pending=false;next.at=Date.now();return data},error=>{jsonRequests.delete(key);throw error}).finally(()=>clearTimeout(timer));
    jsonRequests.set(key,next);return next.promise;
  };
  const early={'index.html':['data/live.json','data/archive-index.json','preview-data/turnover-baseline.json'],
    'margin.html':['data/margin_balance.json','data/etf_share_flows.json'],
    'futures-preview.html':['data/ic_mo_strategy.json','preview-data/official/futures/IH.json','preview-data/official/futures/IF.json','preview-data/official/futures/IC.json','preview-data/official/futures/IM.json'],
    'risk-preview.html':['preview-data/global.json'],'market-cycle.html':['data/market_cycle.json']};
  for(const url of early[page]||[])window.dashboardReadJSON(url).catch(()=>{});
  if (window === window.top || !embedded) return;
  let ready = false;
  const origin = location.origin;
  const post = data => parent.postMessage(data, origin);
  function sizeCharts() {
    document.querySelectorAll('[_echarts_instance_]').forEach(el => {
      const chart = window.echarts?.getInstanceByDom(el);
      if (!chart || el.clientWidth <= 0) return;
      if (Math.abs(chart.getWidth()-el.clientWidth)>1 || Math.abs(chart.getHeight()-el.clientHeight)>1)
        chart.resize({width:el.clientWidth,height:el.clientHeight});
      chart.getZr().flush();
    });
  }
  function complete() {
    // Navigation readiness means the page shell exists, never that remote data finished.
    return !!document.querySelector('header.top .view-tabs');
  }
  function report() {
    if (ready || !complete()) return;
    ready = true;
    setTimeout(() => { sizeCharts();post({kind:'view-ready',page,width:innerWidth,height:innerHeight}); },0);
  }
  document.addEventListener('click', event => {
    const a = event.target.closest('a.view-tab');
    if (!a) return;
    const target = new URL(a.href);
    const name = target.pathname.split('/').pop();
    if (target.origin !== origin || !names.includes(name)) return;
    event.preventDefault();event.stopImmediatePropagation();
    post({kind:'navigate',page:name,sentAt:Date.now()});
  }, true);
  addEventListener('message',event => {
    if(event.source!==parent || event.origin!==origin) return;
    if(event.data?.kind==='view-visibility' && event.data.page===page)window.dashboardVisible=!!event.data.visible;
    if(event.data?.kind==='view-visibility' && event.data.page===page && event.data.visible && !document.hidden && ['index.html','risk-preview.html','market-cycle.html'].includes(page)) {
      if(page!=='index.html' || typeof view==='undefined' || view==='live') {
        if(typeof refresh==='function')refresh();
      }
    }
    if(event.data?.kind==='prepare-view') {
      sizeCharts();post({kind:'view-sized',page,width:innerWidth,height:innerHeight});
    }
  });
  document.addEventListener('DOMContentLoaded',() => {
    document.querySelectorAll('.view-tabs').forEach(nav=>{
      if(nav.querySelector('a[href="market-cycle.html"]'))return;
      const a=document.createElement('a');a.className='view-tab';a.href='market-cycle.html';
      a.innerHTML='<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12c2.5 0 2.5-7 5.5-7s2.5 10 5.5 10 2.5-7 5-7"/><circle cx="7.5" cy="5" r="1.25" fill="currentColor" stroke="none"/><circle cx="13" cy="15" r="1.25" fill="currentColor" stroke="none"/></svg><span>市场顶底</span>';nav.append(a);
    });
    document.querySelector('a.view-tab[aria-current="page"]')?.scrollIntoView({block:'nearest',inline:'nearest'});
    report();
    if(page==='margin.html'&&new URLSearchParams(location.search).get('section')==='shareFlows')document.getElementById('shareFlows')?.scrollIntoView({block:'start'});
    // Report shell readiness even when a chart or optional resource fails.
    setTimeout(report,0);
  });
  addEventListener('load',report);
})();
