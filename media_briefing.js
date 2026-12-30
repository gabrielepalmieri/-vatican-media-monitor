/* Media Briefing — public reports from the scheduled ChatGPT monitor. */
(() => {
  'use strict';
  const byId = id => document.getElementById(id);
  const startDate = '2026-12-18';
  const statuses = ['significant','routine','incomplete','breaking'];
  const state = { active:false, busy:false, days:new Map(), pending:new Map(), errors:new Set(), limit:20, currentKey:'', breakingKey:'', revision:0 };
  const timeFormat = new Intl.DateTimeFormat('it-IT',{timeZone:'Europe/Rome',dateStyle:'long',timeStyle:'short'});
  const dateFormat = new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Rome',year:'numeric',month:'2-digit',day:'2-digit'});
  function localDay(now=new Date()){
    const p=dateFormat.formatToParts(now), get=k=>p.find(x=>x.type===k).value;
    return get('year')+'-'+get('month')+'-'+get('day');
  }
  function recentDays(){
    const base=Date.parse(localDay()+'T12:00:00Z');
    return Array.from({length:7},(_,i)=>new Date(base-i*86400000).toISOString().slice(0,10)).filter(k=>k>=startDate);
  }
  function element(tag,className,text){
    const node=document.createElement(tag);
    if(className)node.className=className;
    if(text!==undefined)node.textContent=text;
    return node;
  }
  function timeNode(timestamp){const t=element('time','',timeFormat.format(new Date(timestamp)));t.dateTime=timestamp;return t}
  function badge(status){
    return element('span','mb-badge '+(status==='breaking'?'breaking':status==='significant'?'significant':status==='incomplete'?'unverified':''),
      status==='breaking'?'Breaking News':status==='significant'?'Sviluppo rilevante':status==='incomplete'?'Verifica incompleta':'Monitoraggio ordinario');
  }
  function addLink(parent,label,url){
    try{
      const parsed=new URL(url);
      if(!['http:','https:'].includes(parsed.protocol))throw Error('Unsupported protocol');
      const a=element('a','',label);
      a.href=parsed.href;a.target='_blank';a.rel='noopener noreferrer';
      parent.append(a);
    }catch(e){parent.append(document.createTextNode(label))}
  }
  function appendText(parent,value){
    const re=/\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>]+)/g;
    let last=0;
    for(const match of value.matchAll(re)){
      parent.append(document.createTextNode(value.slice(last,match.index)));
      if(match[1]){
        const strong=element('strong');appendText(strong,match[1]);parent.append(strong);
      }else if(match[2])addLink(parent,match[2],match[3]);
      else{
        const raw=match[4], url=raw.replace(/[.,;:!?]+$/,'');
        addLink(parent,url,url);
        parent.append(document.createTextNode(raw.slice(url.length)));
      }
      last=match.index+match[0].length;
    }
    parent.append(document.createTextNode(value.slice(last)));
  }
  // Editorial sections are optional: existing archived reports remain unchanged.
  const editorialLabels = new Set([
    'Papa, Santa Sede, Curia Romana e Vaticano',
    'Chiesa nel mondo','Scenario internazionale','Da seguire','Letture consigliate','Limiti di verifica'
  ]);
  function editorialParts(report){
    const lines=report.split(/\r?\n/), parts=[];
    let part={heading:'',lines:[]};
    for(const line of lines){
      const m=line.match(/^#{2,3}\s+(.+?)\s*$/);
      if(m&&editorialLabels.has(m[1])){
        parts.push(part);part={heading:m[1],lines:[]};
      }else part.lines.push(line);
    }
    parts.push(part);return parts;
  }
  function reportNode(entry){
    const el=element('div','mb-report');
    const parts=entry.status==='breaking'?[]:editorialParts(entry.report);
    if(parts.length<2){appendText(el,entry.report);return el}
    el.classList.add('mb-editorial');
    for(const part of parts){
      if(part.heading)el.append(element('h3','mb-editorial-heading',part.heading));
      const body=part.lines.join('\n').trim();
      if(body){
        const section=element('div','mb-editorial-copy');
        // Keep the entire report searchable, and use the existing safe link renderer.
        appendText(section,body);el.append(section);
      }
    }
    return el;
  }
  function validated(payload,date,breaking=false){
    if(!payload||payload.date!==date||!Array.isArray(payload.reports))throw Error('Invalid archive');
    return payload.reports.filter(entry=>entry&&typeof entry.timestamp==='string'&&
      Number.isFinite(Date.parse(entry.timestamp))&&localDay(new Date(entry.timestamp))===date&&
      typeof entry.report==='string'&&entry.report.trim()&&statuses.includes(entry.status)&&
      (breaking?entry.status==='breaking'&&typeof entry.title==='string'&&entry.title.trim()&&typeof entry.id==='string'&&entry.id.trim():entry.status!=='breaking'));
  }
  async function loadDay(date,force=false){
    const breaking=date.startsWith('breaking/'), day=breaking?date.slice(9):date;
    if(!/^\d{4}-\d{2}-\d{2}$/.test(day)||day<startDate||day>localDay()||(breaking&&day<'2026-12-20'))return;
    if(state.pending.has(date))return state.pending.get(date);
    if(!force&&state.days.has(date)&&!state.errors.has(date))return;
    const pending=(async()=>{
      try{
        const res=await fetch('media-briefing/'+date+'.json?'+Date.now(),{cache:'no-store'});
        if(!res.ok&&res.status!==404)throw Error('Archive unavailable');
        const entries=res.status===404?[]:validated(await res.json(),day,breaking);
        const old=state.days.get(date); if(state.errors.has(date))state.revision++;
        if(JSON.stringify(old)!==JSON.stringify(entries)){state.days.set(date,entries);state.revision++}
        state.errors.delete(date);
      }catch(e){if(!state.errors.has(date))state.revision++;state.errors.add(date)}
    })();
    state.pending.set(date,pending);
    try{await pending}finally{state.pending.delete(date)}
  }
  function entryKey(e){return e.status==='breaking'?'breaking:'+e.id:'ordinary:'+e.timestamp}
  function entriesFor(keys){
    const seen=new Set();
    return keys.flatMap(k=>state.days.get(k)||[]).sort((a,b)=>Date.parse(b.timestamp)-Date.parse(a.timestamp))
      .filter(e=>{if(seen.has(entryKey(e)))return false;seen.add(entryKey(e));return true});
  }
  function current(){return entriesFor(recentDays())[0]}
  function breakingKeys(keys){return keys.map(k=>'breaking/'+k)}
  function breakingEntries(){return entriesFor(breakingKeys(recentDays()))}
  const breakingReadKey='vatican-media-monitor:breaking-read-ids';
  let breakingRead=new Set();
  function loadBreakingRead(){try{const ids=JSON.parse(localStorage.getItem(breakingReadKey)||'[]');if(Array.isArray(ids))breakingRead=new Set(ids.filter(x=>typeof x==='string'))}catch(e){}}
  loadBreakingRead();
  function markBreakingRead(items){for(const item of items)breakingRead.add(item.id);try{const existing=JSON.parse(localStorage.getItem(breakingReadKey)||'[]');if(Array.isArray(existing))existing.forEach(id=>breakingRead.add(id));localStorage.setItem(breakingReadKey,JSON.stringify([...breakingRead].slice(-1000)))}catch(e){}}
  function updateBreakingUnread(){
    const count=breakingEntries().filter(e=>!breakingRead.has(e.id)).length;
    const indicator=byId('mbBreakingCount'),button=byId('openMediaBriefing');
    if(indicator){indicator.hidden=!count;indicator.textContent=count>99?'99+':String(count)}
    if(button&&count){button.setAttribute('aria-label','Media Briefing – '+count+' Breaking News non lette');button.title=count+' Breaking News non lette'}
  }
  function renderBreaking(){
    const items=breakingEntries(), latest=current();
    // Keep alerts shown in this open panel visible until it is closed, including older unread alerts.
    const shown=state.breakingShown||(state.breakingShown=new Set());
    const visible=items.filter(e=>shown.has(e.id)||!breakingRead.has(e.id)||!latest||Date.parse(e.timestamp)>Date.parse(latest.timestamp));
    visible.forEach(e=>shown.add(e.id));
    const container=byId('mbBreaking');if(!container)return;
    const key=JSON.stringify(visible);if(key!==state.breakingKey){
      state.breakingKey=key;container.replaceChildren();container.hidden=!visible.length;
      for(const entry of visible){const card=element('article','mb-card mb-breaking-card'),meta=element('div','mb-meta');meta.append(badge('breaking'),timeNode(entry.timestamp));card.append(meta,element('h3','mb-breaking-title',entry.title),reportNode(entry));container.append(card)}
    }
    if(visible.length&&!document.hidden)markBreakingRead(visible);
    updateUnread(latest);
  }
  const readKey='vatican-media-monitor:briefing-last-read';
  let lastRead='';
  try{lastRead=localStorage.getItem(readKey)||''}catch(e){}
  let checkingLatest=false;
  function updateUnread(latest,viewed=false){
    if(viewed&&latest&&(!lastRead||Date.parse(latest.timestamp)>Date.parse(lastRead))){
      lastRead=latest.timestamp;
      try{localStorage.setItem(readKey,lastRead)}catch(e){}
    }
    const unread=!!latest&&(!Number.isFinite(Date.parse(lastRead))||Date.parse(latest.timestamp)>Date.parse(lastRead));
    const clock=byId('mbNewClock'),button=byId('openMediaBriefing');
    if(clock)clock.hidden=!unread;
    if(button){
      if(unread){button.setAttribute('aria-label','Media Briefing – nuovo aggiornamento');button.title='Nuovo briefing disponibile'}
      else{button.removeAttribute('aria-label');button.title=''}
    }
    updateBreakingUnread();
  }
  async function checkLatest(){
    if(checkingLatest||document.hidden)return;
    if(state.active){await refresh(true);return}
    checkingLatest=true;
    try{
      const keys=recentDays();
      await Promise.all([...keys.slice(0,2),...breakingKeys(keys.slice(0,2))].map(k=>loadDay(k,true)));
      await Promise.all(breakingKeys(keys.slice(2)).map(k=>loadDay(k)));
      if(!current())await Promise.all(keys.slice(2).map(k=>loadDay(k)));
      if(!state.active)updateUnread(current());
    }finally{checkingLatest=false}
  }
  // With editions at 08:00, 14:00 and 20:00, the normal overnight gap is 12 hours.
  function expectedEdition(now=new Date()){
    const hour=Number(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Rome',hour:'2-digit',hourCycle:'h23'}).format(now));
    const day=localDay(now), minute=Number(new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Rome',minute:'2-digit'}).format(now));
    const minutes=hour*60+minute;
    // Allow time for execution and publication (one hour).
    const slot=[20,14,8].find(h=>minutes>=h*60+60);
    if(slot!==undefined)return day+'T'+String(slot).padStart(2,'0');
    return new Date(Date.parse(day+'T12:00:00Z')-86400000).toISOString().slice(0,10)+'T20';
  }
  function editionKey(timestamp){
    const d=new Date(timestamp);
    const hour=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Rome',hour:'2-digit',hourCycle:'h23'}).format(d);
    return localDay(d)+'T'+hour;
  }
  function renderCurrent(){
    const latest=current(), key=latest?JSON.stringify(latest):'empty';
    const currentEl=byId('mbCurrent');
    if(state.currentKey!==key){
      state.currentKey=key;
      if(latest){
        const meta=element('div','mb-meta');meta.append(timeNode(latest.timestamp),badge(latest.status));
        currentEl.replaceChildren(meta,reportNode(latest));
        byId('mbLastTime').textContent='Ultimo resoconto: '+timeFormat.format(new Date(latest.timestamp));
      }else{
        currentEl.textContent='Nessun resoconto disponibile negli ultimi 7 giorni. Puoi consultare l’archivio selezionando una data.';
        byId('mbLastTime').textContent='';
      }
    }
    const warnings=[];
    if(state.errors.has(localDay()))warnings.push('Non è stato possibile aggiornare i dati. Verrà effettuato un nuovo tentativo.');
    if(latest&&editionKey(latest.timestamp)<expectedEdition())warnings.push('Il nuovo resoconto programmato non è ancora disponibile.');
    updateUnread(latest,true);
    renderBreaking();
    if(state.errors.has('breaking/'+localDay()))warnings.push('Non è stato possibile aggiornare le Breaking News.');
    byId('mbStatus').textContent=warnings.join(' ');
  }
  function normalized(s){return String(s).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase()}
  function renderArchive(){
    const date=byId('mbDate').value, latest=current(), query=normalized(byId('mbSearch').value.trim()), significant=byId('mbSignificant').checked;
    const keys=date?[date]:recentDays(), terms=query.split(/\s+/).filter(Boolean);
    let list=entriesFor([...keys,...breakingKeys(keys)]).filter(e=>(!significant||e.status==='significant'||e.status==='breaking')&&terms.every(t=>normalized((e.title||'')+' '+e.report).includes(t)));
    if(!date&&!query&&!significant&&latest)list=list.filter(e=>entryKey(e)!==entryKey(latest));
    const archive=byId('mbArchive');
    const opened=new Set(Array.from(archive.querySelectorAll('details[open]'),el=>el.dataset.timestamp));
    archive.replaceChildren();
    byId('mbArchiveStatus').textContent=[...keys,...breakingKeys(keys)].some(k=>state.errors.has(k))?'Alcuni resoconti non sono al momento accessibili.':list.length+' monitoraggi';
    if(!list.length)archive.append(element('p','empty','Nessun monitoraggio corrisponde alla selezione.'));
    for(const item of list.slice(0,state.limit)){
      const details=element('details','mb-entry'), summary=element('summary');
      summary.append(timeNode(item.timestamp),badge(item.status));
      if(item.status==='breaking')summary.append(element('span','mb-archive-title',item.title));
      details.dataset.timestamp=entryKey(item);details.open=opened.has(entryKey(item));
      if(item.status==='breaking')details.addEventListener('toggle',()=>{if(details.open){markBreakingRead([item]);updateUnread(current())}});
      details.append(summary,reportNode(item));archive.append(details);
    }
    byId('mbMore').hidden=list.length<=state.limit;
  }
  async function refresh(force=false){
    if(!state.active||state.busy)return;
    state.busy=true;
    const revision=state.revision;
    try{
      const today=localDay();byId('mbDate').max=today;
      const date=byId('mbDate').value;
      const keys=recentDays();
      if(date&&!keys.includes(date))keys.push(date);
      await Promise.all([...keys,...breakingKeys(keys)].map(k=>loadDay(k,force&&([today,recentDays()[1]].includes(k.replace('breaking/',''))))));
      if(!state.active)return;
      renderCurrent();
      if(revision!==state.revision||!byId('mbArchive').hasChildNodes())renderArchive();
    }finally{state.busy=false}
  }
  async function onFilter(){
    state.limit=20;
    const date=byId('mbDate').value;
    if(date&&(!state.days.has(date)||!state.days.has('breaking/'+date))){
      byId('mbArchiveStatus').textContent='Caricamento…';
      await Promise.all([loadDay(date),loadDay('breaking/'+date)]);
    }
    if(state.active)renderArchive();
  }
  byId('mbDate').max=localDay();
  byId('mbDate').addEventListener('change',onFilter);
  byId('mbSearch').addEventListener('input',onFilter);
  byId('mbSignificant').addEventListener('change',onFilter);
  byId('mbMore').addEventListener('click',()=>{state.limit+=20;renderArchive()});
  window.MediaBriefing={
    open(){if(state.active)return;state.active=true;state.breakingShown=new Set();refresh(true)},
    close(){state.active=false}
  };
  checkLatest();
  setInterval(checkLatest,120000);
  document.addEventListener('visibilitychange',checkLatest);
  window.addEventListener('storage',e=>{if(e.key===readKey){lastRead=e.newValue||'';updateUnread(current())}else if(e.key===breakingReadKey){loadBreakingRead();updateUnread(current())}});
})();