// Browser checks with synthetic data; no real Telegram or Railway calls.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const http=require('node:http');
const stages=['new','working','offered','awaiting_payment','won','lost','deferred'];
const sample={id:1,client_id:2,direction:'tours',product:'',product_name:'TEST tour',name:'Synthetic customer',username:'test',stage:'new',version:0,owner_id:1,profile_version:0,price_rub:38000,paid_rub:5000,balance_rub:33000,next_action:'Отправить программу',due_date:'2026-12-03',is_due:true,topic_url:'https://t.me/c/1234567890/101'};
let audienceRestricted=false,audienceEnabled=false,audienceApplied=0,audiencePreview=0,audienceConsent='unknown',audienceConsentVersion=0,audienceParticipated=false,audienceRetracted=false;
let deal={...sample};let rejectAuth=false, rejectSave=false;let prospects=[];let clientNotes=[];let templates=[];let scenarioAttached=false,scenarioVersion=0;let editorGraph=null;
const server=http.createServer((req,res)=>{
 if(req.url.split('?')[0]==='/crm'){res.setHeader('content-type','text/html');return res.end(fs.readFileSync('crm.html'));}
 if(req.url.split('?')[0]==='/crm.js'){res.setHeader('content-type','application/javascript');return res.end(fs.readFileSync('crm.js'));}
 if(req.url==='/crm/api'&&req.method==='POST'){
  let body='';req.on('data',x=>body+=x);req.on('end',()=>{
   const q=JSON.parse(body);let out;
   if(rejectAuth||(q.op==='session_start'?q.init_data!=='synthetic':q.session!=='synthetic-session')){res.statusCode=403;res.setHeader('X-CRM-Auth','reopen');return res.end();}
   if(q.op==='session_start')out={session:'synthetic-session',max_age:7200,idle_timeout:1800};
   else if(q.op==='session_end')out={ok:true};
   else if(q.op==='audience_catalog'){
     const entry={target_id:2,name:'Synthetic audience',legacy_source:'Legacy',direction:'tours',sources:[{id:'fixture',label:'Fixture source'}],tours:audienceParticipated&&!audienceRetracted?[{id:'tour_a',label:'Fixture tour'}]:[],retracted_tour_ids:audienceRetracted?['tour_a']:[],consent:audienceConsent,consent_decision:audienceConsent,consent_version:audienceConsentVersion,legacy_permission:'unknown',eligible_for_review:false,linked_to_crm:true,send_authorized:false};
     const visible=(!q.search||entry.name.toLowerCase().includes(q.search.toLowerCase()))&&(!q.source||q.source==='fixture')&&(!q.tour||(q.tour==='tour_a'&&audienceParticipated&&!audienceRetracted))&&(!q.consent||q.consent===audienceConsent);
     out={items:visible?[entry]:[],total:Number(visible),offset:0,limit:30,sources:entry.sources,tours:[{id:'tour_a',label:'Fixture tour'}]};
   }
   else if(q.op==='audience_lifecycle_inventory'){assert.equal(q.target_id,2);out={counts:{prospects:1,audience_attribution:1,deals:1,payment_entries:1},complete:false,deletion_authorized:false,external_review_required:true};}
   else if(q.op==='audience_participation_confirm'){assert.equal(q.target_id,2);assert.equal(q.tour_id,'tour_a');assert.equal(q.verified,true);assert.equal(q.evidence_ref,'fixture_attendance');audienceParticipated=true;out={replayed:false};}
   else if(q.op==='audience_participation_retract'){assert.equal(q.target_id,2);assert.equal(q.tour_id,'tour_a');assert.equal(q.evidence_ref,'fixture_retract');assert.equal(q.verified,true);audienceRetracted=true;out={replayed:false};}
   else if(q.op==='audience_consent_record'){assert.equal(q.target_id,2);assert.equal(q.purpose,'tour_marketing');assert.equal(q.verified,true);assert.equal(q.version,audienceConsentVersion);audienceConsent=q.decision;audienceConsentVersion++;out={version:audienceConsentVersion,decision:audienceConsent};}
   else if(q.op==='audience_preview'){audiencePreview++;assert.equal(q.mode,'existing');out={rows:1,new:1,existing:0,fingerprint:'fixture-fingerprint'};}
   else if(q.op==='audience_apply'){assert.equal(q.fingerprint,'fixture-fingerprint');assert.match(q.batch_id,/^ui_[0-9a-f]{32}$/);assert.equal(q.csv,'target_id,source_id\n2,fixture');audienceApplied++;out={added:1,replayed:false};}
   else if(q.op==='scenario_analytics')out={version:q.version??null,versions:[2,1],instances:1,draft:2,review:1,effective_stopped:0,idle_days:7,idle:1,won:0,lost:0,open:1,paid_rub:5000,states:[{version:1,state:'introduced',current:1,reached:1,idle:1}],edges:[{version:1,source:'new',target:'introduced',decisions:1,distinct_deals:1,source_reached:1}],review_reasons:{unclear_intent:1},by_version:[{version:1,instances:1,won:0,lost:0,open:1,draft:2,review:1,paid_rub:5000}]};
   else if(q.op==='scenario_graph_editor')out={current:editorGraph,versions:editorGraph?[editorGraph]:[],templates:[{key:'first',name:'Знакомство'}],events:['begin','question'],simulation_events:['begin','declined']};
   else if(q.op==='scenario_graph_save'){editorGraph={version:q.spec.version,revision:q.revision===null?0:q.revision+1,digest:'synthetic-graph',status:'draft',spec:q.spec};out=editorGraph;}
   else if(q.op==='scenario_graph_simulate')out={digest:'synthetic-graph',states:3,edges:1,trace:[{source:'new',target:'introduced',reason:'manager_confirmation_required'}]};
   else if(q.op==='scenario_graph_publish'){assert.equal(q.digest,'synthetic-graph');assert.deepEqual(q.simulation.events,['begin']);editorGraph.status='published';out=editorGraph;}
   else if(q.op==='scenario_status')out={instance:scenarioAttached?{state:scenarioVersion?'introduced':'new',version:scenarioVersion,graph_version:1}:null,latest:{digest:'synthetic',version:1},can_attach:!scenarioAttached,can_seed:false,permission:'granted',blocked:false,closed:false,unresolved:false,inbound_pending:false,deal_version:deal.version,source_update:scenarioVersion?null:1,latest_inbound:[1,'done'],profile_version:deal.profile_version,history:{items:[],next_before:null}};
   else if(q.op==='scenario_attach'){assert.equal(q.id,1);scenarioAttached=true;out={version:0};}
   else if(q.op==='scenario_classify'){assert.equal(q.text,'Сколько стоит?');out={rule_version:'ru-v1',event:'question',topics:['price'],reason:'single_event',requires_confirmation:true};}
   else if(q.op==='scenario_preview'){assert.equal(q.event,'begin');out={proposal:{source:'new',event:'begin',target:'introduced',action:'draft',reason:'manager_confirmation_required'},source_update:1,latest_inbound:[1,'done'],deal_version:deal.version,profile_version:deal.profile_version,fingerprint:'synthetic',draft:{guide:'Synthetic',text:'Тестовый черновик'}};}
   else if(q.op==='scenario_approve'){assert.equal(q.fingerprint,'synthetic');scenarioVersion++;out={state:'introduced',version:scenarioVersion,action:'draft',replayed:false};}
   else if(q.op==='kizinka_playbook')out={items:[{key:'first',name:'Кизинка · Знакомство',guide:'Ручной контакт',text:'Здравствуйте!'}]};
   else if(q.op==='list'){
    const counts=Object.fromEntries(stages.map(s=>[s,Number(s===deal.stage)]));
    const visible=(!q.deal_id||q.deal_id===deal.id)&&(!q.stage||q.stage==='all'||q.stage===deal.stage)&&(!q.direction||q.direction==='all'||q.direction===deal.direction);
    out={deals:visible?[deal]:[],limit:500,total:Number(visible),counts,stages,due_count:1,overdue_count:0,followup_due_count:0,now_local:'2026-12-03T12:00',today:'2026-12-03',supervisor:true,actor_id:1,scenarios_enabled:true,audience_enabled:audienceEnabled,audience_restricted:audienceRestricted,potential_rub:33000,paid_total_rub:5000,unknown_price:0};
   }else if(q.op==='reply_queue')out={total:1,clients:[{client_id:2,name:deal.name,delivered:true,waiting_minutes:12,topic_url:deal.topic_url}]};
   else if(q.op==='incidents')out={total:1,items:[{id:99,client:deal.name,direction:'in',created_at:'2026-12-03 00:00:00',methods:'copyMessage'}]};
   else if(q.op==='diagnostics')out={unknown_updates:1,unknown_topics:0,unknown_cards:0,waiting:1,staff_reminder_unknown:0,topic_recoveries:0,card_recoveries:0,reminders_enabled:false};
   else if(q.op==='templates_admin')out={items:templates};
   else if(q.op==='template_save'){templates.push({id:templates.length+1,name:q.name,text:q.text,active:q.active,version:0});out={id:templates.length,version:0};}
   else if(q.op==='catalog')out={products:[],templates:templates.filter(x=>x.active),preferences:{signature:'Ассистент',reminders:false,reminder_service:false}};
   else if(q.op==='client_directory')out={items:[{...deal,deal_count:1}],total:1,offset:0,limit:40};
   else if(q.op==='client_detail'){assert.equal(q.client_id,2);out={...deal,source:'TEST',deal_total:1,deals:[deal],deal_offset:0,deal_limit:40,paid_total_rub:5000,history:{items:clientNotes,offset:0,limit:30,has_more:false}};}
   else if(q.op==='client_note'){assert.equal(q.client_id,2);clientNotes.unshift({kind:'note',id:1,detail:q.note,created_at:'2026-12-04 10:00:00',actor_id:1});deal.profile_version++;out={version:deal.profile_version};}
   else if(q.op==='prospects')out={items:prospects,total:prospects.length,offset:0,limit:40};
   else if(q.op==='prospect_create'){prospects=[{target_id:q.target_id,name:q.name,source:q.source,direction:q.direction,permission:'unknown',version:0,history:[],profile_exists:false,invitation_state:null}];out={target_id:q.target_id};}
   else if(q.op==='invitations')out={invitations:audienceRestricted?[{id:7,target_id:2,direction:'tours',source:'Fixture',state:'prepared',version:0,draft:null,copy_available:audienceConsent==='granted'}]:[],counts:{joined:0,prepared:0,sent_recorded:0,declined:0},intro:audienceRestricted?'':'Тестовое приглашение',restricted:audienceRestricted};
   else if(q.op==='invite_copy'){assert.equal(q.id,7);assert.equal(q.version,0);if(audienceConsent!=='granted'){res.statusCode=409;return res.end();}out={draft:'Synthetic approved invitation',version:0};}
   else if(q.op==='assign'){assert.equal(q.operator_id,1);assert.equal(q.version,deal.version);deal={...deal,owner_id:1,version:deal.version+1,profile_version:deal.profile_version+1};out={ok:true};}
   else if(q.op==='followup_save'){if(rejectSave){res.statusCode=503;return res.end();}assert.equal(q.version,deal.version);deal={...deal,followup_text:q.text,followup_due:q.due_at,version:deal.version+1};out={version:deal.version};}
   else if(q.op==='stage'){assert.equal(q.version,deal.version);deal={...deal,stage:q.stage,version:deal.version+1};out={version:deal.version};}
   else{res.statusCode=409;return res.end();}
   res.setHeader('content-type','application/json');res.end(JSON.stringify(out));
  });return;
 }
 res.statusCode=404;res.end();
});
async function ready(page){await page.waitForFunction(()=>document.querySelector('#status').textContent==='');}
async function tab(page,name){await page.locator('nav button[data-tab="'+name+'"]').click();await ready(page);}
async function fit(page,width){assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'Document overflow at '+width);}
(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({headless:true});
 try{
  for(const width of [360,390,768,1440]){
   deal={...sample,owner_id:null};scenarioAttached=false;scenarioVersion=0;editorGraph={version:1,revision:0,digest:'synthetic-v1',status:'published',spec:{schema:1,id:'kizinka_manual',version:1,initial:'new',states:['new','introduced','stopped'],terminal:['stopped'],events:['begin','question','declined'],edges:[{source:'new',event:'begin',target:'introduced',template:'first'}]}};prospects=[];clientNotes=[];templates=[{id:1,name:'Приветствие',text:'Тестовый ответ',active:true,version:0}];rejectAuth=false;audienceRestricted=false;audienceEnabled=false;audienceApplied=0;audiencePreview=0;audienceConsent='unknown';audienceConsentVersion=0;audienceParticipated=false;audienceRetracted=false;const page=await browser.newPage({viewport:{width,height:800},colorScheme:width===390?'dark':'light'});
   const errors=[];page.on('pageerror',e=>errors.push(String(e)));
   await page.route('https://telegram.org/js/telegram-web-app.js',r=>r.fulfill({contentType:'application/javascript',body:"window.Telegram={WebApp:{initData:'synthetic',ready(){},expand(){},openTelegramLink(url){window.__opened=url;}}};"}));
   await page.goto('http://127.0.0.1:'+server.address().port+'/crm');await ready(page);
   assert.equal(await page.locator('#home .metric').count(),4);
   assert.equal(await page.locator('html').getAttribute('data-density'),'compact');
   const compactFont=await page.locator('html').evaluate(x=>parseFloat(getComputedStyle(x).fontSize));
   const compactHeight=await page.locator('#home .metric').first().evaluate(x=>x.getBoundingClientRect().height);
   await page.getByRole('button',{name:'Размер интерфейса',exact:true}).click();
   await page.locator('[data-density-option="large"]').click();
   assert.equal(await page.locator('html').getAttribute('data-density'),'large');
   assert.ok(await page.locator('html').evaluate(x=>parseFloat(getComputedStyle(x).fontSize))>compactFont);
   assert.ok(await page.locator('#home .metric').first().evaluate(x=>x.getBoundingClientRect().height)>compactHeight);
   await fit(page,width);
   await page.locator('[data-density-option="standard"]').click();
   assert.equal(await page.evaluate(()=>localStorage.getItem('isaev-crm-density-v1')),'standard');
   await page.reload();await ready(page);
   assert.equal(await page.locator('html').getAttribute('data-density'),'standard');
   await page.getByRole('button',{name:'Размер интерфейса',exact:true}).click();
   await page.locator('[data-density-option="compact"]').click();await fit(page,width);
   await page.getByRole('button',{name:'Размер интерфейса',exact:true}).click();assert.equal(await page.locator('#home .queue-row').count(),1);assert.match(await page.locator('#home .queue-row').textContent(),/12 мин/);await page.locator('#home .metric').first().click();await ready(page);assert.equal(await page.locator('#dialogs .queue-row').count(),1);await fit(page,width);
   assert.equal(await page.locator('#first-touch').isVisible(),false);
   await tab(page,'deals-page');assert.equal(await page.locator('#deals .deal').count(),1);assert.equal(await page.locator('#deals .column').count(),7);assert.equal(await page.locator('#deals .column[data-stage="new"] .deal').count(),1);await page.getByRole('button',{name:'Взять в работу',exact:true}).click();await ready(page);assert.equal(deal.owner_id,1);assert.equal(await page.locator('#summary button[data-stage="won"]').count(),1);await fit(page,width);
   await page.locator('#summary button[data-stage="awaiting_payment"]').click();await ready(page);assert.equal(await page.locator('#deals .deal').count(),0);
   await page.locator('#filter-title').click();await page.locator('#reset-filters').click();await ready(page);assert.equal(await page.locator('#deals .deal').count(),1);assert.equal(await page.locator('#deals .column').count(),7);
   await page.getByRole('button',{name:'Канбан',exact:true}).click();await ready(page);
   if(width===1440){await page.locator('#deals .column[data-stage="new"] .deal h2').dragTo(page.locator('#deals .column[data-stage="offered"]'));await ready(page);assert.equal(deal.stage,'offered');}
   assert.equal(await page.locator('#deals .column').count(),7);await fit(page,width);
   await page.getByRole('button',{name:'Таблица',exact:true}).click();await ready(page);
   assert.equal(await page.locator('#deals tbody tr').count(),1);await fit(page,width);
   await page.getByRole('button',{name:'Открыть',exact:true}).click();
   assert.equal(await page.locator('#deals .detail-box').evaluate(x=>x.open),true);
   await page.getByLabel('Статус сделки 1',{exact:true}).selectOption('working');await ready(page);
   assert.equal(deal.stage,'working');
   await tab(page,'dialogs');await page.locator('#dialogs .mini-row').click();
   assert.equal(await page.evaluate(()=>window.__opened),sample.topic_url);await fit(page,width);
   await tab(page,'contacts');assert.equal(await page.locator('#audience-panel').isVisible(),false);assert.equal(await page.locator('#first-touch').isVisible(),true);await page.getByText('Добавить контакт',{exact:true}).click();await page.locator('#prospects').getByLabel('Имя',{exact:true}).fill('Synthetic prospect');await page.locator('#prospects').getByLabel('Telegram ID тестера',{exact:true}).fill('3');await page.locator('#prospects').getByLabel('Источник / прошлый тур',{exact:true}).fill('TEST');await page.getByRole('button',{name:'Сохранить контакт',exact:true}).click();await ready(page);assert.equal(prospects.length,1);assert.match(await page.locator('#prospects').textContent(),/Synthetic prospect/);await page.locator('#contact-list .mini-row').click();await ready(page);assert.equal(await page.locator('#client-profile').isVisible(),true);await page.getByLabel('Заметка о клиенте').fill('Synthetic note');await page.getByRole('button',{name:'Добавить заметку',exact:true}).click();await ready(page);assert.match(await page.locator('#client-profile').textContent(),/Synthetic note/);await fit(page,width);
   await tab(page,'more');assert.equal(await page.getByLabel('Текст ответа').isVisible(),true);await page.getByText('Редактор шаблонов',{exact:true}).click();await page.getByText('Новый шаблон',{exact:true}).click();await page.getByLabel('Название шаблона',{exact:true}).first().fill('TEST extra');await page.getByLabel('Текст шаблона',{exact:true}).first().fill('TEST body');await page.getByRole('button',{name:'Добавить шаблон',exact:true}).click();await ready(page);assert.equal(templates.length,2);await page.getByText('Сценарий · Кизинка',{exact:true}).click();await page.getByText('Кизинка · Знакомство',{exact:true}).click();assert.equal(await page.getByLabel('Кизинка · Знакомство',{exact:true}).inputValue(),'Здравствуйте!');await page.getByText('Конструктор сценариев',{exact:true}).click();await ready(page);await page.getByRole('button',{name:'Создать следующую версию',exact:true}).click();await ready(page);assert.equal(editorGraph.version,2);assert.equal(await page.getByRole('button',{name:'Опубликовать версию',exact:true}).isDisabled(),true);await page.getByRole('button',{name:'Сохранить граф',exact:true}).click();await ready(page);await page.getByText('Симуляция без клиентов',{exact:true}).click();await page.getByRole('button',{name:'Добавить событие',exact:true}).click();await page.getByRole('button',{name:'Запустить симуляцию',exact:true}).click();await ready(page);page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Опубликовать версию',exact:true}).click();await ready(page);assert.equal(editorGraph.status,'published');await page.getByText('Аналитика сценариев',{exact:true}).click();await ready(page);assert.equal(await page.getByText('Решений с черновиком',{exact:true}).isVisible(),true);await page.getByLabel('Версия для аналитики').selectOption('1');await ready(page);assert.equal(await page.getByLabel('Версия для аналитики').inputValue(),'1');await page.getByText('Переходы между состояниями',{exact:true}).click();assert.match(await page.getByText('1 / 1 сделок (100%) · решений: 1',{exact:true}).textContent(),/100%/);await fit(page,width);
   await page.goto('http://127.0.0.1:'+server.address().port+'/crm?deal=1');await ready(page);assert.equal(await page.locator('#deals .detail-box').evaluate(x=>x.open),true);assert.equal(await page.getByLabel('Черновик быстрого ответа').count(),1);await page.getByText('Помощник · Кизинка',{exact:true}).click();await ready(page);page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Подключить сценарий Кизинки',exact:true}).click();await ready(page);await page.getByText('Распознать ответ клиента',{exact:true}).click();await page.getByLabel('Ответ клиента для распознавания').fill('Сколько стоит?');await page.getByRole('button',{name:'Распознать намерение',exact:true}).click();await ready(page);assert.equal(await page.getByLabel('Событие сценария').inputValue(),'begin');await page.getByRole('button',{name:'Выбрать предложенное событие',exact:true}).click();assert.equal(await page.getByLabel('Событие сценария').inputValue(),'question');assert.equal(scenarioVersion,0);await page.getByLabel('Событие сценария').selectOption('begin');await page.getByRole('button',{name:'Рассчитать рекомендацию',exact:true}).click();await ready(page);assert.equal(await page.getByLabel('Черновик сценария',{exact:true}).count(),0);await page.getByRole('button',{name:'Зафиксировать решение',exact:true}).click();await ready(page);assert.equal(scenarioVersion,1);assert.equal(await page.getByLabel('Черновик сценария',{exact:true}).inputValue(),'Тестовый черновик');await page.getByLabel('Событие сценария').selectOption('later');assert.equal(await page.getByLabel('Черновик сценария',{exact:true}).count(),0);await fit(page,width);await page.getByText('Запланировать сообщение',{exact:true}).click();await page.getByLabel('Черновик касания').fill('Test draft');rejectSave=true;await page.getByRole('button',{name:'Сохранить черновик'}).click();await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('Обновите данные'));assert.equal(await page.getByLabel('Черновик касания').inputValue(),'Test draft');assert.equal(await page.getByRole('button',{name:'Сохранить черновик'}).isDisabled(),true);assert.equal(await page.locator('#draft-recovery textarea').inputValue(),'Test draft');rejectSave=false;await page.locator('#refresh').click();await ready(page);assert.equal(await page.locator('#draft-recovery textarea').inputValue(),'Test draft');await page.getByText('Запланировать сообщение',{exact:true}).click();await page.getByLabel('Черновик касания').fill('Test draft');await page.getByRole('button',{name:'Сохранить черновик'}).click();await ready(page);assert.equal(deal.followup_text,'Test draft');
   audienceRestricted=true;audienceEnabled=true;await tab(page,'contacts');
   assert.equal(await page.locator('#audience-panel').isVisible(),true);
   assert.equal(await page.locator('.audience-entry').count(),1);
   await page.getByText('Synthetic audience · #2',{exact:true}).click();
   assert.match(await page.locator('.audience-entry').textContent(),/Рекламная отправка запрещена/);
   await page.getByLabel('Согласие на маркетинг').selectOption('revoked');await page.getByRole('button',{name:'Найти в аудитории'}).click();await ready(page);assert.equal(await page.locator('.audience-entry').count(),0);
   await page.getByRole('button',{name:'Сбросить аудиторию'}).click();await ready(page);assert.equal(await page.locator('.audience-entry').count(),1);
   await page.getByText('Импорт аудитории · CSV',{exact:true}).click();
   const csv=page.getByLabel('CSV аудитории');await csv.fill('target_id,source_id\n2,fixture');
   await page.getByRole('button',{name:'Проверить CSV'}).click();await ready(page);assert.equal(audiencePreview,1);assert.equal(audienceApplied,0);
   await csv.fill('target_id,source_id\n3,fixture');assert.equal(await page.getByRole('button',{name:'Подтвердить импорт'}).count(),0);
   await csv.fill('target_id,source_id\n2,fixture');await page.getByRole('button',{name:'Проверить CSV'}).click();await ready(page);
   page.once('dialog',d=>d.dismiss());await page.getByRole('button',{name:'Подтвердить импорт'}).click();assert.equal(audienceApplied,0);
   page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Подтвердить импорт'}).click();await ready(page);assert.equal(audienceApplied,1);await fit(page,width);
   await page.getByText('Synthetic audience · #2',{exact:true}).click();await page.getByText('Участие и согласия',{exact:true}).click();
   await page.getByLabel('Основание участия #2',{exact:true}).fill('fixture_attendance');
   await page.getByLabel('Проверено участие #2',{exact:true}).check();
   page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Подтвердить участие #2',exact:true}).click();await ready(page);assert.equal(audienceParticipated,true);assert.equal(audienceConsent,'unknown');
   await page.getByText('Synthetic audience · #2',{exact:true}).click();await page.getByText('Участие и согласия',{exact:true}).click();
   await page.getByLabel('Основание согласия #2',{exact:true}).fill('fixture_consent');
   await page.getByLabel('Проверено согласие #2',{exact:true}).check();
   page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Зафиксировать согласие #2',exact:true}).click();await ready(page);assert.equal(audienceConsent,'granted');assert.equal(audienceConsentVersion,1);
   assert.equal(await page.getByLabel('Текст знакомства').count(),0);assert.equal(await page.getByLabel('Приглашение для копирования').count(),0);
   assert.equal(await page.locator('#first-touch').getByRole('button',{name:'Копировать',exact:true}).count(),1);
   await page.getByText('Synthetic audience · #2',{exact:true}).click();await page.getByText('Участие и согласия',{exact:true}).click();
   assert.equal(await page.getByLabel('Действие с согласием #2',{exact:true}).inputValue(),'revoked');
   await page.getByLabel('Основание согласия #2',{exact:true}).fill('fixture_revoke');
   await page.getByLabel('Проверено согласие #2',{exact:true}).check();
   page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Зафиксировать согласие #2',exact:true}).click();await ready(page);assert.equal(audienceConsent,'revoked');assert.equal(audienceConsentVersion,2);
   await page.getByText('Synthetic audience · #2',{exact:true}).click();await page.getByText('Участие и согласия',{exact:true}).click();assert.equal(await page.getByRole('button',{name:'Зафиксировать согласие #2',exact:true}).count(),0);await fit(page,width);
   await page.getByText('Исправить ошибочное участие',{exact:true}).click();
   await page.getByLabel('Основание исправления #2',{exact:true}).fill('fixture_retract');
   page.once('dialog',d=>d.accept());await page.getByRole('button',{name:'Отменить подтверждение #2',exact:true}).click();await ready(page);assert.equal(audienceRetracted,true);
   await page.getByText('Synthetic audience · #2',{exact:true}).click();await page.getByText('Участие и согласия',{exact:true}).click();assert.equal(await page.getByText('Отменённых подтверждений: 1',{exact:true}).isVisible(),true);assert.equal(await page.getByRole('button',{name:'Подтвердить участие #2',exact:true}).count(),0);await fit(page,width);
   await page.getByText('Проверка связанных данных',{exact:true}).click();await page.getByRole('button',{name:'Проверить связанные данные #2',exact:true}).click();await ready(page);assert.equal(await page.getByText('Платежи: 1',{exact:true}).isVisible(),true);assert.equal(await page.getByText('Удаление не разрешено. Требуется отдельное решение по хранению и внешним копиям.',{exact:true}).isVisible(),true);await fit(page,width);
   await page.getByRole('button',{name:'Открыть профиль #2'}).click();await ready(page);assert.equal(await page.locator('#audience-panel').isVisible(),false);assert.equal(await page.locator('#client-profile').isVisible(),true);
   await tab(page,'contacts');assert.equal(await page.locator('.audience-entry').count(),1);
   audienceEnabled=false;await page.locator('#refresh').click();await ready(page);assert.equal(await page.locator('#audience-panel').isVisible(),false);assert.equal(await page.locator('.audience-entry').count(),0);
   assert.equal(await page.locator('#first-touch').getByRole('button',{name:'Копировать',exact:true}).count(),0);assert.equal(await page.getByLabel('Текст знакомства').count(),0);
   audienceEnabled=true;await page.locator('#refresh').click();await ready(page);assert.equal(await page.locator('.audience-entry').count(),1);
   rejectAuth=true;await page.locator('#refresh').click();await page.locator('#reauth').waitFor({state:'visible'});assert.equal(await page.locator('nav').isVisible(),false);assert.equal(await page.locator('#deals .deal').count(),0);assert.equal(await page.locator('#draft-recovery textarea').count(),0);assert.equal(await page.locator('.audience-entry').count(),0);rejectAuth=false;
   assert.deepEqual(errors,[]);await page.close();console.log('PASS '+width+'px');
  }
  const page=await browser.newPage();
  await page.route('https://telegram.org/js/telegram-web-app.js',r=>r.fulfill({contentType:'application/javascript',body:'window.Telegram={WebApp:{initData:""}};'}));
  await page.goto('http://127.0.0.1:'+server.address().port+'/crm');
  await page.waitForFunction(()=>document.querySelector('nav button').disabled);
  assert.match(await page.locator('#status').textContent(),/\/crm/);
  console.log('PASS unauthenticated UI');await page.close();
 }finally{await browser.close();server.close();}
})().catch(e=>{console.error(e);server.close();process.exitCode=1;});
