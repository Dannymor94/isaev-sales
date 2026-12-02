'use strict';
const app=window.Telegram?.WebApp;
const status=document.getElementById('status'), list=document.getElementById('deals');
const direction=document.getElementById('direction'), refresh=document.getElementById('refresh'), count=document.getElementById('count');
const search=document.getElementById('search'), summary=document.getElementById('summary');
let stage='all', work='all';
const allWork=document.getElementById('all-work'), dueWork=document.getElementById('due-work');
const labels={general:'Общие обращения',tours:'Туры',consultations:'Консультации',books:'Книги',yoga:'Йога',new:'Новый',working:'В работе',offered:'Предложение',awaiting_payment:'Ожидает оплаты',won:'Успешно',lost:'Отказ',deferred:'Отложено'};
let busy=false;
function el(tag,text,cls){const node=document.createElement(tag); if(text!==undefined)node.textContent=text;if(cls)node.className=cls;return node;}
async function call(op,extra={}){
  const res=await fetch('/crm/api',{method:'POST',headers:{'Content-Type':'application/json'},cache:'no-store',body:JSON.stringify({op,init_data:app.initData,...extra})});
  if(res.status===403)throw Error('Доступ запрещён или сеанс истёк. Откройте CRM заново из бота.');
  if(res.status===409)throw Error('Данные изменились или операция недопустима. Обновите список.');
  if(!res.ok)throw Error('Не удалось получить подтверждение. Обновите список.');
  return res.json();
}
function render(data){
  list.replaceChildren(); summary.replaceChildren();
  allWork.setAttribute('aria-pressed',String(work==='all'));dueWork.setAttribute('aria-pressed',String(work==='due'));
  dueWork.textContent='Сегодня · '+data.due_count;
  const total=Object.values(data.counts).reduce((a,b)=>a+b,0);
  for(const s of ['all',...data.stages]){
    const b=el('button',(s==='all'?'Все':labels[s])+' · '+(s==='all'?total:data.counts[s]));
    b.type='button'; b.setAttribute('aria-pressed',String(stage===s));
    b.addEventListener('click',()=>{stage=s;run(load);});summary.append(b);
  }
  count.textContent='Сделок: '+data.total+(data.total>data.deals.length?' · показано '+data.deals.length:'');
  if(!data.deals.length){list.append(el('p','Нет доступных сделок.'));return;}
  for(const d of data.deals){
    const card=el('article',undefined,'deal');
    card.append(el('h2',d.name),el('p',(d.username?'@'+d.username+' · ':'')+(labels[d.direction]||d.direction)+(d.product?' · '+d.product:''),'sub'));
    card.append(el('p','Сделка #'+d.id+' · '+(d.owner_id?'Назначена':'Без ответственного'),'sub'));
    const actions=el('div',undefined,'actions'), select=el('select');
    select.setAttribute('aria-label','Статус сделки '+d.id);
    for(const s of data.stages){const option=el('option',labels[s]||s);option.value=s;select.append(option);}
    select.value=d.stage;
    select.dataset.closed=String(['won','lost'].includes(d.stage));
    select.disabled=select.dataset.closed==='true';
    select.addEventListener('change',()=>run(async()=>{await call('stage',{id:d.id,version:d.version,stage:select.value});await load();}));
    actions.append(select);
    if(d.topic_url && /^https:\/\/t\.me\/c\/[0-9]+\/[0-9]+$/.test(d.topic_url)){
      const button=el('button','Переписка');button.type='button';
      button.addEventListener('click',()=>app.openTelegramLink(d.topic_url));actions.append(button);
    }
    card.append(actions);
    const closed=['won','lost'].includes(d.stage);
    if(d.next_action)card.append(el('p',d.next_action+' · '+d.due_date+(d.is_due?' · к выполнению':''),d.is_due?'due':'sub'));
    if(!closed){
      const task=el('details',undefined,'task');
      task.append(el('summary',d.next_action?'Изменить следующее действие':'Запланировать действие'));
      const label=el('label','Что сделать'), action=el('input');action.maxLength=240;action.value=d.next_action;
      label.append(action);task.append(label);
      const dateLabel=el('label','Дата'), date=el('input');date.type='date';date.value=d.due_date||data.today;dateLabel.append(date);task.append(dateLabel);
      const save=el('button','Сохранить');save.type='button';
      save.addEventListener('click',()=>{if(!action.value.trim()||!date.value){status.textContent='Укажите действие и дату.';return;}run(async()=>{await call('next_action',{id:d.id,version:d.version,action:action.value,due_date:date.value});await load();});});task.append(save);
      if(d.next_action){const clear=el('button','Выполнено');clear.type='button';clear.addEventListener('click',()=>run(async()=>{await call('next_action',{id:d.id,version:d.version,action:'',due_date:''});await load();}));task.append(clear);}
      card.append(task);
      if(d.direction==='general'){
        const classify=el('details',undefined,'task');classify.append(el('summary','Указать направление'));
        const select=el('select');select.setAttribute('aria-label','Направление обращения');
        for(const v of ['tours','consultations','books','yoga']){const opt=el('option',labels[v]);opt.value=v;select.append(opt);}
        const assign=el('button','Сохранить направление');assign.type='button';
        assign.addEventListener('click',()=>run(async()=>{await call('classify',{id:d.id,version:d.version,direction:select.value});await load();}));
        classify.append(select,assign);card.append(classify);
      }
    }
    list.append(card);
  }
}
async function load(){render(await call('list',{direction:direction.value,stage,search:search.value,work}));}
async function run(action){
  if(busy)return;
  busy=true;status.textContent='Загрузка…';
  direction.disabled=true;search.disabled=true;refresh.disabled=true;for(const x of document.querySelectorAll('#deals select,#deals button,#deals input,#summary button,#work button'))x.disabled=true;
  try{await action();status.textContent='';}
  catch(e){list.replaceChildren();summary.replaceChildren();count.textContent='';status.textContent=e.message||'Ошибка';}
  finally{busy=false;direction.disabled=false;search.disabled=false;refresh.disabled=false;for(const x of document.querySelectorAll('#deals select,#deals button,#deals input,#summary button,#work button'))x.disabled=x.dataset.closed==='true';}
}
if(!app?.initData){status.textContent='Откройте реестр командой /crm в личном чате с ботом.';refresh.disabled=true;direction.disabled=true;search.disabled=true;allWork.disabled=true;dueWork.disabled=true;}
else{app.ready();app.expand();allWork.addEventListener('click',()=>{work='all';stage='all';run(load);});dueWork.addEventListener('click',()=>{work='due';stage='all';run(load);});direction.addEventListener('change',()=>{stage='all';run(load);});search.addEventListener('change',()=>{stage='all';run(load);});refresh.addEventListener('click',()=>run(load));run(load);}
