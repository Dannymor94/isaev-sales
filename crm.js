'use strict';
const app=window.Telegram?.WebApp;
// Only a non-sensitive presentation preference is persisted, never CRM data or auth.
const densityKey='isaev-crm-density-v1',densityModes=['compact','standard','large'];
const densityToggle=document.getElementById('display-toggle'),densityPanel=document.getElementById('display-panel');
function setDensity(mode,persist=false){
  if(!densityModes.includes(mode))mode='compact';
  document.documentElement.dataset.density=mode;
  for(const button of document.querySelectorAll('[data-density-option]'))button.setAttribute('aria-pressed',String(button.dataset.densityOption===mode));
  if(persist)try{localStorage.setItem(densityKey,mode);}catch{}
}
let storedDensity=null;try{storedDensity=localStorage.getItem(densityKey);}catch{}
setDensity(storedDensity);
densityToggle.addEventListener('click',()=>{densityPanel.hidden=!densityPanel.hidden;densityToggle.setAttribute('aria-expanded',String(!densityPanel.hidden));});
for(const button of document.querySelectorAll('[data-density-option]'))button.addEventListener('click',()=>setDensity(button.dataset.densityOption,true));
const status=document.getElementById('status'), list=document.getElementById('deals');
const direction=document.getElementById('direction'), refresh=document.getElementById('refresh'), count=document.getElementById('count');
const search=document.getElementById('search'), summary=document.getElementById('summary');
let stage='all', work='all', tab='home', view='kanban', expanded=null, exactDeal=null;
const pages=['home','dialogs','deals-page','contacts','more'];
const titles={home:'Главная',dialogs:'Диалоги','deals-page':'Сделки',contacts:'Контакты',more:'Ещё'};
const stageFilter=document.getElementById('stage-filter');
const filterBox=document.getElementById('filterbox'), filterTitle=document.getElementById('filter-title'), resetFilters=document.getElementById('reset-filters');
const boardHint=document.getElementById('board-hint');
const boardStages=['new','working','offered','awaiting_payment','won','deferred','lost'];
const allWork=document.getElementById('all-work'), dueWork=document.getElementById('due-work');
const labels={general:'Общие обращения',tours:'Туры',consultations:'Консультации',books:'Книги',yoga:'Йога',new:'Новый',working:'В работе',offered:'Предложение',awaiting_payment:'Ожидает оплаты',won:'Успешно',lost:'Отказ',deferred:'Отложено'};
let busy=false, expired=false, stale=false, dragged=null, queueOnly=false;
let crmSession=null;
const recovery=document.getElementById('draft-recovery');
let recovered=[];
const incidentsPage=document.getElementById('incidents');
const shortStages={new:'Новый',working:'В работе',offered:'Предл.',awaiting_payment:'К оплате',won:'Успешно',deferred:'Отложено',lost:'Отказ'};
const reauth=document.getElementById('reauth'), reopen=document.getElementById('reopen');
let catalogData={products:[],templates:[],preferences:{}};
const catalog=document.getElementById('catalog');
const money=n=>new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:0}).format(n);
const firstTouch=document.getElementById('first-touch');
const prospectPage=document.getElementById('prospects');
const audiencePanel=document.getElementById('audience-panel');
let audienceFilter={search:'',source:null,tour:null,consent:null,offset:0};
let prospectSearch='',prospectOffset=0;
const clientProfile=document.getElementById('client-profile');
let selectedClient=null,clientSearch='',clientOffset=0,clientDealOffset=0,clientHistoryOffset=0;
function el(tag,text,cls){const node=document.createElement(tag); if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
async function rpc(op,auth,extra={}){
  const res=await fetch('/crm/api',{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify({op,...auth,...extra})});
  if(res.status===403){const e=Error('Доступ запрещён.');e.denied=true;e.expired=res.headers.get('X-CRM-Auth')==='reopen';if(e.expired)e.message='Сеанс завершён. Откройте CRM заново.';throw e;}
  if(res.status===409)throw Error('Данные изменились или операция недопустима. Обновите список.');
  if(!res.ok)throw Error('Не удалось получить подтверждение. Обновите список.');
  return res.json();
}
async function call(op,extra={}){
  if(!crmSession){const result=await rpc('session_start',{init_data:app.initData});if(typeof result.session!=='string'||!result.session)throw Error('Не удалось открыть защищённый сеанс.');crmSession=result.session;}
  return rpc(op,{session:crmSession},extra);
}
function showReauth(){crmSession=null;expired=true;stale=false;recovered=[];recovery.replaceChildren();recovery.hidden=true;for(const id of pages)document.getElementById(id).hidden=true;reauth.hidden=false;document.querySelector('nav').hidden=true;refresh.hidden=true;window.scrollTo(0,0);}
function openTab(next){
  tab=next;
  for(const id of pages)document.getElementById(id).hidden=id!==next;
  document.getElementById('page-title').textContent=titles[next];
  for(const b of document.querySelectorAll('nav button'))b.setAttribute('aria-pressed',String(b.dataset.tab===next));
  window.scrollTo(0,0);
}
function show(next,filters={}){
  if(busy||expired||stale)return;
  if(next==='deals-page'){
    stage=filters.stage||'all';work=filters.work||'all';direction.value=filters.direction||'all';search.value=filters.search||'';expanded=filters.id??null;exactDeal=filters.exact??null;
  }
  if(next==='dialogs')queueOnly=Boolean(filters.queue);
  if(next==='contacts'){selectedClient=filters.client??null;clientDealOffset=0;clientHistoryOffset=0;}
  openTab(next);run(load);
}
function openDeal(d){
  view='list';
  show('deals-page',{id:d.id,exact:d.id});
}
function moveDeal(d,next){
  if(busy||expired||stale||next===d.stage||['won','lost'].includes(d.stage)||!boardStages.includes(next))return;
  if(['won','lost'].includes(next)&&!window.confirm('Закрыть сделку: '+labels[next]+'?'))return;
  run(async()=>{await call('stage',{id:d.id,version:d.version,stage:next});if(stage!=='all')stage=next;await load();});
}
function acceptDrop(node,next){
  node.addEventListener('dragover',e=>{if(dragged&&!busy&&!expired&&dragged.stage!==next){e.preventDefault();e.dataTransfer.dropEffect='move';node.classList.add('drag-target');}});
  node.addEventListener('dragleave',e=>{if(!node.contains(e.relatedTarget))node.classList.remove('drag-target');});
  node.addEventListener('drop',e=>{e.preventDefault();node.classList.remove('drag-target');const d=dragged;dragged=null;if(d)moveDeal(d,next);});
}
function cardFor(d,data){
    const card=el('article',undefined,'deal');card.dataset.dealId=String(d.id);card.dataset.stage=d.stage;
    if(view==='kanban'&&!['won','lost'].includes(d.stage)){card.draggable=true;card.addEventListener('dragstart',e=>{if(busy||expired||e.target.closest('button,input,select,textarea,summary')){e.preventDefault();return;}dragged=d;e.dataTransfer.setData('text/plain',String(d.id));e.dataTransfer.effectAllowed='move';card.classList.add('dragging');});card.addEventListener('dragend',()=>{dragged=null;card.classList.remove('dragging');document.querySelectorAll('.drag-target').forEach(x=>x.classList.remove('drag-target'));});}
    const head=el('div',undefined,'deal-head'), names=el('div');
    names.append(el('h2',d.name));const dirTag=el('span',labels[d.direction]||d.direction,'direction-tag');dirTag.dataset.direction=d.direction;names.append(dirTag);if(d.product_name)names.append(el('p',d.product_name,'sub'));head.append(names,el('span',d.price_rub===null?'—':money(d.price_rub),'amount'));card.append(head);
    // The stage select is the single status control; its border follows the stage.
    if(d.contact_blocked)card.append(el('p','Не связываться · отказ клиента','due'));
    if(d.card_state==='unknown')card.append(el('p','Карточка требует восстановления','due'));
    if(d.topic_state==='unknown')card.append(el('p','Тема требует восстановления','due'));
    if(d.followup_due)card.append(el('p',(d.followup_ready?'Черновик готов · ':'Черновик · ')+d.followup_due.replace('T',' ')+' МСК',d.followup_ready?'due':'sub'));
    if(d.next_action)card.append(el('p',d.next_action+' · '+d.due_date,d.is_due?'due':'sub'));
    const actions=el('div',undefined,'actions'), select=el('select');
    select.setAttribute('aria-label','Статус сделки '+d.id);
    for(const s of data.stages){const option=el('option',labels[s]||s);option.value=s;select.append(option);}
    select.value=d.stage;select.className='stage-select';select.style.borderColor='var(--stage)';select.dataset.closed=String(['won','lost'].includes(d.stage));select.disabled=select.dataset.closed==='true';
    select.addEventListener('change',()=>{const next=select.value;select.value=d.stage;moveDeal(d,next);});actions.append(select);
    if(d.topic_url && /^https:\/\/t\.me\/c\/[0-9]+\/[0-9]+$/.test(d.topic_url)){
      const button=el('button','Переписка','chat-link');button.type='button';button.addEventListener('click',()=>app.openTelegramLink(d.topic_url));actions.append(button);
    }
    card.append(actions);
    const quick=el('div',undefined,'quick-actions');
    if(!['won','lost'].includes(d.stage)&&data.supervisor&&Number.isInteger(data.actor_id)&&!d.owner_id){
      actionButton(quick,'Взять в работу',()=>run(async()=>{await call('assign',{id:d.id,version:d.version,profile_version:d.profile_version,operator_id:data.actor_id});await load();}));
    }
    if(d.is_due&&d.next_action&&!['won','lost'].includes(d.stage))actionButton(quick,'Задача выполнена',()=>{if(window.confirm('Отметить задачу выполненной?'))run(async()=>{await call('next_action',{id:d.id,version:d.version,action:'',due_date:''});await load();});});
    if(quick.childElementCount)card.append(quick);
    const details=el('details',undefined,'detail-box');details.open=expanded===d.id;details.addEventListener('toggle',()=>{if(details.open)expanded=d.id;else if(expanded===d.id)expanded=null;});
    details.append(el('summary','Детали сделки'));
    const body=el('div');details.append(body);
    body.append(el('p',d.owner_id?'Ответственный назначен':'Без ответственного','sub'));
    body.append(el('p',d.price_rub===null?'Стоимость не указана':'Внесено '+money(d.paid_rub)+' · остаток '+money(d.balance_rub),'sub'));
    if(d.contact_blocked)body.append(el('p','Отправка заблокирована. Только клиент может возобновить общение через /resume.','sub'));
    else{
      if(!data.audience_restricted&&catalogData.templates.length)renderQuickReplies(body);
      actionButton(body,'Зафиксировать отказ от контакта',()=>{if(window.confirm('Клиент отказался от дальнейших сообщений? Черновики будут отменены.'))run(async()=>{await call('contact_stop',{client_id:d.client_id,profile_version:d.profile_version});await load();});});
    }
    if(data.supervisor&&d.topic_state==='unknown')actionButton(body,'Восстановить подтверждённую тему',()=>run(async()=>{await call('topic_recover',{client_id:d.client_id});await load();}));
    if(data.supervisor&&d.topic_state==='ready'&&d.card_state==='unknown')actionButton(body,'Восстановить подтверждённую карточку',()=>run(async()=>{await call('card_recover',{client_id:d.client_id});await load();}));
    if(data.audience_restricted){
      if(d.followup_due){const hold=el('details',undefined,'task');hold.append(el('summary','Старый черновик · отправка недоступна'));hold.append(el('p','Черновик сохранён в базе, но не доступен для отправки в пилоте.','sub'));actionButton(hold,'Отменить черновик',()=>{if(window.confirm('Отменить запланированный черновик?'))run(async()=>{await call('followup_finish',{id:d.id,version:d.version,kind:'cancelled'});await load();});});body.append(hold);}
    }else if(!d.contact_blocked&&(d.followup_due||!['won','lost'].includes(d.stage)))renderFollowup(body,d,data);
    if(data.scenarios_enabled&&d.direction==='tours')renderScenario(body,d);
    renderCommerce(body,d,data);
    const closed=['won','lost'].includes(d.stage);
    if(closed&&data.supervisor){
      const correction=el('details',undefined,'task');correction.append(el('summary','Исправить закрытие сделки'),el('p','Вернуть в работу, сохранив оплаты и историю. Старые задачи и черновики не возобновятся.','sub'));
      const reason=el('textarea');reason.maxLength=500;reason.setAttribute('aria-label','Причина исправления');correction.append(reason);
      actionButton(correction,'Вернуть в работу',()=>{if(!reason.value.trim()){status.textContent='Укажите причину.';return;}if(window.confirm('Вернуть сделку в работу?'))run(async()=>{await call('deal_reopen',{id:d.id,version:d.version,reason:reason.value});stage='all';expanded=d.id;await load();});});body.append(correction);
    }
    if(!closed){
      const task=el('details',undefined,'task');
      task.hidden=Boolean(d.contact_blocked);
      task.append(el('summary',d.next_action?'Изменить следующее действие':'Запланировать действие'));
      const label=el('label','Что сделать'), action=el('input');action.maxLength=240;action.value=d.next_action;
      label.append(action);task.append(label);
      const dateLabel=el('label','Дата'), date=el('input');date.type='date';date.value=d.due_date||data.today;dateLabel.append(date);task.append(dateLabel);
      const save=el('button','Сохранить');save.type='button';
      save.addEventListener('click',()=>{if(!action.value.trim()||!date.value){status.textContent='Укажите действие и дату.';return;}run(async()=>{await call('next_action',{id:d.id,version:d.version,action:action.value,due_date:date.value});await load();});});task.append(save);
      if(d.next_action){const clear=el('button','Выполнено');clear.type='button';clear.addEventListener('click',()=>run(async()=>{await call('next_action',{id:d.id,version:d.version,action:'',due_date:''});await load();}));task.append(clear);}
      body.append(task);
      if(d.direction==='general'){
        const classify=el('details',undefined,'task');classify.append(el('summary','Указать направление'));
        const select=el('select');select.setAttribute('aria-label','Направление обращения');
        for(const v of ['tours','consultations','books','yoga']){const opt=el('option',labels[v]);opt.value=v;select.append(opt);}
        const assign=el('button','Сохранить направление');assign.type='button';
        assign.addEventListener('click',()=>run(async()=>{await call('classify',{id:d.id,version:d.version,direction:select.value});await load();}));
        classify.append(select,assign);body.append(classify);
      }
    }

    card.append(details);return card;
}
function render(data){
  list.replaceChildren();summary.replaceChildren();list.className='';
  boardHint.hidden=view!=='kanban';
  const activeFilters=[exactDeal?'Выбранная сделка':null,direction.value!=='all'?labels[direction.value]:null,stage!=='all'?labels[stage]:null,search.value?'Поиск':null,work==='due'?'Сегодня и просрочено':work==='today'?'Сегодня':work==='overdue'?'Просрочено':work==='followup'?'Черновики к сроку':null].filter(Boolean);
  filterTitle.textContent=filterBox.open?(activeFilters.length?'Фильтры: '+activeFilters.join(' · '):'Фильтры и поиск'):(activeFilters.length?'Фильтры · '+activeFilters.length:'Фильтры');filterTitle.title=activeFilters.join(' · ');
  allWork.setAttribute('aria-pressed',String(work==='all'));dueWork.setAttribute('aria-pressed',String(work!=='all'));dueWork.textContent=(work==='overdue'?'Просрочено · '+data.overdue_count:'Сегодня · '+Math.max(0,data.due_count-data.overdue_count));
  stageFilter.replaceChildren();for(const s of ['all',...data.stages]){const opt=el('option',s==='all'?'Все стадии':labels[s]);opt.value=s;stageFilter.append(opt);}stageFilter.value=stage;
  for(const b of document.querySelectorAll('#views button'))b.setAttribute('aria-pressed',String(b.dataset.view===view));
  const total=Object.values(data.counts).reduce((a,b)=>a+b,0);
  for(const s of ['all',...boardStages.filter(s=>data.stages.includes(s))]){
    const b=el('button');b.dataset.stage=s;b.append(el('span',s==='all'?'Все':shortStages[s]),el('b',String(s==='all'?total:data.counts[s])));b.setAttribute('aria-label',(s==='all'?'Все':labels[s])+' · '+(s==='all'?total:data.counts[s]));if(s!=='all')acceptDrop(b,s);b.type='button';b.setAttribute('aria-pressed',String(stage===s));b.addEventListener('click',()=>{stage=stage===s?'all':s;run(load);});summary.append(b);
  }
  count.textContent='Сделок: '+data.total+(data.total>data.deals.length?' · показано '+data.deals.length:'');
  if(view==='kanban'){
    list.className='kanban';
    for(const s of boardStages.filter(s=>data.stages.includes(s)&&(stage==='all'||s===stage))){
      const col=el('section',undefined,'column');col.dataset.stage=s;acceptDrop(col,s);const heading=el('h3',labels[s]);heading.append(el('b',String(data.counts[s])));col.append(heading);
      const ds=data.deals.filter(d=>d.stage===s);const known=ds.filter(d=>d.price_rub!==null);if(known.length)col.append(el('p','Сумма показанных: '+money(known.reduce((a,d)=>a+d.price_rub,0)),'board-money'));for(const d of ds)col.append(cardFor(d,data));
      if(!ds.length)col.append(el('p','Нет сделок','empty'));list.append(col);
    }
  }else if(view==='table'){
    list.className='table-wrap';const table=el('table'),thead=el('thead'),head=el('tr');
    for(const title of ['Клиент / услуга','Стадия','Сумма',''])head.append(el('th',title));thead.append(head);table.append(thead);
    const tbody=el('tbody');for(const d of data.deals){const tr=el('tr'),name=el('td',d.name);name.append(el('p',d.product_name||labels[d.direction],'sub'));const st=el('td'),tag=el('span',labels[d.stage],'stage-tag');tag.dataset.stage=d.stage;st.append(tag);tr.append(name,st,el('td',d.price_rub===null?'—':money(d.price_rub)));
      const cell=el('td');actionButton(cell,'Открыть',()=>{view='list';expanded=d.id;render(data);document.querySelector('[data-deal-id="'+d.id+'"]')?.scrollIntoView({block:'start'});});tr.append(cell);tbody.append(tr);
    }table.append(tbody);list.append(table);
  }else for(const d of data.deals)list.append(cardFor(d,data));
  if(!data.deals.length&&view!=='kanban')list.append(el('p','Нет доступных сделок.','empty'));
}
function miniRow(parent,d,subtitle,handler){
  const btn=el('button',undefined,'mini-row'),names=el('span',d.name);names.append(el('small',subtitle));btn.append(names,el('span','›'));btn.type='button';btn.addEventListener('click',handler);parent.append(btn);
}
function openQueued(q){
  if(q.topic_url&&/^https:\/\/t\.me\/c\/[0-9]+\/[0-9]+$/.test(q.topic_url))app.openTelegramLink(q.topic_url);
  else{view='list';show('deals-page',{search:String(q.client_id)});}
}
function renderQueue(parent,queue,limit=500){
  for(const q of queue.clients.slice(0,limit)){
    const minutes=q.waiting_minutes;
    const elapsed=Number.isInteger(minutes)?' · '+(minutes<1?'только что':minutes<60?minutes+' мин':minutes<1440?Math.floor(minutes/60)+' ч':Math.floor(minutes/1440)+' дн') : '';
    miniRow(parent,q,(q.delivered?'Ждёт ответа':'Доставка требует проверки')+elapsed,()=>openQueued(q));
    parent.lastElementChild.classList.add('queue-row');
    if(!q.delivered)parent.lastElementChild.classList.add('pending-delivery');
    if(queueOnly&&Number.isInteger(q.update_id)){
      const details=el('details',undefined,'task');details.append(el('summary','Отметить вручную'));
      details.append(el('p','Только если вы уже ответили другим способом или проверили, что ответ не требуется. Сообщение не отправляется.','sub'));
      const note=el('input');note.maxLength=240;note.placeholder='Причина';note.setAttribute('aria-label','Причина закрытия ожидания '+q.client_id);details.append(note);
      actionButton(details,'Закрыть ожидание',()=>{if(!note.value.trim()){status.textContent='Укажите причину.';return;}run(async()=>{await call('reply_review',{client_id:q.client_id,update_id:q.update_id,note:note.value});await load();});});parent.append(details);
    }
  }
  if(!queue.total)parent.append(el('p','Нет новых обращений без ответа.','empty'));
}
function renderHome(data,due,queue,incidents){
  const page=document.getElementById('home');page.replaceChildren();
  const metrics=el('div',undefined,'metrics workday-metrics');
  for(const [name,n,color,fn] of [
    ['Ждут ответа',queue.total,'new',()=>show('dialogs',{queue:true})],
    ['Задачи сегодня',Math.max(0,data.due_count-data.overdue_count),'working',()=>show('deals-page',{work:'today'})],
    ['Просрочено',data.overdue_count,'lost',()=>show('deals-page',{work:'overdue'})],
    ['К оплате',data.counts.awaiting_payment,'awaiting_payment',()=>show('deals-page',{stage:'awaiting_payment'})]]){
    const b=el('button',undefined,'metric');b.dataset.stage=color;b.type='button';b.append(el('span',name),el('b',String(n)));b.addEventListener('click',fn);metrics.append(b);
  }page.append(metrics);
  if(incidents&&incidents.total){
    const alert=el('div',undefined,'panel workday-alert');alert.append(el('strong','Требуют проверки: '+incidents.total),el('p','Есть операции с неподтверждённым результатом. Не отправляйте их повторно вслепую.','sub'));
    actionButton(alert,'Проверить доставку',()=>show('more'));page.append(alert);
  }
  if(data.followup_due_count)actionButton(page,'Черновики к сроку · '+data.followup_due_count,()=>show('deals-page',{work:'followup'}));
  page.append(el('h2','Ждут ответа','workday-title'));renderQueue(page,queue,5);
  if(queue.total>5)actionButton(page,'Все ожидающие',()=>show('dialogs',{queue:true}));
  page.append(el('h2','Задачи к выполнению','workday-title'));
  for(const d of due.deals.slice(0,5))miniRow(page,d,d.next_action+' · '+d.due_date,()=>openDeal(d));
  if(!due.deals.length)page.append(el('p','Нет задач к выполнению.','empty'));
  const hero=el('details',undefined,'hero finance-summary');hero.append(el('summary','Финансы'),el('p','К получению · активные сделки','sub'),el('strong',money(data.potential_rub)),el('p','Получено (нетто): '+money(data.paid_total_rub),'sub'));
  if(data.unknown_price)hero.append(el('p','Без указанной цены: '+data.unknown_price,'sub'));page.append(hero);
  page.append(el('p','Очередь учитывает обращения, полученные после обновления Stable.','queue-note'));
}
function renderIncidents(data){
  incidentsPage.replaceChildren();incidentsPage.hidden=false;
  const panel=el('details',undefined,'panel');panel.open=Boolean(data.total);panel.append(el('summary','Контроль доставки · '+data.total));
  panel.append(el('p','Проверка вручную. Отметка проверки не подтверждает доставку и не повторяет отправку.','sub'));
  for(const item of data.items){
    const row=el('div',undefined,'incident-item');row.append(el('strong',item.client||'Клиент не определён'),el('p',(item.direction==='in'?'Входящее':item.direction==='out'?'Исходящее':'Операция')+' · '+item.created_at+' UTC','sub'),el('p','Событие #'+item.id+(item.methods?' · '+item.methods:''),'sub'));
    const note=el('input');note.maxLength=240;note.placeholder='Результат ручной проверки';note.setAttribute('aria-label','Результат проверки '+item.id);row.append(note);
    actionButton(row,'Отметить проверенным',()=>{if(!note.value.trim()){status.textContent='Укажите результат проверки.';return;}run(async()=>{await call('incident_review',{id:item.id,note:note.value});await load();});});
    panel.append(row);
  }
  if(!data.total)panel.append(el('p','Нет непроверенных операций.','empty'));
  if(data.total>data.items.length)panel.append(el('p','Показаны первые '+data.items.length+' операций.','sub'));
  incidentsPage.append(panel);
}
function renderClients(data,dialogs,queue){
  const page=document.getElementById(dialogs?'dialogs':'contact-list');page.replaceChildren();
  if(dialogs){const controls=el('div',undefined,'toolbar');actionButton(controls,'Ждут ответа · '+queue.total,()=>show('dialogs',{queue:true}));actionButton(controls,'Все клиенты',()=>show('dialogs'));page.append(controls);if(queueOnly){renderQueue(page,queue);return;}}
  const seen=new Set();page.append(el('p',dialogs?'Один клиент — одна тема Telegram.':'Клиенты с зарегистрированными сделками.','sub'));
  if(dialogs&&!data.deals.some(d=>d.topic_url))page.append(el('p','Клиентские темы ещё не подключены. Переписка пока в общей группе.','panel'));
  for(const d of data.deals){if(seen.has(d.client_id))continue;seen.add(d.client_id);const n=data.deals.filter(x=>x.client_id===d.client_id).length;
    miniRow(page,d,(d.username?'@'+d.username+' · ':'')+'Сделок: '+n+(dialogs&&!d.topic_url?' · тема не создана':''),()=>{if(dialogs&&d.topic_url&&/^https:\/\/t\.me\/c\/[0-9]+\/[0-9]+$/.test(d.topic_url))app.openTelegramLink(d.topic_url);else openClient(d.client_id);});
  }
  if(!seen.size)page.append(el('p','Нет клиентов со сделками.','empty'));
  if(data.total>data.deals.length)page.append(el('p','Показаны клиенты из первых '+data.deals.length+' сделок.','sub'));
}
function field(parent,title,type='text',value=''){
  const label=el('label',title), input=el('input');input.type=type;input.value=value;
  label.append(input);parent.append(label);return input;
}
function productSelect(parent,dir,current=''){
  const select=el('select');select.setAttribute('aria-label','Продукт');
  const none=el('option','Без конкретного продукта');none.value='';select.append(none);
  for(const item of catalogData.products.filter(x=>x.direction===dir&&(x.active||String(x.id)===current))){
    const o=el('option',item.name+' · '+money(item.price_rub)+(item.active?'':' (архив)'));o.value=String(item.id);select.append(o);
  }
  if(current&&![...select.options].some(o=>o.value===current)){const old=el('option','Прежний продукт');old.value=current;select.append(old);}
  select.value=current;parent.append(select);return select;
}
function actionButton(parent,title,handler){
  const b=el('button',title);b.type='button';b.addEventListener('click',handler);parent.append(b);return b;
}
function integer(input){return input.value.trim()===''?NaN:Number(input.value);}
function signedText(text){
  const signature=catalogData.preferences?.signature;
  return signature?text+'\n\n'+signature:text;
}
const scenarioStates={new:'Новый контакт',introduced:'Знакомство',interested:'Есть интерес',program:'Программа',invited:'Приглашение в бот',questions:'Вопросы',deferred:'Нужно время',ready:'Готовность к участию',stopped:'Контакт прекращён'};
const scenarioEvents={begin:'Начать знакомство',interested:'Есть интерес',program_requested:'Просит программу',invite_requested:'Просит приглашение в бот',question:'Вопрос об условиях',later:'Нужно время',ready:'Готов участвовать',declined:'Отказ от общения',unclear:'Неоднозначный ответ'};
const scenarioReasons={refusal_or_terminal:'Контакт прекращён',unresolved_delivery:'Сначала проверьте предыдущую отправку',unresolved_inbound:'Сначала проверьте входящее сообщение',closed_deal:'Сделка закрыта',consent_required:'Нет подтверждённого согласия',unclear_intent:'Нужно решение менеджера',no_transition:'Нет допустимого перехода',manager_confirmation_required:'Решение требует подтверждения'};
function renderScenario(parent,d){
  const panel=el('details',undefined,'task');panel.append(el('summary','Помощник · Кизинка'));
  const content=el('div');panel.append(content);parent.append(panel);
  const eventLabel=x=>scenarioEvents[x]||x;
  const stateLabel=x=>scenarioStates[x]||x;
  function showHistory(target,history){
    for(const item of history.items)target.append(el('p',item.created_at+' UTC · '+eventLabel(item.event)+' · '+stateLabel(item.target)+' · '+({draft:'Решение',review:'Проверка',stop:'Стоп'}[item.action]||item.action),'sub'));
    if(history.next_before){const next=actionButton(target,'Ещё решения',()=>run(async()=>{const page=await call('scenario_history',{id:d.id,before:history.next_before});next.remove();showHistory(target,page);}));}
  }
  async function fetchPanel(){
    const s=await call('scenario_status',{id:d.id});
    content.replaceChildren();
    content.append(el('p','Сценарий фиксирует решения. Сообщения отправляются только вручную.','sub'));
    if(!s.instance){
      if(s.can_seed)actionButton(content,'Подготовить сценарий Кизинки',()=>run(async()=>{await call('scenario_seed');await fetchPanel();}));
      if(s.can_attach)actionButton(content,'Подключить сценарий Кизинки',()=>{if(window.confirm('Подключить сценарий Кизинки к этой сделке?'))run(async()=>{await call('scenario_attach',{id:d.id,version:s.deal_version,graph_digest:s.latest.digest});await fetchPanel();});});
      if(!s.can_attach)content.append(el('p',s.blocked?'Контакт запрещён.':s.permission!=='granted'?'Требуется подтверждённое согласие в разделе «Потенциальные клиенты».':s.closed?'Сделка закрыта.':s.unresolved?'Требуется сверка доставки.':'Нет опубликованного сценария.','sub'));
      return;
    }
    content.append(el('p','Состояние: '+stateLabel(s.instance.state)+' · версия графа '+s.instance.graph_version,'due'));
    const event=el('select');event.setAttribute('aria-label','Событие сценария');
    for(const [key,name] of Object.entries(scenarioEvents)){const o=el('option',name);o.value=key;event.append(o);}
    if(s.instance.state!=='new')event.value='question';
    const source=el('select');source.setAttribute('aria-label','Источник события сценария');
    const manual=el('option','Ручная фиксация менеджером');manual.value='';source.append(manual);
    if(s.source_update!==null){const o=el('option','Последнее входящее #'+s.source_update);o.value=String(s.source_update);source.append(o);source.value=o.value;}
    const recommendation=el('div'),approvedDraft=el('div');
    const invalidate=()=>{recommendation.replaceChildren();approvedDraft.replaceChildren();};
    event.addEventListener('change',invalidate);source.addEventListener('change',invalidate);
    const intent=el('details',undefined,'task');intent.append(el('summary','Распознать ответ клиента'));
    intent.append(el('p','Вставьте ответ вручную. Текст анализируется правилами на сервере, не сохраняется и не передаётся LLM. Выберите событие самостоятельно.','sub'));
    const input=el('textarea');input.maxLength=2000;input.setAttribute('aria-label','Ответ клиента для распознавания');intent.append(input);
    const suggestion=el('div');let suggested=null;
    const topicLabels={price:'Стоимость',housing:'Размещение',schedule:'Даты',payment:'Оплата',program:'Программа',invite:'Приглашение',later:'Отложенное решение',ready:'Готовность к участию',interest:'Интерес',refusal:'Возможный отказ'};
    const why={ambiguous_context:'Неоднозначный контекст или цитата',explicit_optout:'Явный отказ от общения',possible_optout:'Возможный отказ — проверьте контекст',negation:'Обнаружено отрицание',multiple_events:'Несколько разных намерений',no_rule:'Нет надёжного правила',single_event:'Совпадение с одним типом события'};
    input.addEventListener('input',()=>{suggested=null;suggestion.replaceChildren();invalidate();});
    actionButton(intent,'Распознать намерение',()=>{
      if(!input.value.trim()){status.textContent='Вставьте ответ клиента.';return;}
      run(async()=>{
        suggestion.replaceChildren();invalidate();
        const result=await call('scenario_classify',{id:d.id,text:input.value});
        suggested=result.event;
        suggestion.append(el('p','Предложение: '+eventLabel(result.event),'due'),el('p',why[result.reason]||result.reason,'sub'));
        if(result.topics.length)suggestion.append(el('p','Темы: '+result.topics.map(x=>topicLabels[x]||x).join(', '),'sub'));
        actionButton(suggestion,'Выбрать предложенное событие',()=>{
          if(suggested===null||busy||stale||expired)return;
          event.value=suggested;invalidate();input.value='';suggestion.replaceChildren();suggested=null;
          status.textContent='Событие выбрано. Проверьте его и рассчитайте рекомендацию.';
        });
      });
    });
    intent.append(suggestion);content.append(intent,event,source);
    actionButton(content,'Рассчитать рекомендацию',()=>run(async()=>{
      invalidate();
      const p=await call('scenario_preview',{id:d.id,event:event.value,source_update:source.value?Number(source.value):null});
      const v=p.proposal;
      recommendation.append(el('p',scenarioReasons[v.reason]||v.reason,'due'),el('p',stateLabel(v.source)+' → '+stateLabel(v.target),'sub'));
      if(p.draft)recommendation.append(el('p',p.draft.guide,'sub'),el('p','Текст будет доступен после подтверждения решения.','sub'));
      const key=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');
      actionButton(recommendation,v.action==='stop'?'Подтвердить прекращение контакта':'Зафиксировать решение',()=>{
        if(v.action==='stop'&&!window.confirm('Зафиксировать прекращение контакта? При явном отказе общение будет заблокировано для всего клиента.'))return;
        run(async()=>{
          const r=await call('scenario_approve',{id:d.id,event:v.event,source_update:p.source_update,request_id:key,fingerprint:p.fingerprint});
          const holder=await fetchPanel();
          // Replay never exposes a reusable draft; explicit new decision required.
          if(holder&&r.action==='draft'&&!r.replayed&&p.draft){
            const after=el('div',undefined,'panel');after.append(el('p','Решение сохранено. Сообщение НЕ отправлено.','due'));
            const draft=el('textarea');draft.value=p.draft.text;draft.setAttribute('aria-label','Черновик сценария');after.append(draft);
            after.append(el('p','Проверьте актуальность условий и согласие клиента перед ручной отправкой. При новом сообщении обновите рекомендацию.','sub'));
            actionButton(after,'Копировать черновик сценария',async()=>{
              if(stale||busy||expired)return;
              if(/\[(актуальная|персональная) ссылка/.test(draft.value)){status.textContent='Сначала вставьте проверенную ссылку.';return;}
              // No transport call. Recheck current server state before making text convenient to copy.
              let allowed=false;
              await run(async()=>{const fresh=await call('scenario_status',{id:d.id});allowed=Boolean(fresh.instance&&fresh.instance.version===r.version&&fresh.deal_version===p.deal_version&&fresh.profile_version===p.profile_version&&!fresh.blocked&&!fresh.closed&&!fresh.unresolved&&!fresh.inbound_pending&&fresh.permission==='granted'&&JSON.stringify(fresh.latest_inbound)===JSON.stringify(p.latest_inbound));if(!allowed)after.remove();});
              if(!allowed){if(!stale&&!expired)status.textContent='Состояние изменилось. Рассчитайте рекомендацию заново.';return;}
              try{await navigator.clipboard.writeText(draft.value);status.textContent='Черновик скопирован. Отправьте вручную.';}catch{draft.focus();draft.select();status.textContent='Скопируйте выделенный текст.';}
            });
            holder.append(after);
          }
        });
      });
    }));
    content.append(recommendation,approvedDraft);
    const journal=el('details');journal.append(el('summary','История решений'));showHistory(journal,s.history);content.append(journal);return approvedDraft;
  }
  panel.addEventListener('toggle',()=>{if(panel.open&&!content.childElementCount&&!busy&&!stale&&!expired)run(fetchPanel);});
}
function renderFollowup(parent,d,data){
  const closed=['won','lost'].includes(d.stage);
  const panel=el('details',undefined,'task');panel.append(el('summary',d.followup_due?'Запланированный черновик':'Запланировать сообщение'));
  panel.append(el('p','Время по Москве. Сообщение не отправляется автоматически.','sub'));
  const time=el('input');time.type='datetime-local';time.setAttribute('aria-label','Дата и время касания');time.value=d.followup_due||data.now_local||'';
  const text=el('textarea');text.maxLength=3000;text.setAttribute('aria-label','Черновик касания');text.value=d.followup_text||'';text.dataset.recovery='Касание';text.dataset.deal=String(d.id);text.dataset.original=text.value;
  time.dataset.recovery='Время касания (МСК)';time.dataset.deal=String(d.id);time.dataset.original=time.value;
  panel.append(time,text);
  if(!closed){
    actionButton(panel,'Вставить шаблон',()=>{if(!text.value.trim()&&catalogData.templates.length)text.value=signedText(catalogData.templates[0].text);});
    actionButton(panel,'Сохранить черновик',()=>{if(!text.value.trim()||!time.value){status.textContent='Укажите текст и время.';return;}run(async()=>{await call('followup_save',{id:d.id,version:d.version,text:text.value,due_at:time.value});expanded=d.id;await load();});});
    if(d.followup_due){
      actionButton(panel,'Копировать сохранённый текст',async()=>{try{await navigator.clipboard.writeText(d.followup_text);status.textContent='Скопировано. Отправьте вручную в Telegram.';}catch{ text.value=d.followup_text;text.focus();text.select();status.textContent='Скопируйте выделенный текст.';}});
      actionButton(panel,'Отметить отправленным',()=>{if(window.confirm('Вы уже отправили сохранённый текст клиенту вручную?'))run(async()=>{await call('followup_finish',{id:d.id,version:d.version,kind:'sent_recorded'});await load();});});
    }
  }else{time.readOnly=true;text.readOnly=true;}
  if(d.followup_due)actionButton(panel,'Отменить черновик',()=>{if(window.confirm('Удалить запланированный черновик?'))run(async()=>{await call('followup_finish',{id:d.id,version:d.version,kind:'cancelled'});await load();});});
  parent.append(panel);
}
function renderPreferences(parent,prefs){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Моя подпись и напоминания'));
  const label=el('label','Подпись для шаблонов'), signature=el('input');signature.maxLength=120;signature.value=prefs.signature||'';label.append(signature);
  const opt=el('label','Получать личную сводку в Telegram'),check=el('input');check.type='checkbox';check.checked=Boolean(prefs.reminders);opt.prepend(check);
  panel.append(label,opt,el('p',prefs.reminder_service?'Одна сводка в день с 09:00 до 20:00 МСК, если есть задачи.':'Сервис напоминаний на сервере выключен. Настройка сохранится.','sub'));
  actionButton(panel,'Сохранить настройки',()=>run(async()=>{await call('preferences_save',{signature:signature.value,reminders:check.checked});await load();}));parent.append(panel);
}
function renderQuickReplies(parent){
  const panel=el('details',undefined,'task');panel.append(el('summary','Быстрые ответы'));
  const select=el('select');select.setAttribute('aria-label','Выбрать быстрый ответ');
  for(const [i,t] of catalogData.templates.entries()){const o=el('option',t.name);o.value=String(i);select.append(o);}
  const draft=el('textarea');draft.setAttribute('aria-label','Черновик быстрого ответа');draft.value=signedText(catalogData.templates[0].text);
  select.addEventListener('change',()=>{draft.value=signedText(catalogData.templates[Number(select.value)].text);});
  panel.append(select,draft);
  actionButton(panel,'Копировать ответ',async()=>{try{await navigator.clipboard.writeText(draft.value);status.textContent='Ответ скопирован. Вставьте в Telegram через Reply или /send.';}catch{draft.focus();draft.select();status.textContent='Скопируйте выделенный текст.';}});
  parent.append(panel);
}
function renderCommerce(card,d,data){
  const closed=['won','lost'].includes(d.stage);
  if(!closed){
    const terms=el('details',undefined,'task');terms.append(el('summary','Продукт и стоимость'));
    const product=productSelect(terms,d.direction,d.product);
    const price=field(terms,'Согласованная стоимость, ₽','number',d.price_rub??'');price.min=0;price.step=1;
    product.addEventListener('change',()=>{const x=catalogData.products.find(x=>String(x.id)===product.value);if(x)price.value=x.price_rub;});
    actionButton(terms,'Сохранить',()=>{const n=integer(price);if(!Number.isSafeInteger(n)||n<0){status.textContent='Укажите стоимость целыми рублями.';return;}run(async()=>{await call('quote',{id:d.id,version:d.version,product_id:product.value?Number(product.value):null,price_rub:n});await load();});});
    card.append(terms);
  }
  if(d.price_rub!==null&&(d.stage!=='lost'||data.supervisor)){
    const pay=el('details',undefined,'task');pay.append(el('summary','Зафиксировать оплату / возврат'));
    const amount=field(pay,data.supervisor?'Сумма, ₽ (возврат со знаком минус)':'Получено, ₽','number');amount.step=1;
    if(!data.supervisor)amount.min=1;
    const note=field(pay,'Комментарий или номер подтверждения');note.maxLength=240;
    actionButton(pay,'Записать вручную',()=>{const n=integer(amount);if(!Number.isSafeInteger(n)||!n||!note.value.trim()){status.textContent='Укажите сумму и подтверждение.';return;}if(!window.confirm('Записать '+money(n)+' в ручной учёт?'))return;run(async()=>{await call('payment',{id:d.id,version:d.version,amount_rub:n,note:note.value});await load();});});
    card.append(pay);
  }
  const add=el('details',undefined,'task');add.append(el('summary','Новая сделка этого клиента'));
  const dir=el('select');for(const v of ['tours','consultations','books','yoga']){const o=el('option',labels[v]);o.value=v;dir.append(o);}
  add.append(dir);const container=el('div');add.append(container);let product;
  const refreshProducts=()=>{container.replaceChildren();product=productSelect(container,dir.value);};dir.addEventListener('change',refreshProducts);refreshProducts();
  actionButton(add,'Создать сделку',()=>run(async()=>{await call('deal_create',{client_id:d.client_id,direction:dir.value,product_id:product.value?Number(product.value):null});await load();}));
  card.append(add);
}
function renderCatalog(data){
  catalog.replaceChildren();
  const panel=el('details',undefined,'deal');panel.open=true;panel.append(el('summary','Каталог и быстрые ответы'));
  const template=el('select');template.setAttribute('aria-label','Шаблон ответа');
  for(const [i,t] of catalogData.templates.entries()){const o=el('option',t.name);o.value=String(i);template.append(o);}
  const draft=el('textarea');draft.setAttribute('aria-label','Текст ответа');draft.value=catalogData.templates[0]?.text||'';
  template.addEventListener('change',()=>{draft.value=catalogData.templates[Number(template.value)]?.text||'';});
  panel.append(template,draft);
  actionButton(panel,'Копировать ответ',async()=>{try{await navigator.clipboard.writeText(draft.value);status.textContent='Скопировано.';}catch{draft.focus();draft.select();status.textContent='Скопируйте выделенный текст.';}});
  panel.append(el('h3','Услуги и продукты'));
  for(const item of catalogData.products){
    const row=el('div',undefined,'task');row.append(el('p',item.name+' · '+money(item.price_rub)+' · '+labels[item.direction]+(item.active?'':' · архив')));
    if(data.supervisor){
      const name=field(row,'Название','text',item.name),price=field(row,'Цена, ₽','number',item.price_rub);price.min=0;price.step=1;
      actionButton(row,'Сохранить',()=>run(async()=>{await call('product_save',{id:item.id,version:item.version,direction:item.direction,name:name.value,price_rub:integer(price),active:item.active});await load();}));
      actionButton(row,item.active?'В архив':'Восстановить',()=>run(async()=>{await call('product_save',{id:item.id,version:item.version,direction:item.direction,name:item.name,price_rub:item.price_rub,active:!item.active});await load();}));
    }
    panel.append(row);
  }
  if(data.supervisor){
    const row=el('div',undefined,'task');row.append(el('p','Новый продукт'));
    const dir=el('select');for(const v of ['tours','consultations','books','yoga']){const o=el('option',labels[v]);o.value=v;dir.append(o);}row.append(dir);
    const name=field(row,'Название'),price=field(row,'Цена, ₽','number');price.min=0;price.step=1;
    actionButton(row,'Добавить',()=>run(async()=>{await call('product_save',{direction:dir.value,name:name.value,price_rub:integer(price),active:true});await load();}));panel.append(row);
  }
  catalog.append(panel);
}
function openClient(uid){show('contacts',{client:uid});}
function renderDirectory(data){
  const page=document.getElementById('contact-list');page.replaceChildren();
  const panel=el('details',undefined,'panel');panel.open=true;panel.append(el('summary','Клиенты бота · '+data.total));
  const search=field(panel,'Поиск клиента','search',clientSearch);
  actionButton(panel,'Найти клиента',()=>{clientSearch=search.value;clientOffset=0;run(load);});
  for(const d of data.items)miniRow(panel,d,(d.username?'@'+d.username+' · ':'')+'Сделок: '+d.deal_count+(d.contact_blocked?' · Не связываться':''),()=>openClient(d.client_id));
  if(!data.items.length)panel.append(el('p','Клиенты не найдены.','empty'));
  if(data.offset>0)actionButton(panel,'Предыдущие клиенты',()=>{clientOffset=Math.max(0,data.offset-data.limit);run(load);});
  if(data.offset+data.items.length<data.total)actionButton(panel,'Следующие клиенты',()=>{clientOffset=data.offset+data.limit;run(load);});
  page.append(panel);
}
function renderClientProfile(d){
  clientProfile.replaceChildren();clientProfile.hidden=false;
  actionButton(clientProfile,'Назад к контактам',()=>show('contacts'));
  const panel=el('article',undefined,'panel');panel.append(el('h2',d.name),el('p',(d.username?'@'+d.username+' · ':'')+'#'+d.client_id,'sub'));
  panel.append(el('p','Источник: '+(d.source||'Не указан'),'sub'),el('p','Ответственный: '+(d.owner_id?'#'+d.owner_id:'не назначен'),'sub'));
  if(d.contact_blocked)panel.append(el('p','Не связываться · отказ клиента','due'));
  if(d.waiting_since)panel.append(el('p','Ждёт ответа с '+d.waiting_since+' UTC','due'));
  if(d.topic_url&&/^https:\/\/t\.me\/c\/[0-9]+\/[0-9]+$/.test(d.topic_url))actionButton(panel,'Открыть переписку',()=>{if(!stale)app.openTelegramLink(d.topic_url);});
  if(d.prospect)panel.append(el('p','Первое касание: '+d.prospect.source+' · '+({unknown:'согласие не подтверждено',granted:'согласие есть',declined:'отказ'}[d.prospect.permission]),'sub'));
  clientProfile.append(panel);
  const deals=el('section',undefined,'panel');deals.append(el('h2','Сделки · '+d.deal_total),el('p','Всего учтено оплат: '+money(d.paid_total_rub),'sub'));
  for(const item of d.deals){
    const row=el('article',undefined,'task');row.append(el('p',(item.product_name||labels[item.direction])+' · '+labels[item.stage]),el('p',item.price_rub===null?'Стоимость не указана':'Стоимость '+money(item.price_rub)+' · внесено '+money(item.paid_rub),'sub'));
    if(item.next_action)row.append(el('p',item.next_action+' · '+item.due_date,'sub'));
    actionButton(row,'Открыть сделку #'+item.id,()=>openDeal(item));deals.append(row);
  }
  if(d.deal_offset>0)actionButton(deals,'Предыдущие сделки',()=>{clientDealOffset=Math.max(0,d.deal_offset-d.deal_limit);run(load);});
  if(d.deal_offset+d.deals.length<d.deal_total)actionButton(deals,'Следующие сделки',()=>{clientDealOffset=d.deal_offset+d.deal_limit;run(load);});
  clientProfile.append(deals);
  const notes=el('section',undefined,'panel');notes.append(el('h2','Заметки и история'));
  const note=el('textarea');note.maxLength=1000;note.setAttribute('aria-label','Заметка о клиенте');note.placeholder='Важная информация для сопровождения';
  note.dataset.recovery='Заметка клиента #'+d.client_id;note.dataset.deal='client-'+d.client_id;note.dataset.original='';
  notes.append(note);actionButton(notes,'Добавить заметку',()=>{if(!note.value.trim()){status.textContent='Введите заметку.';return;}run(async()=>{await call('client_note',{client_id:d.client_id,profile_version:d.profile_version,note:note.value});clientHistoryOffset=0;await load();});});
  const names={note:'Заметка',correction:'Исправление закрытия',stage:'Стадия',task:'Задача',terms:'Условия',payment:'Оплата / возврат',classification:'Направление',followup:'Черновик',owner:'Ответственный',restriction:'Ограничение контакта',prospect:'Первое касание',invitation:'Приглашение',message:'Событие переписки',reply_review:'Проверка обращения'};
  for(const e of d.history.items){
    const row=el('article',undefined,'task');row.append(el('p',(names[e.kind]||e.kind)+(e.deal_id?' · сделка #'+e.deal_id:'')),el('p',e.created_at+' UTC'+(e.actor_id?' · #'+e.actor_id:''),'sub'));
    const value=e.kind==='stage'?(labels[e.detail]||e.detail):e.kind==='classification'?(labels[e.detail]||e.detail):e.detail;
    row.append(el('p',[value,e.extra].filter(x=>x!==null&&x!==undefined&&x!=='').join(' · '),'sub'));notes.append(row);
  }
  if(!d.history.items.length)notes.append(el('p','История пока пуста.','empty'));
  if(d.history.offset>0)actionButton(notes,'Предыдущие события',()=>{clientHistoryOffset=Math.max(0,d.history.offset-d.history.limit);run(load);});
  if(d.history.has_more)actionButton(notes,'Следующие события',()=>{clientHistoryOffset=d.history.offset+d.history.limit;run(load);});
  notes.append(el('p','Полные сообщения остаются в Telegram. Здесь отображается журнал операций.','sub'));clientProfile.append(notes);
}
function renderProspects(data){
  prospectPage.replaceChildren();prospectPage.hidden=false;
  const panel=el('details',undefined,'panel');panel.open=true;panel.append(el('summary','Потенциальные клиенты · '+data.total));
  panel.append(el('p','Закрытый пилот: только разрешённые ID. Согласие и результаты общения фиксируются вручную.','sub'));
  const search=field(panel,'Поиск контакта','search',prospectSearch);
  actionButton(panel,'Найти',()=>{prospectSearch=search.value;prospectOffset=0;run(load);});
  const form=el('details',undefined,'task');form.append(el('summary','Добавить контакт'));
  const name=field(form,'Имя'),target=field(form,'Telegram ID тестера'),source=field(form,'Источник / прошлый тур');
  target.inputMode='numeric';name.maxLength=120;source.maxLength=100;
  const dir=el('select');dir.setAttribute('aria-label','Направление контакта');
  for(const key of ['tours','consultations','books','yoga','general']){const o=el('option',labels[key]);o.value=key;dir.append(o);}form.append(dir);
  actionButton(form,'Сохранить контакт',()=>{const id=Number(target.value);if(!Number.isSafeInteger(id)||id<=0||!name.value.trim()||!source.value.trim()){status.textContent='Укажите имя, ID и источник.';return;}run(async()=>{await call('prospect_create',{target_id:id,name:name.value,source:source.value,direction:dir.value});prospectSearch='';prospectOffset=0;await load();});});
  panel.append(form);
  const eventLabels={created:'Создан',permission_granted:'Согласие',contacted:'Связались',no_reply:'Нет ответа',interested:'Есть интерес',question:'Есть вопрос',declined:'Отказ',note:'Заметка'};
  for(const d of data.items){
    const row=el('details',undefined,'task');row.append(el('summary',d.name+' · '+({unknown:'Согласие не подтверждено',granted:'Согласие есть',declined:'Не связываться'}[d.permission])));
    row.append(el('p','#'+d.target_id+' · '+d.source+' · '+labels[d.direction],'sub'));
    if(d.invitation_state)row.append(el('p','Приглашение: '+({prepared:'подготовлено',sent:'отправлено вручную',joined:'перешёл в бот',declined:'отказ'}[d.invitation_state]),'sub'));
    if(d.profile_exists)actionButton(row,'Карточка клиента',()=>openClient(d.target_id));
    const kind=el('select');kind.setAttribute('aria-label','Результат контакта '+d.target_id);
    const allowed=d.permission==='declined'?['note']:d.permission==='granted'?['contacted','no_reply','interested','question','declined','note']:['permission_granted','declined','note'];
    for(const k of allowed){const o=el('option',eventLabels[k]);o.value=k;kind.append(o);}
    const note=el('textarea');note.maxLength=500;note.placeholder='Основание согласия или результат общения';note.setAttribute('aria-label','Заметка контакта '+d.target_id);
    row.append(kind,note);
    actionButton(row,'Записать результат',()=>{if(!note.value.trim()){status.textContent='Укажите основание или результат.';return;}if(kind.value==='declined'&&!window.confirm('Зафиксировать отказ от дальнейших контактов?'))return;run(async()=>{await call('prospect_event',{target_id:d.target_id,version:d.version,kind:kind.value,note:note.value});await load();});});
    if(d.permission==='granted'&&!d.invitation_state)actionButton(row,'Подготовить ссылку в бот',()=>run(async()=>{await call('prospect_invite',{target_id:d.target_id,version:d.version});await load();}));
    if(d.history.length){const history=el('details');history.append(el('summary','Последние записи'));for(const e of d.history)history.append(el('p',(eventLabels[e.kind]||e.kind)+' · '+e.created_at+' UTC: '+e.note,'sub'));row.append(history);}
    panel.append(row);
  }
  if(!data.items.length)panel.append(el('p','Контактов пока нет.','empty'));
  if(data.offset>0)actionButton(panel,'Предыдущие',()=>{prospectOffset=Math.max(0,data.offset-data.limit);run(load);});
  if(data.offset+data.items.length<data.total)actionButton(panel,'Следующие',()=>{prospectOffset=data.offset+data.limit;run(load);});
  prospectPage.append(panel);
}
function renderAudience(data){
  audiencePanel.replaceChildren();audiencePanel.hidden=false;
  const panel=el('details',undefined,'panel');panel.open=true;panel.append(el('summary','Аудитория · '+data.total));
  panel.append(el('p','Закрытый тестовый каталог. Источник, участие и разрешение на коммуникацию учитываются раздельно. Отправка сообщений недоступна.','sub'));
  const filters=el('div',undefined,'audience-filters');
  const q=field(filters,'Поиск в аудитории','search',audienceFilter.search);q.maxLength=120;
  function filter(title,options,value){
    const l=el('label',title),select=el('select');const all=el('option','Все');all.value='';select.append(all);
    for(const item of options){const o=el('option',item.label);o.value=item.id;select.append(o);}
    select.value=value||'';l.append(select);filters.append(l);return select;
  }
  const sources=filter('Источник аудитории',data.sources,audienceFilter.source);
  const tours=filter('Подтверждённый тур',data.tours,audienceFilter.tour);
  const consentLabels={unknown:'Не получено',granted:'Подтверждено',revoked:'Отозвано',blocked:'Контакт прекращён'};
  const consent=filter('Согласие на маркетинг',Object.entries(consentLabels).map(([id,label])=>({id,label})),audienceFilter.consent);
  panel.append(filters);
  const actions=el('div',undefined,'actions');panel.append(actions);
  actionButton(actions,'Найти в аудитории',()=>{audienceFilter={search:q.value,source:sources.value||null,tour:tours.value||null,consent:consent.value||null,offset:0};run(load);});
  actionButton(actions,'Сбросить аудиторию',()=>{audienceFilter={search:'',source:null,tour:null,consent:null,offset:0};run(load);});
  for(const d of data.items){
    const card=el('details',undefined,'audience-entry');
    card.append(el('summary',d.name+' · #'+d.target_id));
    const mark=el('span',consentLabels[d.consent]||'Не определено','audience-state');mark.dataset.consent=d.consent;card.append(mark);
    card.append(el('p','Первичный источник: '+(d.legacy_source||'Не указан'),'sub'));
    card.append(el('p','Источники: '+(d.sources.map(x=>x.label).join(', ')||'Не указаны'),'sub'));
    card.append(el('p','Подтверждённые туры: '+(d.tours.map(x=>x.label).join(', ')||'Нет подтверждения'),'sub'));
    card.append(el('p','Разрешение на контакт: '+({unknown:'Не получено',granted:'Подтверждено',declined:'Отказ'}[d.legacy_permission]||'Не определено'),'sub'));
    card.append(el('p',d.eligible_for_review?'Допустима только дальнейшая проверка; отправка запрещена.':'Рекламная отправка запрещена.','sub'));
    const evidenceForm=el('details',undefined,'task');evidenceForm.append(el('summary','Участие и согласия'));
    evidenceForm.append(el('p','Только тестовые основания. Фиксация участия не даёт разрешения на рекламу.','sub'));
    if(d.consent!=='blocked'&&data.tours.length){
      const available=data.tours.filter(t=>!d.tours.some(x=>x.id===t.id)&&!(d.retracted_tour_ids||[]).includes(t.id));
      if(available.length){
        const tourLabel=el('label','Тур для подтверждения #'+d.target_id),tourSelect=el('select');tourSelect.setAttribute('aria-label','Тур для подтверждения #'+d.target_id);
        for(const t of available){const option=el('option',t.label);option.value=t.id;tourSelect.append(option);}
        tourLabel.append(tourSelect);evidenceForm.append(tourLabel);
        const ref=field(evidenceForm,'Основание участия #'+d.target_id);ref.maxLength=80;
        const verify=el('label','Основание участия проверено'),checked=el('input');checked.type='checkbox';checked.setAttribute('aria-label','Проверено участие #'+d.target_id);verify.prepend(checked);evidenceForm.append(verify);
        actionButton(evidenceForm,'Подтвердить участие #'+d.target_id,()=>{
          if(!checked.checked||!ref.value.trim()){status.textContent='Укажите и подтвердите тестовое основание.';return;}
          if(!window.confirm('Зафиксировать подтверждённое участие в туре?'))return;
          run(async()=>{await call('audience_participation_confirm',{target_id:d.target_id,tour_id:tourSelect.value,evidence_ref:ref.value,verified:true});await load();});
        });
      }
    }
    if(d.tours.length){
      const correction=el('details',undefined,'task');correction.append(el('summary','Исправить ошибочное участие'));
      const label=el('label','Тур для отмены #'+d.target_id),select=el('select');select.setAttribute('aria-label','Тур для отмены #'+d.target_id);
      for(const t of d.tours){const o=el('option',t.label);o.value=t.id;select.append(o);}
      label.append(select);correction.append(label);
      const ref=field(correction,'Основание исправления #'+d.target_id);ref.maxLength=80;
      actionButton(correction,'Отменить подтверждение #'+d.target_id,()=>{
        if(!ref.value.trim()){status.textContent='Укажите тестовое основание исправления.';return;}
        if(!window.confirm('Подтвердить исправление? Участие исключается из каталога, запись остаётся в журнале.'))return;
        run(async()=>{await call('audience_participation_retract',{target_id:d.target_id,tour_id:select.value,evidence_ref:ref.value,verified:true});await load();});
      });evidenceForm.append(correction);
    }
    if((d.retracted_tour_ids||[]).length)evidenceForm.append(el('p','Отменённых подтверждений: '+d.retracted_tour_ids.length,'sub'));
    if(Number.isInteger(d.consent_version)&&d.consent_decision!=='revoked'){
      const consentLabel=el('label','Действие с согласием #'+d.target_id),decision=el('select');decision.setAttribute('aria-label','Действие с согласием #'+d.target_id);
      for(const [id,title] of (d.consent_decision==='unknown'&&d.consent!=='blocked'?[['granted','Записать явное согласие'],['revoked','Зафиксировать отказ']]:[['revoked','Зафиксировать отзыв / отказ']])){
        const o=el('option',title);o.value=id;decision.append(o);
      }
      consentLabel.append(decision);evidenceForm.append(consentLabel);
      const ref=field(evidenceForm,'Основание согласия #'+d.target_id);ref.maxLength=80;
      const verify=el('label','Основание согласия проверено'),checked=el('input');checked.type='checkbox';checked.setAttribute('aria-label','Проверено согласие #'+d.target_id);verify.prepend(checked);evidenceForm.append(verify);
      actionButton(evidenceForm,'Зафиксировать согласие #'+d.target_id,()=>{
        if(!checked.checked||!ref.value.trim()){status.textContent='Укажите и подтвердите тестовое основание.';return;}
        if(!window.confirm(decision.value==='revoked'?'Зафиксировать окончательный отказ от маркетинга в пилоте?':'Зафиксировать отдельное согласие на маркетинг туров?'))return;
        run(async()=>{await call('audience_consent_record',{target_id:d.target_id,purpose:'tour_marketing',decision:decision.value,version:d.consent_version,evidence_ref:ref.value,verified:true});await load();});
      });
    }else if(d.consent_decision==='revoked')evidenceForm.append(el('p','Отзыв согласия окончателен в закрытом пилоте.','sub'));
    card.append(evidenceForm);
    const lifecycle=el('details',undefined,'task');lifecycle.append(el('summary','Проверка связанных данных'));
    lifecycle.append(el('p','Диагностика перед исправлением или удалением. Не удаляет записи. Внешние копии и резервные архивы требуют отдельной проверки.','sub'));
    const inventoryResult=el('div');
    actionButton(lifecycle,'Проверить связанные данные #'+d.target_id,()=>run(async()=>{
      const report=await call('audience_lifecycle_inventory',{target_id:d.target_id});
      inventoryResult.replaceChildren();
      inventoryResult.append(el('p','Обнаруженные связи в базе. Это неполный инвентаризационный отчёт.','sub'));
      const groups={prospects:'Контакты',prospect_events:'История контакта',audience_attribution:'Источники',audience_onboarding_evidence:'Основания импорта',audience_participation:'Участие',audience_consent_events:'Согласия',deals:'Сделки',payment_entries:'Платежи',client_notes:'Заметки',outbox:'Связанные отправки',shared_batches:'Пакеты импорта'};
      for(const [key,label] of Object.entries(groups))inventoryResult.append(el('p',label+': '+(report.counts[key]??0)));
      const more=el('details');more.append(el('summary','Технические связи'));
      for(const [key,value] of Object.entries(report.counts))if(!Object.hasOwn(groups,key)&&value>0)more.append(el('p',key+': '+value,'sub'));
      inventoryResult.append(more,el('p','Удаление не разрешено. Требуется отдельное решение по хранению и внешним копиям.','sub'));
    }));
    lifecycle.append(inventoryResult);card.append(lifecycle);
    if(d.linked_to_crm)actionButton(card,'Открыть профиль #'+d.target_id,()=>openClient(d.target_id));
    else card.append(el('p','Нет профиля в CRM','sub'));
    panel.append(card);
  }
  if(!data.items.length)panel.append(el('p','Контакты не найдены.','empty'));
  const pager=el('div',undefined,'actions');panel.append(pager);
  if(data.offset>0)actionButton(pager,'Предыдущие контакты аудитории',()=>{audienceFilter.offset=Math.max(0,data.offset-data.limit);run(load);});
  if(data.offset+data.items.length<data.total)actionButton(pager,'Следующие контакты аудитории',()=>{audienceFilter.offset=data.offset+data.limit;run(load);});
  const reg=el('details',undefined,'task');reg.append(el('summary','Зарегистрировать источник'));
  const sourceId=field(reg,'Код источника'),sourceLabel=field(reg,'Название источника');sourceId.maxLength=48;sourceLabel.maxLength=100;
  actionButton(reg,'Сохранить источник',()=>run(async()=>{await call('audience_source_register',{source_id:sourceId.value,label:sourceLabel.value});await load();}));panel.append(reg);
  const tourReg=el('details',undefined,'task');tourReg.append(el('summary','Зарегистрировать тур'));
  const tourId=field(tourReg,'Код тура'),tourLabel=field(tourReg,'Название тура');tourId.maxLength=48;tourLabel.maxLength=100;
  actionButton(tourReg,'Сохранить тур',()=>run(async()=>{await call('audience_tour_register',{tour_id:tourId.value,label:tourLabel.value});await load();}));panel.append(tourReg);
  const imp=el('details',undefined,'task');imp.append(el('summary','Импорт аудитории · CSV'));
  imp.append(el('p','Только синтетические записи с разрешёнными тестовыми ID. Предпросмотр ничего не записывает.','sub'));
  const mode=el('select');mode.setAttribute('aria-label','Режим импорта аудитории');
  for(const [id,title] of [['existing','Привязать источники существующих контактов'],['new','Зарегистрировать новые контакты']]){const o=el('option',title);o.value=id;mode.append(o);}
  imp.append(mode);
  const hint=el('p','','sub');imp.append(hint);
  const csv=el('textarea');csv.setAttribute('aria-label','CSV аудитории');csv.maxLength=32000;imp.append(csv);
  const result=el('div');let prepared=null;
  function invalidate(){prepared=null;result.replaceChildren();hint.textContent=mode.value==='existing'?'Заголовок: target_id,source_id':'Заголовок: target_id,name,source_id,direction,evidence_ref';csv.placeholder=mode.value==='existing'?'target_id,source_id':'target_id,name,source_id,direction,evidence_ref';}
  invalidate();mode.addEventListener('change',invalidate);csv.addEventListener('input',invalidate);
  actionButton(imp,'Проверить CSV',()=>run(async()=>{
    invalidate();const raw=csv.value;const chosen=mode.value;
    const p=await call('audience_preview',{mode:chosen,csv:raw});
    if(typeof p.fingerprint!=='string')throw Error('Предпросмотр не подтверждён.');
    const random=new Uint8Array(16);crypto.getRandomValues(random);
    const batch='ui_'+Array.from(random,n=>n.toString(16).padStart(2,'0')).join('');
    prepared={mode:chosen,csv:raw,fingerprint:p.fingerprint,batch_id:batch};
    result.append(el('p','Предпросмотр получен. Проверьте количество записей.','sub'));
    for(const [key,title] of [['rows','Строк'],['new','Новых связей'],['existing','Уже существует']]){
      if(typeof p[key]==='number')result.append(el('p',title+': '+p[key]));
    }
    const commit=actionButton(result,'Подтвердить импорт',()=>{
      if(!prepared||prepared.csv!==csv.value||prepared.mode!==mode.value)return;
      if(!window.confirm('Сохранить проверенный тестовый пакет?'))return;
      const request=prepared;run(async()=>{await call('audience_apply',request);prepared=null;audienceFilter.offset=0;await load();});
    });commit.className='primary';
  }));
  imp.append(result);panel.append(imp);audiencePanel.append(panel);
}

async function renderInvites(){
  const data=await call('invitations');
  firstTouch.replaceChildren();
  const panel=el('details',undefined,'deal');
  panel.open=true;panel.append(el('summary','Первые касания · '+data.counts.joined+' перешли в бот'));
  panel.append(el('p','Только согласившиеся тестовые аккаунты. Отправка вручную из личного Telegram.','sub'));
  panel.append(el('p','Подготовлено: '+data.counts.prepared+' · Отмечено отправленными: '+data.counts.sent_recorded+' · Отказ: '+data.counts.declined,'sub'));
  if(!data.restricted){const intro=el('textarea');intro.readOnly=true;intro.value=data.intro;intro.setAttribute('aria-label','Текст знакомства');panel.append(intro);}else panel.append(el('p','В пилоте текст приглашения доступен только после проверки согласия конкретного контакта.','sub'));
  const target=el('input');target.inputMode='numeric';target.placeholder='Telegram ID тестера';target.setAttribute('aria-label','Telegram ID тестера');
  const source=el('input');source.placeholder='Источник, например TEST: старый тур';source.maxLength=100;source.setAttribute('aria-label','Источник');
  const dir=el('select');dir.setAttribute('aria-label','Направление приглашения');
  for(const key of (data.restricted?['tours']:['general','tours','consultations','books','yoga'])){const o=el('option',labels[key]);o.value=key;dir.append(o);}
  const consent=el('input');consent.type='checkbox';const consentLabel=el('label','Тестер согласился на приглашение ');consentLabel.append(consent);
  const create=el('button','Подготовить приглашение');create.type='button';
  create.addEventListener('click',()=>{const id=Number(target.value);if(!Number.isSafeInteger(id)||id<=0||!source.value.trim()||!consent.checked){status.textContent='Укажите ID, источник и подтвердите согласие тестера.';return;}run(async()=>{await call('invite_prepare',{target_id:id,source:source.value,direction:dir.value,permission:true});await load();});});
  panel.append(target,source,dir,consentLabel,create);
  for(const d of data.invitations){
    const row=el('article',undefined,'task');
    const names={prepared:'Подготовлено',sent:'Отправлено вручную',joined:'Перешёл в бот',declined:'Отказ'};
    row.append(el('p','#'+d.target_id+' · '+names[d.state]),el('p',d.source+' · '+labels[d.direction],'sub'));
    if(d.draft||d.copy_available){
      if(d.draft&&!data.restricted){const draft=el('textarea');draft.readOnly=true;draft.value=d.draft;draft.setAttribute('aria-label','Приглашение для копирования');row.append(draft);}
      actionButton(row,'Копировать',async()=>{
        if(busy||stale||expired)return;
        let fresh=null;
        await run(async()=>{fresh=await call('invite_copy',{id:d.id,version:d.version});});
        if(!fresh?.draft||stale||expired)return;
        try{await navigator.clipboard.writeText(fresh.draft);status.textContent='Скопировано.';}
        catch{const draft=el('textarea');draft.readOnly=true;draft.value=fresh.draft;draft.setAttribute('aria-label','Проверенное приглашение');row.append(draft);draft.focus();draft.select();status.textContent='Скопируйте выделенный текст.';}
      });
      for(const [state,title] of [['sent','Отметить отправку'],['declined','Отказ']]){
        if(state==='sent'&&d.state!=='prepared')continue;
        const btn=el('button',title);btn.type='button';btn.addEventListener('click',()=>run(async()=>{await call('invite_mark',{id:d.id,version:d.version,state});await load();}));row.append(btn);
      }
    }
    panel.append(row);
  }
  firstTouch.append(panel);
}
function containsInviteCode(text){try{return /i_[A-Za-z0-9_-]{24}/.test(decodeURIComponent(text));}catch{return /i_[A-Za-z0-9_-]{24}/.test(text);}}
function renderTemplateEditor(parent,items){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Редактор шаблонов'));
  panel.append(el('p','Общие шаблоны для сотрудников. Изменения не отправляют сообщений клиентам.','sub'));
  function form(item){
    const row=el('details',undefined,'task');row.append(el('summary',item?item.name+(item.active?'':' · архив'):'Новый шаблон'));
    const name=field(row,'Название шаблона','text',item?.name||'');name.maxLength=100;
    const body=el('textarea');body.maxLength=3000;body.value=item?.text||'';body.setAttribute('aria-label','Текст шаблона');row.append(body);
    function save(active){
      if(!name.value.trim()||!body.value.trim()){status.textContent='Введите название и текст шаблона.';return;}
      if(containsInviteCode(name.value+' '+body.value)){status.textContent='Персональные ссылки нельзя сохранять в общих шаблонах.';return;}
      run(async()=>{await call('template_save',{id:item?.id??null,version:item?.version??null,name:name.value,text:body.value,active});await load();});
    }
    actionButton(row,item?'Сохранить шаблон':'Добавить шаблон',()=>save(item?.active??true));
    if(item)actionButton(row,item.active?'Архивировать шаблон':'Восстановить шаблон',()=>{if(window.confirm('Изменить доступность шаблона?'))save(!item.active);});
    panel.append(row);
  }
  form(null);for(const item of items)form(item);
  parent.append(panel);
}
function renderScenarioAnalytics(parent){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Аналитика сценариев'));
  const content=el('div');panel.append(content);parent.append(panel);
  const stateName=x=>scenarioStates[x]||x;
  async function fetchReport(version=null){
    const r=await call('scenario_analytics',{version});content.replaceChildren();
    content.append(el('p','Кизинка · за всё время · только разрешённые тестовые сделки. Числа отражают учёт CRM, а не подтверждённые системой платежи или доставку.','sub'));
    const filter=el('select');filter.setAttribute('aria-label','Версия для аналитики');
    const all=el('option','Все версии');all.value='';filter.append(all);
    for(const v of r.versions){const o=el('option','Версия '+v);o.value=String(v);filter.append(o);}
    filter.value=version===null?'':String(version);filter.addEventListener('change',()=>run(()=>fetchReport(filter.value?Number(filter.value):null)));content.append(filter);
    actionButton(content,'Обновить аналитику',()=>run(()=>fetchReport(version)));
    const grid=el('div',undefined,'metrics');
    for(const [name,value] of [['Сделок со сценарием',r.instances],['Решений с черновиком',r.draft],['Решений на проверку',r.review],['Контакт прекращён',r.effective_stopped],['Без решений '+r.idle_days+' дн.',r.idle],['Успешные сделки',r.won],['Закрыты без продажи',r.lost],['Учтено оплат минус возвраты',money(r.paid_rub)]]){
      const metric=el('div',undefined,'metric');metric.append(el('span',name),el('b',String(value)));grid.append(metric);
    }
    content.append(grid,el('p','Решения с черновиком не означают отправку. Просмотры рекомендаций и доставка не учитываются. Успех сделки определяется текущим статусом CRM.','sub'));
    if(!r.instances){content.append(el('p','Пока нет подключённых сделок.','empty'));return;}
    const states=el('details');states.open=true;states.append(el('summary','Состояния и остановки'));
    for(const x of r.states){
      const row=el('div',undefined,'task');
      row.append(el('p','v'+x.version+' · '+stateName(x.state)),el('p','Сейчас: '+x.current+' · посещали по журналу: '+x.reached+' · без решений: '+x.idle,'sub'));states.append(row);
    }
    states.append(el('p','Состояния могут посещаться повторно. Это не линейная воронка; внешний отказ может быть виден в текущем состоянии без перехода в журнале.','sub'));content.append(states);
    const edges=el('details');edges.append(el('summary','Переходы между состояниями'));
    for(const x of r.edges){const pct=x.source_reached?Math.round(100*x.distinct_deals/x.source_reached):0;edges.append(el('p','v'+x.version+' · '+stateName(x.source)+' → '+stateName(x.target)),el('p',x.distinct_deals+' / '+x.source_reached+' сделок ('+pct+'%) · решений: '+x.decisions,'sub'));}
    if(!r.edges.length)edges.append(el('p','Нет зафиксированных переходов.','sub'));
    edges.append(el('p','Доля уникальных сделок, прошедших переход, среди посетивших исходное состояние. Доли разных веток могут суммарно превышать 100%.','sub'));content.append(edges);
    const reviews=el('details');reviews.append(el('summary','Причины проверки менеджером'));
    for(const [reason,n] of Object.entries(r.review_reasons))reviews.append(el('p',(scenarioReasons[reason]||reason)+' · '+n,'sub'));
    if(!Object.keys(r.review_reasons).length)reviews.append(el('p','Нет зафиксированных решений на проверку.','sub'));content.append(reviews);
    const versions=el('details');versions.append(el('summary','Сравнение версий'));
    for(const v of r.by_version){const row=el('div',undefined,'task');row.append(el('p','Версия '+v.version+' · '+v.instances+' сделок'),el('p','Успешно: '+v.won+' · без продажи: '+v.lost+' · открыто: '+v.open,'sub'),el('p','Черновики: '+v.draft+' · проверки: '+v.review+' · оплаты: '+money(v.paid_rub),'sub'));versions.append(row);}
    versions.append(el('p','Сравнение описательное: группы отличаются по составу и длительности наблюдения. Это не доказательство эффективности версии.','sub'));content.append(versions);
  }
  panel.addEventListener('toggle',()=>{if(panel.open&&!content.childElementCount&&!busy&&!stale&&!expired)run(()=>fetchReport());});
}
function renderGraphEditor(parent){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Конструктор сценариев'));
  const body=el('div');panel.append(body);parent.append(panel);
  const stateName=x=>scenarioStates[x]||x;
  const eventName=x=>scenarioEvents[x]||x;
  async function fetchEditor(){
    const data=await call('scenario_graph_editor');body.replaceChildren();
    body.append(el('p','Кизинка · публикация влияет только на новые подключения. Отказ, согласие и запрет отправки заданы системой и не редактируются.','sub'));
    if(!data.current){actionButton(body,'Создать базовый граф',()=>run(async()=>{await call('scenario_seed');await fetchEditor();}));return;}
    const current=data.current;
    const versions=el('details');versions.append(el('summary','Версии сценария'));
    for(const v of data.versions)versions.append(el('p','v'+v.version+' · '+(v.status==='published'?'Опубликовано':'Черновик')+' · '+v.digest.slice(0,8),'sub'));
    body.append(versions);
    if(current.status==='published'){
      body.append(el('p','Опубликована версия '+current.version,'due'));
      actionButton(body,'Создать следующую версию',()=>run(async()=>{
        const spec=JSON.parse(JSON.stringify(current.spec));spec.version++;
        await call('scenario_graph_save',{spec,revision:null});await fetchEditor();
      }));return;
    }
    const spec=JSON.parse(JSON.stringify(current.spec));let revision=current.revision,hash=current.digest,dirty=false,simulated=null,simulationInput=null;
    const notice=el('p','Черновик v'+spec.version,'due'),editor=el('div'),trace=el('div');
    body.append(notice,editor);
    const publish=actionButton(body,'Опубликовать версию',()=>{
      if(dirty||simulated!==hash){status.textContent='Сохраните и проверьте черновик симуляцией.';return;}
      if(!window.confirm('Опубликовать новую версию только для новых сделок?'))return;
      run(async()=>{await call('scenario_graph_publish',{version:spec.version,revision,digest:hash,simulation:simulationInput});await fetchEditor();});
    });
    function updateGate(){publish.dataset.closed=String(dirty||simulated!==hash);publish.disabled=busy||dirty||simulated!==hash;notice.textContent='Черновик v'+spec.version+(dirty?' · несохранённые изменения':' · сохранён');}
    function changed(){dirty=true;simulated=null;trace.replaceChildren();updateGate();}
    function selectOf(parent,label,values,value,labeler){
      const s=el('select');s.setAttribute('aria-label',label);
      for(const x of values){const o=el('option',labeler(x));o.value=x;s.append(o);}s.value=value;parent.append(s);return s;
    }
    let selected=spec.initial;
    function draw(){
      editor.replaceChildren();
      const names=spec.states.filter(x=>x!=='stopped');
      if(!names.includes(selected))selected=spec.initial;
      editor.append(el('h3','Состояния'));
      const init=selectOf(editor,'Начальное состояние',names,spec.initial,stateName);
      init.addEventListener('change',()=>{spec.initial=init.value;changed();});
      const add=el('input');add.placeholder='Код нового состояния (латиница)';add.maxLength=64;add.setAttribute('aria-label','Код нового состояния');editor.append(add);
      actionButton(editor,'Добавить состояние',()=>{
        const value=add.value.trim();
        if(!/^[a-z][a-z0-9_]{0,63}$/.test(value)||spec.states.includes(value)||spec.states.length>=128){status.textContent='Укажите уникальный код на латинице.';return;}
        spec.states.push(value);selected=value;changed();draw();
      });
      const state=selectOf(editor,'Редактируемое состояние',names,selected,stateName);
      state.addEventListener('change',()=>{selected=state.value;draw();});
      if(selected!==spec.initial)actionButton(editor,'Удалить выбранное состояние',()=>{
        if(!window.confirm('Удалить состояние и все связанные переходы?'))return;
        spec.states=spec.states.filter(x=>x!==selected);spec.edges=spec.edges.filter(x=>x.source!==selected&&x.target!==selected);selected=spec.initial;changed();draw();
      });
      editor.append(el('h3','Переходы · '+stateName(selected)));
      for(const edge of spec.edges.filter(x=>x.source===selected)){
        const row=el('div',undefined,'task');
        const event=selectOf(row,'Событие перехода',data.events,edge.event,eventName);
        const target=selectOf(row,'Следующее состояние',names,edge.target,stateName);
        const template=selectOf(row,'Шаблон перехода',data.templates.map(x=>x.key),edge.template,k=>data.templates.find(x=>x.key===k).name);
        for(const [input,key] of [[event,'event'],[target,'target'],[template,'template']])input.addEventListener('change',()=>{edge[key]=input.value;changed();});
        actionButton(row,'Удалить переход',()=>{spec.edges=spec.edges.filter(x=>x!==edge);changed();draw();});editor.append(row);
      }
      actionButton(editor,'Добавить переход',()=>{
        const free=data.events.find(x=>!spec.edges.some(e=>e.source===selected&&e.event===x));
        if(!free||spec.edges.length>=1024){status.textContent='Все события уже используются или достигнут предел переходов.';return;}
        spec.edges.push({source:selected,event:free,target:selected,template:data.templates[0].key});changed();draw();
      });
    }
    draw();
    const controls=el('div');body.insertBefore(controls,publish);
    actionButton(controls,'Сохранить граф',()=>run(async()=>{
      const saved=await call('scenario_graph_save',{spec,revision});
      revision=saved.revision;hash=saved.digest;dirty=false;simulated=null;trace.replaceChildren();updateGate();
    }));
    const sim=el('details',undefined,'task');sim.append(el('summary','Симуляция без клиентов'));
    const events=[];
    const event=selectOf(sim,'Событие симуляции',data.simulation_events,'begin',eventName);
    const sequence=el('p','События не выбраны','sub');
    actionButton(sim,'Добавить событие',()=>{if(events.length<40)events.push(event.value);sequence.textContent=events.map(eventName).join(' → ');simulated=null;updateGate();});
    actionButton(sim,'Очистить события',()=>{events.length=0;sequence.textContent='События не выбраны';trace.replaceChildren();simulated=null;updateGate();});
    sim.append(sequence);
    const consent=selectOf(sim,'Согласие в симуляции',['granted','unknown','declined'],'granted',x=>({granted:'Согласие есть',unknown:'Не подтверждено',declined:'Отказ'}[x]));
    const flag=(name)=>{const label=el('label',name),input=el('input');input.type='checkbox';label.prepend(input);sim.append(label);input.addEventListener('change',()=>{simulated=null;updateGate();});return input;};
    consent.addEventListener('change',()=>{simulated=null;updateGate();});
    const blocked=flag('Контакт запрещён'),unknown=flag('Отправка не подтверждена'),closed=flag('Сделка закрыта');
    actionButton(sim,'Запустить симуляцию',()=>{
      if(!events.length){status.textContent='Добавьте хотя бы одно событие.';return;}
      run(async()=>{const args={events:[...events],permission:consent.value,blocked:blocked.checked,unresolved:unknown.checked,closed:closed.checked};const r=await call('scenario_graph_simulate',{spec,...args});simulationInput=args;trace.replaceChildren();
        trace.append(el('p','Состояний: '+r.states+' · переходов: '+r.edges,'sub'));
        for(const item of r.trace)trace.append(el('p',stateName(item.source)+' → '+stateName(item.target)+' · '+(scenarioReasons[item.reason]||item.reason),'sub'));
        simulated=r.digest;updateGate();});
    });
    sim.append(trace);controls.append(sim);updateGate();
  }
  panel.addEventListener('toggle',()=>{if(panel.open&&!body.childElementCount&&!busy&&!stale&&!expired)run(fetchEditor);});
}
function renderKizinka(parent,data,supervisor){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Сценарий · Кизинка'));
  panel.append(el('p','Ручной сценарий общения на Вы, без давления. Перед использованием проверьте согласие, актуальные ссылки и условия. Не отправляет сообщения автоматически.','sub'));
  for(const item of data.items){
    const row=el('details',undefined,'task');row.append(el('summary',item.name),el('p',item.guide,'sub'));
    const draft=el('textarea');draft.value=item.text;draft.setAttribute('aria-label',item.name);row.append(draft);
    actionButton(row,'Копировать текст',async()=>{if(draft.value.includes('[актуальная ссылка')||draft.value.includes('[персональная ссылка')){status.textContent='Сначала вставьте проверенную ссылку.';return;}try{await navigator.clipboard.writeText(draft.value);status.textContent='Скопировано. Проверьте согласие перед отправкой.';}catch{draft.focus();draft.select();status.textContent='Скопируйте выделенный текст.';}});
    if(supervisor)actionButton(row,'Добавить в шаблоны',()=>{if(!draft.value.trim()){status.textContent='Введите текст.';return;}if(draft.value.includes('[актуальная ссылка')||draft.value.includes('[персональная ссылка')){status.textContent='Сначала заполните ссылку. Персональные ссылки не сохраняйте в общих шаблонах.';return;}if(item.key==='bot'||containsInviteCode(draft.value)){status.textContent='Персональная ссылка должна оставаться только у конкретного клиента.';return;}run(async()=>{await call('template_save',{name:item.name,text:draft.value,active:true});await load();});});
    panel.append(row);
  }
  parent.append(panel);
}
function renderDiagnostics(parent,d){
  const panel=el('details',undefined,'panel');panel.append(el('summary','Состояние системы'));
  for(const [name,n] of [['Неопределённые операции',d.unknown_updates],['Проблемные темы',d.unknown_topics],['Проблемные карточки',d.unknown_cards],['Ждут ответа',d.waiting],['Неопределённые служебные сводки',d.staff_reminder_unknown],['Восстановлено тем',d.topic_recoveries],['Восстановлено карточек',d.card_recoveries]])
    panel.append(el('p',name+': '+n,'sub'));
  panel.append(el('p','База доступна для чтения. Это не проверка доставки Telegram или доступности хостинга.','sub'));
  panel.append(el('p',d.reminders_enabled?'Сводки разрешены сервером.':'Сводки выключены на сервере.','sub'));
  parent.append(panel);
}
function captureRecovery(){
  for(const x of document.querySelectorAll('[data-recovery]')){
    if(x.value===x.dataset.original)continue;
    const key=x.dataset.deal+':'+x.dataset.recovery;
    const existing=recovered.find(r=>r.key===key);
    const record={key,label:'Сделка #'+x.dataset.deal+' · '+x.dataset.recovery,text:x.value};
    if(existing)Object.assign(existing,record);else recovered.push(record);
  }
  renderRecovery();
}
function renderRecovery(){
  recovery.replaceChildren();recovery.hidden=!recovered.length;
  if(!recovered.length)return;
  recovery.append(el('h2','Несохранённые данные'),el('p','Текст сохранён только в памяти этого окна. Проверьте актуальную сделку перед повторным сохранением. Ничего не отправлено автоматически.','sub'));
  for(const item of recovered){
    const label=el('label',item.label),field=el('textarea');field.readOnly=true;field.value=item.text;label.append(field);recovery.append(label);
  }
  const b=actionButton(recovery,'Удалить временные черновики',()=>{recovered=[];renderRecovery();});b.dataset.safe='true';
}
function clearPrivate(){
  for(const id of ['home','dialogs','contact-list','deals','summary','audience-panel','prospects','client-profile','first-touch','catalog','incidents'])document.getElementById(id).replaceChildren();
  audiencePanel.hidden=true;audienceFilter={search:'',source:null,tour:null,consent:null,offset:0};count.textContent='';catalogData={products:[],templates:[],preferences:{}};recovered=[];renderRecovery();
}
function lockControls(){
  for(const x of document.querySelectorAll('button,input,select,textarea')){
    if(x.dataset.safe==='true'){x.disabled=expired||busy;continue;}
    if(x===refresh){x.disabled=busy||expired;continue;}
    if(x===reopen){x.disabled=busy;continue;}
    if(stale&&x.tagName==='TEXTAREA'){x.disabled=false;x.readOnly=true;continue;}
    x.disabled=busy||expired||stale||x.dataset.closed==='true';
  }
  // Old cards cannot launch a drag or initiate mutations while stale.
  document.querySelectorAll('.deal[draggable=true]').forEach(x=>{if(stale)x.draggable=false;});
}
async function load(){
  const requested=tab;
  if(requested==='deals-page'){
    const data=await call('list',{direction:direction.value,stage,search:search.value,work,deal_id:exactDeal});
    catalogData=await call('catalog');render(data);return;
  }
  const data=await call('list');
  if(requested==='home'){const due=await call('list',{work:'due'}),queue=await call('reply_queue');renderHome(data,due,queue,data.supervisor?await call('incidents'):null);}
  else if(requested==='dialogs')renderClients(data,true,await call('reply_queue'));
  else if(requested==='contacts'){
    const directory=document.getElementById('contact-list');
    if(selectedClient!==null){
      const detail=await call('client_detail',{client_id:selectedClient,deal_offset:clientDealOffset,history_offset:clientHistoryOffset});
      directory.hidden=true;audiencePanel.hidden=true;audiencePanel.replaceChildren();prospectPage.hidden=true;firstTouch.hidden=true;renderClientProfile(detail);
    }else{
      const clients=await call('client_directory',{search:clientSearch,offset:clientOffset});
      const pre=data.supervisor?await call('prospects',{search:prospectSearch,offset:prospectOffset}):null;
      const aud=data.supervisor&&data.audience_enabled?await call('audience_catalog',audienceFilter):null;
      audiencePanel.hidden=!aud;audiencePanel.replaceChildren();if(aud)renderAudience(aud);
      clientProfile.hidden=true;clientProfile.replaceChildren();directory.hidden=false;renderDirectory(clients);
      prospectPage.hidden=!pre;prospectPage.replaceChildren();if(pre)renderProspects(pre);firstTouch.hidden=!data.supervisor;firstTouch.replaceChildren();if(data.supervisor)await renderInvites();
    }
  }
  else if(requested==='more'){const incidentData=data.supervisor?await call('incidents'):null;const diag=data.supervisor?await call('diagnostics'):null;const templateAdmin=data.supervisor?await call('templates_admin'):null;const playbook=await call('kizinka_playbook');catalogData=await call('catalog');incidentsPage.replaceChildren();incidentsPage.hidden=true;if(incidentData)renderIncidents(incidentData);renderCatalog(data);renderPreferences(catalog,catalogData.preferences||{});if(templateAdmin)renderTemplateEditor(catalog,templateAdmin.items);if(!data.audience_restricted)renderKizinka(catalog,playbook,data.supervisor);if(data.scenarios_enabled&&data.supervisor){renderGraphEditor(catalog);renderScenarioAnalytics(catalog);}if(diag)renderDiagnostics(catalog,diag);
    const signout=actionButton(catalog,'Завершить сеанс',()=>run(async()=>{await call('session_end');clearPrivate();showReauth();}));}
}
async function run(action,{refreshOnly=false}={}){
  if(busy||expired||(stale&&!refreshOnly))return;
  busy=true;status.textContent='Загрузка…';lockControls();
  try{await action();stale=false;status.textContent='';}
  catch(e){
    if(e.expired||e.denied){clearPrivate();if(e.expired)showReauth();else stale=true;}
    else{captureRecovery();stale=true;}
    status.textContent=(e.message||'Ошибка')+(expired?'':' Обновите данные перед дальнейшими действиями.');
  }
  finally{busy=false;lockControls();}
}
if(!app?.initData){status.textContent='Откройте CRM командой /crm в личном чате с ботом.';for(const x of document.querySelectorAll('button,input,select'))x.disabled=true;}
else{
 app.ready();app.expand();
 reopen.addEventListener('click',()=>{if(typeof app.close==='function')app.close();else status.textContent='Закройте окно и отправьте /crm в боте.';});
 filterBox.addEventListener('toggle',()=>{filterTitle.textContent=filterBox.open?'Фильтры и поиск':'Фильтры'+(filterTitle.title?' · '+filterTitle.title.split(' · ').length:'');});
 for(const b of document.querySelectorAll('nav button'))b.addEventListener('click',()=>show(b.dataset.tab));
 for(const b of document.querySelectorAll('#views button'))b.addEventListener('click',()=>{view=b.dataset.view;run(load);});
 resetFilters.addEventListener('click',()=>{stage='all';work='all';direction.value='all';search.value='';expanded=null;exactDeal=null;filterBox.open=false;run(load);});
 allWork.addEventListener('click',()=>{work='all';stage='all';run(load);});dueWork.addEventListener('click',()=>{work='today';stage='all';run(load);});
 direction.addEventListener('change',()=>{stage='all';run(load);});stageFilter.addEventListener('change',()=>{stage=stageFilter.value;run(load);});
 search.addEventListener('change',()=>{stage='all';run(load);});refresh.addEventListener('click',()=>run(load,{refreshOnly:true}));
 const requestedDeal=new URLSearchParams(location.search).get('deal');
 if(requestedDeal&&/^[1-9][0-9]{0,15}$/.test(requestedDeal)&&Number.isSafeInteger(Number(requestedDeal))){view='list';show('deals-page',{id:Number(requestedDeal),exact:Number(requestedDeal)});}else run(load);
}
