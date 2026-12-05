'use strict';
const token = new URLSearchParams(location.hash.slice(1)).get('token') || '';
let state = {cards:[],controllers:[],doors:[],operations:[],event_count:0};
let page='cards', modules=[], search='', doorFilter='', discoveryBusy=false, networkSignature='';
const $ = selector => document.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const button = (label, action, id='', primary=false) => `<button ${primary?'class="primary"':''} data-action="${action}" data-id="${esc(id)}">${esc(label)}</button>`;
const option = (id,label,selected) => `<option value="${esc(id)}" ${id===selected?'selected':''}>${esc(label)}</option>`;
const controllerName = id => state.controllers.find(item=>item.id===id)?.label || id;
const cardName = id => state.cards.find(item=>item.id===id)?.label || state.cards.find(item=>item.id===id)?.number || id;
const doorName = id => state.doors.find(item=>item.id===id)?.label || id;

async function api(path, body) {
  const response = await fetch('/api/'+path, {method:body===undefined?'GET':'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});
  const result=await response.json();
  if(!response.ok) throw new Error(result.error||'Request failed');
  return result;
}
function notice(message,error=false) {let target=$('#notice');if(error&&$('#editor').open){target=$('#dialog-notice');if(!target){target=document.createElement('p');target.id='dialog-notice';target.setAttribute('role','alert');$('#dialog-content').append(target);}}target.textContent=message;target.className=error?'error':'';target.hidden=!message;}
async function action(work) {
  try {return await work();} catch(error) {notice(error.message,true);}
}
async function load() {state=await api('state');$('#card-count').textContent=state.cards.length;$('#controller-count').textContent=state.controllers.length;render();}
function dialog(title,content) {$('#editor').classList.remove('wide');$('#dialog-content').innerHTML=`<h2>${esc(title)}</h2>${content}`;$('#editor').showModal();}
function footer(label='Save') {return `<div class="dialog-footer"><button type="button" data-action="cancel">Cancel</button><button class="primary" type="submit">${esc(label)}</button></div>`;}
function resultDialog(title,result) {dialog(title,`<pre>${esc(JSON.stringify(result,null,2))}</pre><div class="dialog-footer">${button('Close','cancel')}</div>`);}

function renderMainPage() {
  document.querySelectorAll('nav button').forEach(element=>element.classList.toggle('selected',element.dataset.page===page));
  const titles={cards:['Cards','Labels and access rights for your installation.'],controllers:['Controllers','Connection profiles, readers and door mappings.'],discover:['Discover','Find Polimex modules on connected networks.'],activity:['Activity','Planned changes and controller verification.']};
  $('#page-title').textContent=titles[page][0];$('#page-description').textContent=titles[page][1];
  $('#page-actions').innerHTML=page==='cards'?button('＋ New card','new-card','',true):page==='controllers'?button('＋ Add controller','new-controller','',true):page==='discover'?button(discoveryBusy?'Searching…':'Search networks','discover','',true):'';
  if(page==='cards') renderCards();else if(page==='controllers') renderControllers();else if(page==='discover') renderDiscovery();else renderActivity();
}
function renderCards() {
  const cards=state.cards.filter(item=>(item.label+' '+item.number).toLowerCase().includes(search.toLowerCase())&&(!doorFilter||item.door_ids.includes(doorFilter)));
  const active=state.cards.filter(item=>item.active).length;
  $('#content').innerHTML=`<div class="summary"><div><b>${state.cards.length}</b><span>CARDS</span></div><div><b>${active}</b><span>ACTIVE</span></div><div><b>${state.doors.length}</b><span>DOORS</span></div></div><div class="toolbar"><input id="search" type="search" placeholder="Search labels or card numbers" value="${esc(search)}"><select id="door-filter">${option('','All doors',doorFilter)}${state.doors.map(item=>option(item.id,item.label,doorFilter)).join('')}</select></div><div class="panel">${cards.length?`<table><thead><tr><th>Card</th><th>Status</th><th>Access</th><th></th></tr></thead><tbody>${cards.map(item=>`<tr><td><span class="label">${esc(item.label||'Unnamed card')}</span><span class="number muted">${esc(item.number)}</span></td><td><span class="pill ${item.active?'':'off'}">${item.active?'Active':'Inactive'}</span></td><td>${item.door_ids.map(id=>`<span class="pill off">${esc(doorName(id))}</span>`).join('')||'<span class="muted">No assigned doors</span>'}</td><td><div class="row-actions">${button('Edit','edit-card',item.id)}${button('Sync','plan-card',item.id)}</div></td></tr>`).join('')}</tbody></table>`:`<div class="empty"><h2>${state.cards.length?'No matching cards':'Your cards go here'}</h2><p>${state.cards.length?'Try a different label or card number.':'Import an Andromeda Tool export or create your first card.'}</p></div>`}</div>`;
  $('#search').addEventListener('input',event=>{const position=event.target.selectionStart;search=event.target.value;renderCards();$('#search').focus();$('#search').setSelectionRange(position,position);});
  $('#door-filter').addEventListener('change',event=>{doorFilter=event.target.value;renderCards();});
}
function renderControllers() {
  $('#content').innerHTML=state.controllers.length?`<div class="grid">${state.controllers.map(item=>`<article class="tile"><div class="tile-top"><div><h3>${esc(item.label)}</h3><span class="number muted">${esc(item.host)}:${item.port} · ID ${item.bus_address}</span></div><span class="pill ${item.last_seen?'':'off'}">${item.last_seen?'Read':'Ready'}</span></div><dl><dt>Transport</dt><dd>${item.transport==='tcp'?'Direct TCP':'WebSDK HTTP'}</dd><dt>Network</dt><dd>${esc(item.network_hint||'Any')}</dd><dt>Model</dt><dd>${esc(item.information?.model_name??'—')}</dd><dt>Firmware</dt><dd>${esc(item.information?.firmware??'—')}</dd><dt>Serial</dt><dd>${esc(item.information?.serial??'—')}</dd><dt>Readers</dt><dd>${esc(item.information?.readers??'—')}</dd><dt>Cards</dt><dd>${esc(item.information?.card_count??'—')}</dd></dl><footer>${button('Connect','connect-controller',item.id)}${button('Read controller','probe',item.id)}${button('Read cards','snapshot',item.id)}${button('Doors','doors',item.id)}${button('Settings','settings',item.id)}${button('Schedules','schedules',item.id)}${button('Open output','open-output',item.id)}${button('Edit','edit-controller',item.id)}${state.workspace==='demo'?button('Present card','present-card',item.id):''}</footer></article>`).join('')}</div>`:'<div class="panel empty"><h2>Connect your first controller</h2><p>Discover network modules, import an existing installation, or add a connection profile.</p></div>';
}
function renderDiscovery() {
  $('#content').innerHTML=modules.length?`<div class="grid">${modules.map((item,index)=>`<article class="tile"><h3>${esc(item.name)}</h3><span class="number muted">${esc(item.host)}</span><dl><dt>Serial</dt><dd>${esc(item.serial)}</dd><dt>MAC address</dt><dd class="number">${esc(item.mac)}</dd><dt>Hardware</dt><dd>${esc(item.hardware)}</dd><dt>Firmware</dt><dd>${esc(item.firmware)}</dd><dt>Interface</dt><dd>${esc(item.interface)}</dd></dl><footer>${button('Add controller','adopt',String(index),true)}</footer></article>`).join('')}</div>`:`<div class="panel empty"><h2>${discoveryBusy?'Searching connected networks…':'No modules found yet'}</h2><p>Discovery runs when the app opens and when a connected network changes.<br>You can also search again from this page.</p></div>`;
}
function renderActivity() {
  $('#content').innerHTML=`<div class="summary"><div><b>${state.operations.length}</b><span>RECENT CHANGES</span></div><div><b>${state.event_count.toLocaleString()}</b><span>IMPORTED EVENTS</span></div></div><div class="panel">${state.operations.length?`<table><thead><tr><th>Card</th><th>Controller</th><th>State</th><th>Time</th><th></th></tr></thead><tbody>${state.operations.map(item=>`<tr><td>${esc(cardName(item.card_id))}</td><td>${esc(controllerName(item.controller_id))}</td><td><span class="pill ${item.state==='verified'?'':'off'}">${esc(item.state)}</span></td><td class="muted">${esc(new Date(item.created_at).toLocaleString())}</td><td>${item.state==='planned'?button('Review','review-plan',item.id):button('Details','operation-details',item.id)}</td></tr>`).join('')}</tbody></table>`:'<div class="empty"><h2>Your change history goes here</h2><p>Card changes are prepared, applied and verified per controller.</p></div>'}</div>`;
}
function cardForm(id) {
  const card=state.cards.find(item=>item.id===id)||{id:'',label:'',number:'',active:1,door_ids:[],schedules:'0000'};
  dialog(card.id?'Edit card':'New card',`<form id="card-form"><input type="hidden" name="id" value="${esc(card.id)}"><label>Label<input name="label" value="${esc(card.label)}" maxlength="200" placeholder="Person, apartment or purpose"></label><div class="columns"><label>Card number<input name="number" value="${esc(card.number)}" ${card.id?'readonly':''} required pattern="[0-9]{1,10}" maxlength="10" inputmode="numeric"></label><label>PIN<input name="pin" type="password" maxlength="4" pattern="[0-9]{1,4}" placeholder="${card.id?'Keep current PIN':'0000'}" autocomplete="off"></label></div><div class="columns">${[0,1,2,3].map(i=>`<label>Reader ${i+1} schedule<select name="schedule${i}">${Array.from({length:16},(_,n)=>option(n.toString(16),n===0?'Always':'Schedule '+n,card.schedules?.[i]?.toLowerCase()||'0')).join('')}</select></label>`).join('')}</div><label>Status<select name="active">${option('1','Active',String(card.active))}${option('0','Inactive',String(card.active))}</select></label><div><span class="muted">Door access</span><div class="checklist">${state.doors.map(door=>`<label><input type="checkbox" name="doors" value="${esc(door.id)}" ${card.door_ids.includes(door.id)?'checked':''}>${esc(door.label)} <span class="muted">${esc(controllerName(door.controller_id))}</span></label>`).join('')||'<span class="muted">Add doors in Controllers to assign access.</span>'}</div></div>${footer()}</form>`);
  $('#card-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const fields=new FormData(event.target);const values={label:fields.get('label'),number:fields.get('number'),active:Number(fields.get('active')),schedules:[0,1,2,3].map(i=>fields.get('schedule'+i)).join(''),door_ids:fields.getAll('doors')};if(fields.get('id'))values.id=fields.get('id');if(fields.get('pin'))values.pin=fields.get('pin');await api('cards',values);$('#editor').close();notice('Card mapping saved.');await load();});});
}
function controllerForm(id, discovered) {
  const match=state.controllers.find(controller=>controller.id===id)||(discovered?.bus_address?state.controllers.find(controller=>controller.bus_address===discovered.bus_address&&controller.host===discovered.host):null);
  const item=match?{...match,module_identity:match.module_identity||discovered?.identity}: {id:'',label:discovered?.name||'',host:discovered?.host||'',port:discovered?.port||5000,bus_address:discovered?.bus_address||1,transport:'tcp',network_hint:discovered?.interface||'',module_identity:discovered?.identity||''};
  dialog(item.id?'Edit controller':'Add controller',`<form id="controller-form"><input type="hidden" name="id" value="${esc(item.id)}"><input type="hidden" name="module_identity" value="${esc(item.module_identity||'')}"><label>Name<input name="label" value="${esc(item.label)}" required maxlength="200"></label><div class="columns"><label>Module IP address<input name="host" value="${esc(item.host)}" placeholder="IP address" required></label><label>TCP port<input name="port" type="number" min="1" max="65535" value="${item.port}" required></label></div><div class="columns"><label>Controller bus address<input name="bus_address" type="number" min="0" max="254" value="${item.bus_address}" required></label><label>Transport<select name="transport">${option('tcp','Direct TCP',item.transport)}${option('http','WebSDK HTTP',item.transport)}</select></label></div><label>Network hint<input name="network_hint" value="${esc(item.network_hint)}" placeholder="Wi-Fi network or network name"></label>${footer()}</form>`);
  $('#controller-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const fields=new FormData(event.target),values=Object.fromEntries(fields.entries());if(!values.id)delete values.id;if(!values.module_identity)values.module_identity=null;values.port=Number(values.port);values.bus_address=Number(values.bus_address);await api('controllers',values);$('#editor').close();page='controllers';notice('Controller profile saved.');await load();});});
}
function doorsDialog(controllerId) {
  const doors=state.doors.filter(item=>item.controller_id===controllerId);
  dialog('Doors · '+controllerName(controllerId),`<div class="checklist">${doors.map(item=>`<div><b>${esc(item.label)}</b><p class="muted">${item.reader_mask?`Readers ${[1,2,3,4].filter(number=>item.reader_mask&(1<<(number-1))).join(', ')}`:'Select the readers serving this door'}</p>${button('Edit','edit-door',item.id)}</div>`).join('')||'<span class="muted">Add a door to map its readers.</span>'}</div><div class="dialog-footer">${button('Close','cancel')}${button('Add door','new-door',controllerId,true)}</div>`);
}
function doorForm(id,controllerId) {
  const door=state.doors.find(item=>item.id===id)||{id:'',label:'',controller_id:controllerId,reader_mask:0};
  $('#editor').close();dialog(door.id?'Edit door':'Add door',`<form id="door-form"><label>Name<input name="label" value="${esc(door.label)}" required></label><span class="muted">Select the readers serving this door.</span><div class="reader-line">${[1,2,3,4].map(number=>`<label><input type="checkbox" name="readers" value="${1<<(number-1)}" ${door.reader_mask&(1<<(number-1))?'checked':''}>${number}</label>`).join('')}</div>${footer()}</form>`);
  $('#door-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const fields=new FormData(event.target),mask=fields.getAll('readers').reduce((value,item)=>value|Number(item),0);await api('doors',{id:door.id||undefined,label:fields.get('label'),controller_id:door.controller_id,reader_mask:mask});$('#editor').close();notice('Door mapping saved.');await load();});});
}
function planDialog(cardId) {
  dialog('Prepare card change',`<form id="plan-form"><p>${esc(cardName(cardId))}</p><label>Controller<select name="controller_id" required>${state.controllers.map(item=>option(item.id,item.label,'')).join('')}</select></label>${footer('Read and prepare')}</form>`);
  $('#plan-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const fields=new FormData(event.target);notice('Reading the controller and current card rights…');const result=await api('plan',{controller_id:fields.get('controller_id'),card_id:cardId});$('#editor').close();await load();reviewPlan(result);notice('Change prepared.');});});
}
function reviewPlan(result) {
  dialog('Review card change',`<p>Card <strong>${esc(result.number||cardName(result.card_id))}</strong></p><p>Controller: ${esc(result.controller||controllerName(result.controller_id))}</p>${result.reader_mask!==undefined?`<p>Update readers ${[1,2,3,4].filter(number=>result.reader_mask&(1<<(number-1))).join(', ')}.</p><p>Allow readers ${[1,2,3,4].filter(number=>result.reader_rights&(1<<(number-1))).join(', ')||'none'}.</p>`:''}<div class="dialog-footer">${button('Close','cancel')}${button('Write to controller','apply',result.id,true)}</div>`);
}
async function searchNetworks(quiet=false) {
  if(discoveryBusy)return;
  discoveryBusy=true;if(page==='discover')render();
  try {const result=await api('discover',{duration:2});modules=result.modules;if(result.address_changes.length)await load();if(!quiet)notice(`${modules.length} module${modules.length===1?'':'s'} found.`);}
  finally {discoveryBusy=false;if(page==='discover')render();}
}
document.addEventListener('click',event=>{
  const tab=event.target.closest('[data-page]');if(tab){page=tab.dataset.page;notice('');render();return;}
  const target=event.target.closest('[data-action]');if(!target)return;
  const type=target.dataset.action,id=target.dataset.id;
  action(async()=>{
    if(type==='cancel')return $('#editor').close();
    if(type==='new-card'||type==='edit-card')return cardForm(id);
    if(type==='new-controller'||type==='edit-controller')return controllerForm(id);
    if(type==='discover')return searchNetworks();
    if(type==='adopt')return controllerForm('',modules[Number(id)]);
    if(type==='doors')return doorsDialog(id);
    if(type==='new-door')return doorForm('',id);
    if(type==='edit-door')return doorForm(id);
    if(type==='plan-card')return planDialog(id);
    if(type==='review-plan')return reviewPlan(state.operations.find(item=>item.id===id));
    if(type==='operation-details')return resultDialog('Change details',state.operations.find(item=>item.id===id));
    if(type==='apply'){target.disabled=true;notice('Writing and verifying the card…');const result=await api('apply',{operation_id:id});$('#editor').close();await load();notice(result.state==='verified'?'Card change verified.':result.error||result.state,result.state!=='verified');return;}
    if(type==='probe'||type==='snapshot'){target.disabled=true;notice(type==='probe'?'Reading controller…':'Reading cards…');const result=await api(type,{controller_id:id});await load();notice(type==='probe'?'Controller read successfully.':`${result.cards.length} cards read and saved.`);if(type==='snapshot')cardsSnapshotDialog(result.cards);}
  }).finally(()=>{if(target.isConnected)target.disabled=false;});
});
$('#import-button').addEventListener('click',()=>$('#import-file').click());
$('#import-file').addEventListener('change',event=>action(async()=>{const file=event.target.files[0];if(!file)return;notice('Importing installation…');await api('import',{jsonl:await file.text()});await load();notice('Installation imported.');event.target.value='';}));
action(async()=>{await load();await searchNetworks(true);});
setInterval(()=>action(async()=>{const current=JSON.stringify(await api('interfaces'));if(networkSignature&&networkSignature!==current)await searchNetworks(true);networkSignature=current;}),10000);
setInterval(()=>action(()=>searchNetworks(true)),60000);

let eventOffset=0, eventSearch='', eventRequest=0;
const eventNames={0:'Check out',1:'Check in',3:'Access granted',4:'Access denied',5:'Outside time schedule',6:'Antipassback',7:'Antipassback',10:'Duress',17:'Exit button',18:'Door opened',19:'Door closed',24:'Opened from computer',29:'Controller error',30:'Connection error'};
function render() {
  $('#workspace-label').textContent=state.workspace==='demo'?'Demo workspace':'Local workspace';
  if(page==='events') {
    document.querySelectorAll('nav button').forEach(element=>element.classList.toggle('selected',element.dataset.page===page));
    $('#page-title').textContent='Events';$('#page-description').textContent='Card presentations and controller activity.';
    $('#page-actions').innerHTML='';renderEvents();
  } else renderMainPage();
  $('#page-actions').insertAdjacentHTML('beforeend',button(state.communication?.running?'Stop communication':'Start communication','communication','',!state.communication?.running));
}
async function renderEvents() {
  const request=++eventRequest;
  try {
    const result=await api(`events?limit=100&offset=${eventOffset}&search=${encodeURIComponent(eventSearch)}`);
    if(page!=='events'||request!==eventRequest)return;
    $('#content').innerHTML=`<div class="toolbar"><input id="event-search" type="search" placeholder="Search card numbers" value="${esc(eventSearch)}">${button('Search','search-events')}${button('Refresh','refresh-events')}</div><div class="panel"><table><thead><tr><th>Time</th><th>Event</th><th>Card</th><th>Controller</th><th></th></tr></thead><tbody>${result.events.map(item=>`<tr><td class="number">${esc(item.occurred_at?.replace('T',' '))}</td><td><span class="pill ${item.kind==='3'?'':'off'}">${esc(state.event_types?.[item.kind]||eventNames[item.kind]||item.kind)}</span></td><td><span class="label">${esc(item.label)}</span><span class="number">${esc(item.number)}</span></td><td>${esc(item.controller_id?controllerName(item.controller_id):'Imported')}</td><td>${item.number&&/^\d{10}$/.test(item.number)&&!state.cards.some(card=>card.number===item.number)?button('Create card','card-from-event',item.number):''}</td></tr>`).join('')||'<tr><td colspan="5" class="empty">Start communication to receive events.</td></tr>'}</tbody></table></div><div class="pager"><span>${result.total.toLocaleString()} events</span>${eventOffset?button('Previous','events-previous'):''}${eventOffset+100<result.total?button('Next','events-next'):''}</div>`;
    $('#event-search').addEventListener('keydown',event=>{if(event.key==='Enter'){eventSearch=event.target.value;eventOffset=0;renderEvents();}});
  } catch(error){notice(error.message,true);}
}
async function settingsDialog(id) {
  notice('Reading controller settings…');
  const config=await api('configuration',{controller_id:id});
  notice('');
  const controller=state.controllers.find(item=>item.id===id);
  const readerCount=config.reader_count;
  const maxMode=config.max_door_modes;
  dialog('Settings · '+controllerName(id),`<form id="settings-form"><label>Door mode<select name="mode">${Array.from({length:maxMode},(_,i)=>option(String(i+1),`${i+1} door${i?'s':''}`,String(config.mode))).join('')}</select></label><div class="checklist">${config.master_card_supported?`<label><input type="checkbox" name="master_card" ${config.master_card?'checked':''}>Master card mode</label>`:''}<label><input type="checkbox" name="time_factor" ${config.time_factor?'checked':''}>Time factor</label></div><label>Antipassback<select name="apb">${[0,1,2,3].map(n=>option(String(n),n?'Mode '+n:'Disabled',String(config.apb))).join('')}</select></label><h3>Readers</h3>${config.readers.slice(0,readerCount).map((reader,i)=>`<label>Reader ${i+1}<select name="reader${i}">${['Card','Card and PIN','Card or PIN','Card and work code'].map((name,n)=>option(String(n),name,String(Math.max(0,reader.mode)))).join('')}</select></label>`).join('')}<p class="muted">Controller clock: <span id="controller-clock">${esc(config.clock.replace('T',' '))}</span></p><div>${button('Synchronise clock','sync-clock',id)}</div>${footer('Save to controller')}</form>`);
  $('#settings-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{
    const form=new FormData(event.target);
    const values={mode:Number(form.get('mode')),master_card:form.has('master_card'),time_factor:form.has('time_factor'),apb:Number(form.get('apb')),readers:config.readers.slice(0,readerCount).map((r,i)=>({...r,mode:Number(form.get('reader'+i)),schedule_mode:r.schedule_mode}))};
    await api('configuration',{controller_id:id,values});$('#editor').close();await load();notice('Controller settings verified.');
  });});
}
async function scheduleDialog(id,index=1,holiday=false) {
  if(!holiday&&state.controllers.find(c=>c.id===id)?.information?.time_schedules===0){dialog('Time schedules',`<p>This controller has no time schedules.</p><div class="dialog-footer">${button('Close','cancel')}</div>`);return;}
  const result=await api('schedule',{controller_id:id,index,holiday});
  const c=state.controllers.find(item=>item.id===id);
  const max=holiday?8:(c.information?.time_schedules||8);
  const days=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday','Holiday'];
  const timeValue=at=>String(result.values[at]).padStart(2,'0')+':'+String(result.values[at+1]).padStart(2,'0');
  const fields=holiday?`<div class="holiday-grid">${Array.from({length:32},(_,i)=>`<label>Date ${i+1}<input name="date${i}" placeholder="DD/MM" value="${result.values[i*2]?String(result.values[i*2]).padStart(2,'0')+'/'+String(result.values[i*2+1]).padStart(2,'0'):''}" pattern="[0-9]{1,2}/[0-9]{1,2}"></label>`).join('')}</div>`:`<div class="schedule-wrap"><table class="schedule"><thead><tr><th>Day</th>${[1,2,3,4].map(n=>`<th>Interval ${n}</th>`).join('')}</tr></thead><tbody>${days.map((day,d)=>`<tr><td>${day}</td>${[0,1,2,3].map(n=>`<td><input type="time" aria-label="${day} interval ${n+1} start" name="start${d}_${n}" value="${timeValue(d*16+n*4)}" required><input type="time" aria-label="${day} interval ${n+1} end" name="end${d}_${n}" value="${timeValue(d*16+n*4+2)}" required></td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  dialog('Schedules · '+controllerName(id),`<form id="schedule-form"><div class="columns"><label>List type<select id="schedule-kind">${option('time','Time schedule',holiday?'holiday':'time')}${option('holiday','Holiday list',holiday?'holiday':'time')}</select></label><label>Number<select id="schedule-index">${Array.from({length:max},(_,i)=>option(String(i+1),String(i+1),String(index))).join('')}</select></label></div>${fields}${footer('Save to controller')}</form>`);
  $('#editor').classList.add('wide');
  $('#schedule-kind').addEventListener('change',event=>action(()=>scheduleDialog(id,1,event.target.value==='holiday')));
  $('#schedule-index').addEventListener('change',event=>action(()=>scheduleDialog(id,Number(event.target.value),holiday)));
  $('#schedule-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{
    const form=new FormData(event.target);const values=[];
    if(holiday)for(let i=0;i<32;i++){const value=form.get('date'+i);values.push(...(value?value.split('/').map(Number):[0,0]));}
    else for(let d=0;d<8;d++)for(let n=0;n<4;n++)for(const type of ['start','end'])values.push(...form.get(type+d+'_'+n).split(':').map(Number));
    await api('schedule',{controller_id:id,index,holiday,values});$('#editor').close();notice('Schedule saved and verified.');
  });});
}
function outputDialog(id) {
  const c=state.controllers.find(item=>item.id===id);
  dialog('Open output · '+controllerName(id),`<form id="output-form"><label>Output<select name="relay">${Array.from({length:c.information?.outputs||1},(_,i)=>option(String(i+1),String(i+1),'1')).join('')}</select></label><label>Seconds<input name="seconds" type="number" min="1" max="255" value="3" required></label>${footer('Open')}</form>`);
  $('#output-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=new FormData(event.target);await api('relay',{controller_id:id,relay:Number(f.get('relay')),seconds:Number(f.get('seconds'))});$('#editor').close();notice('Output opened.');});});
}
function presentDialog(id) {
  dialog('Present card · '+controllerName(id),`<form id="present-form"><label>Card number<input name="number" value="${esc(state.cards[0]?.number||'0000000123')}" pattern="[0-9]{1,10}" required></label><label>Reader<input name="reader" type="number" min="1" max="${state.controllers.find(c=>c.id===id)?.information?.readers||1}" value="1" required></label>${footer('Present card')}</form>`);
  $('#present-form').addEventListener('submit',event=>{event.preventDefault();action(async()=>{const f=new FormData(event.target);const result=await api('demo/present',{controller_id:id,number:f.get('number'),reader:Number(f.get('reader'))});$('#editor').close();await load();notice(result.granted?'Access granted.':result.granted===false?'Access denied.':'Card presented.');});});
}
document.addEventListener('click',event=>{
  const target=event.target.closest('[data-action]');if(!target)return;
  const type=target.dataset.action,id=target.dataset.id;
  action(async()=>{
    if(type==='communication'){target.disabled=true;await api('communication',{running:!state.communication?.running});await load();}
    if(type==='connect-controller'){target.disabled=true;await api('probe',{controller_id:id});await api('communication',{running:true,controller_ids:[id]});await load();notice('Connected to '+controllerName(id)+'.');}
    if(type==='settings')return settingsDialog(id);
    if(type==='schedules')return scheduleDialog(id);
    if(type==='open-output')return outputDialog(id);
    if(type==='present-card')return presentDialog(id);
    if(type==='sync-clock'){const result=await api('clock',{controller_id:id});if($('#controller-clock'))$('#controller-clock').textContent=result.clock.replace('T',' ');notice('Clock set to '+result.clock.replace('T',' '));}
    if(type==='search-events'){eventSearch=$('#event-search').value;eventOffset=0;return renderEvents();}
    if(type==='refresh-events')return renderEvents();
    if(type==='events-next'){eventOffset+=100;return renderEvents();}
    if(type==='events-previous'){eventOffset=Math.max(0,eventOffset-100);return renderEvents();}
    if(type==='card-from-event'){cardForm('');$('#card-form input[name="number"]').value=id;}
    if(type==='backup-workspace'){const result=await api('backup',{});notice('Backup saved: '+result.path);}
    if(type==='export-workspace'){
      const result=await api('export-file',{});notice('Export saved: '+result.path);
    }
  }).finally(()=>{if(target.isConnected)target.disabled=false;});
});
function visibleState(value) {
  return JSON.stringify({...value,controllers:value.controllers.map(c=>({...c,last_seen:!!c.last_seen}))});
}
setInterval(()=>{if(!$('#editor').open&&state.communication?.running)action(async()=>{
  const next=await api('state');const changed=visibleState(next)!==visibleState(state);state=next;if(changed)render();
});},3000);
function cardsSnapshotDialog(cards) {
  dialog('Cards on controller',`<div class="panel"><table><thead><tr><th>Card</th><th>Label</th><th>Readers</th></tr></thead><tbody>${cards.map(item=>`<tr><td class="number">${esc(item.number)}</td><td>${esc(state.cards.find(card=>card.number===item.number)?.label||'')}</td><td>${[1,2,3,4].filter(r=>item.rights&(1<<(r-1))).join(', ')||'None'}</td></tr>`).join('')||'<tr><td colspan="3">No cards registered.</td></tr>'}</tbody></table></div><div class="dialog-footer">${button('Close','cancel')}</div>`);
}
