/* Original four-page runtime: top-level links enter the cached dashboard;
   embedded pages continue to use the original live JSON endpoints. */
(() => {
  'use strict';
  const names = ['index.html','futures-preview.html','margin.html','risk-preview.html','market-cycle.html'];
  function orderTabs(nav){names.forEach(name=>{const a=[...nav.querySelectorAll('a.view-tab')].find(a=>new URL(a.href,location.href).pathname.split('/').pop()===name);if(a)nav.append(a)});}
  const page = location.pathname.split('/').pop() || 'index.html';
  if (!names.includes(page)) return;
  const embedded = new URLSearchParams(location.search).get('view') === 'embedded';
  if (window === window.top && !embedded) {
    const target = new URL('dashboard.html', location.href);
    target.search = location.search;
    if(page==='margin.html'&&['#shareFlows','#memberHoldings','#marginSection'].includes(location.hash))target.searchParams.set('section',location.hash.slice(1));
    target.hash = page;
    document.documentElement.style.visibility = 'hidden';
    location.replace(target.href);
    return;
  }
  // Same-origin public JSON only: coalesce requests, revalidate stable URLs and
  // release the temporary decoded result after the preload/initialization window.
  const jsonRequests=new Map(), reuseMs=3000;
  function fetchJSON(url,cache){
    const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),12000);
    return fetch(url,{cache,signal:ctl.signal}).then(r=>{if(!r.ok)throw Error('HTTP '+r.status);return r.json()}).finally(()=>clearTimeout(timer));
  }
  window.dashboardVisible=window===window.top;
  window.readJSON=window.dashboardReadJSON=(input)=>{
    const u=new URL(input,location.href);
    if(u.origin!==location.origin)return fetchJSON(input,'no-store');
    u.searchParams.delete('t');const key=u.href,entry=jsonRequests.get(key);
    if(entry&&(entry.pending||Date.now()-entry.at<reuseMs))return entry.promise;
    const next={pending:true,at:0};
    const release=()=>{if(jsonRequests.get(key)===next)jsonRequests.delete(key)};
    next.promise=fetchJSON(key,'no-cache').then(data=>{next.pending=false;next.at=Date.now();setTimeout(release,reuseMs);return data},error=>{release();throw error});
    jsonRequests.set(key,next);return next.promise;
  };
  // Shared content observer: ignore ECharts' internal DOM churn and resize only changed geometry.
  window.dashboardObserveContent=(main,update)=>{
    const seen=new WeakSet();let queued=false;
    const hints=()=>main.querySelectorAll('.tbx').forEach(el=>{const hint=el.previousElementSibling;if(hint?.classList.contains('scroll-hint'))hint.hidden=el.scrollWidth<=el.clientWidth+1});
    const ro=new ResizeObserver(entries=>{for(const {target} of entries){const c=window.echarts?.getInstanceByDom(target);if(c&&target.clientWidth>0&&(Math.abs(c.getWidth()-target.clientWidth)>1||Math.abs(c.getHeight()-target.clientHeight)>1))c.resize({width:target.clientWidth,height:target.clientHeight});}hints();});
    function flush(){queued=false;update();main.querySelectorAll('.tbx,.ch,#curveN,#curveR,.spark-card>div:last-child').forEach(el=>{if(!seen.has(el)){seen.add(el);ro.observe(el)}});hints();}
    const schedule=()=>{if(!queued){queued=true;requestAnimationFrame(flush)}};
    const mo=new MutationObserver(records=>{if(records.some(r=>!r.target.closest?.('[_echarts_instance_]')))schedule()});
    mo.observe(main,{childList:true,subtree:true});addEventListener('resize',schedule);schedule();
    return {refresh:schedule,disconnect(){mo.disconnect();ro.disconnect()}};
  };
  const early={'index.html':['data/live.json','data/archive-index.json','preview-data/turnover-baseline.json'],
    'margin.html':['data/margin_balance.json','data/etf_share_flows.json'],
    'futures-preview.html':['data/ic_mo_strategy.json'],
    'risk-preview.html':['preview-data/global.json'],'market-cycle.html':['data/market_cycle.json']};
  const historical=new URLSearchParams(location.search).get('date');
  for(const url of early[page]||[]){
    if(page==='index.html'&&/^\d{4}-\d{2}-\d{2}$/.test(historical||'')&&url!=='data/archive-index.json')continue;
    window.dashboardReadJSON(url).catch(()=>{});
  }
  if (window === window.top || !embedded) return;
  let ready = false;
  const origin = location.origin;
  const post = data => parent.postMessage(data, origin);
  function keepTabVisible(){const a=document.querySelector('a.view-tab[aria-current="page"]'),nav=a?.closest('.view-tabs');if(!nav)return;const r=a.getBoundingClientRect(),n=nav.getBoundingClientRect();if(r.right>n.right)nav.scrollLeft+=r.right-n.right+4;else if(r.left<n.left)nav.scrollLeft-=n.left-r.left+4;}
  addEventListener('resize',keepTabVisible);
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
    if(event.data?.kind==='view-visibility' && event.data.page===page){window.dashboardVisible=!!event.data.visible;if(event.data.visible){keepTabVisible();sizeCharts();}}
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
      if([...nav.querySelectorAll('a.view-tab')].some(a=>new URL(a.href,location.href).pathname.split('/').pop()==='market-cycle.html'))return;
      const a=document.createElement('a');a.className='view-tab';a.href='market-cycle.html';
      a.innerHTML='<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12c2.5 0 2.5-7 5.5-7s2.5 10 5.5 10 2.5-7 5-7"/><circle cx="7.5" cy="5" r="1.25" fill="currentColor" stroke="none"/><circle cx="13" cy="15" r="1.25" fill="currentColor" stroke="none"/></svg><span>市场顶底</span>';nav.append(a);
    });
    document.querySelectorAll('.view-tabs').forEach(orderTabs);
    const head=document.querySelector('header.top .shell-head'),nav=document.querySelector('header.top .view-tabs'),controls=head?.querySelector('.ctl');
    if(head&&nav&&controls){head.insertBefore(nav,controls);document.querySelector('header.top .nav-row')?.remove();controls.querySelectorAll('button').forEach((button,i)=>{button.classList.add(i?'shell-refresh':'shell-guide');const label=i?'刷新':'口径说明';button.setAttribute('aria-label',label);button.title=label});}
    const brand=head?.querySelector('.brand');
    if(brand&&!brand.querySelector('.brand-name')){const name=document.createElement('span');name.className='brand-name';name.textContent='捞金自由看板';brand.querySelector('.mark').after(name);}
    keepTabVisible();
    report();
    const section=new URLSearchParams(location.search).get('section');
    if(page==='margin.html'&&['shareFlows','marginSection','memberHoldings'].includes(section))document.getElementById(section)?.scrollIntoView({block:'start'});
    // Report shell readiness even when a chart or optional resource fails.
    setTimeout(report,0);
  });
  addEventListener('load',report);
})();
