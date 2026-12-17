// LiveTranslate V1.7.4 latency telemetry
// LiveTranslate V1.7.3 dynamic glossary
// LiveTranslate V1.7.1 ASR preview
let ws, generation=0, retry, expiry, ports=new Set(), status={connection:'Disconnected',auth:'Not verified',count:0,error:'',latest:null,source:null};
let enabled=true;

// Keep measurements local, bounded per reporting tab; never store subtitle text.
const ltPageMetrics=new Map();
function ltReceiveMetric(p,m){
 const id=p.sender?.tab?.id;if(m?.type!=='lt-latency'||!Number.isInteger(id)||!Number.isFinite(m.age)||m.age<0||m.age>60000||!Number.isFinite(m.dom)||m.dom<0||m.dom>60000)return;
 if(!ltPageMetrics.has(id)){if(ltPageMetrics.size>=32)ltPageMetrics.delete(ltPageMetrics.keys().next().value);ltPageMetrics.set(id,{age:[],dom:[]});}
 const x=ltPageMetrics.get(id);for(const k of ['age','dom']){x[k].push(m[k]);if(x[k].length>200)x[k].shift();}
}
function ltStats(values){if(!values?.length)return null;const a=[...values].sort((x,y)=>x-y),n=a.length;return {n,latest:values[n-1],mean:a.reduce((x,y)=>x+y,0)/n,p50:a[Math.ceil(n*.5)-1],p95:a[Math.ceil(n*.95)-1],max:a[n-1]};}
function ltPageStats(id){const x=ltPageMetrics.get(id);return x?{publish_to_dom:ltStats(x.age),dom_update:ltStats(x.dom)}:{};}

function update(p){Object.assign(status,p);chrome.action.setBadgeText({text:status.connection==='Connected'?(status.auth==='Verified'?'ON':'WS'):status.error?'!':''}).catch(()=>{});}
function send(p,d){try{p.postMessage(d);}catch{ports.delete(p);}}
function broadcast(d){for(const p of ports)send(p,d);}
async function connect(){
 const g=++generation;clearTimeout(retry);clearTimeout(expiry);if(ws){ws.close();ws=null;}
 const cfg=await chrome.storage.local.get({token:'',port:8766,overlay:true});if(g!==generation)return;
 enabled=cfg.overlay;broadcast({type:'overlay',enabled});
 if(!cfg.token){update({connection:'Disconnected',auth:'Not verified',error:'Save your token first'});return;}
 if(!Number.isInteger(cfg.port)||cfg.port<1||cfg.port>65535){update({connection:'Disconnected',error:'Invalid port'});return;}
 update({connection:'Connecting',auth:'Not verified',source:null,error:''});
 try{const s=new WebSocket(`ws://127.0.0.1:${cfg.port}/`);ws=s;
 expiry=setTimeout(()=>{if(g===generation&&s.readyState===WebSocket.CONNECTING){update({error:'Connection timed out'});s.close();}},5000);
 s.onopen=()=>{if(g!==generation)return;clearTimeout(expiry);update({connection:'Connected',auth:'Waiting for subtitle',error:''});s.send(JSON.stringify({token:cfg.token}));};
 s.onmessage=e=>{if(g!==generation)return;try{const d=JSON.parse(e.data);if(d.type==='auth_ok'){update({auth:'Verified'});return;}if(d.type==='source_status'){update({source:d});return;}if(d.type!=='subtitle'||!Number.isSafeInteger(d.segment_id)||!Number.isSafeInteger(d.revision))return;if(d.state==='asr_partial'||d.state==='asr_clear'){if(enabled)broadcast(d);return;}update({auth:'Verified',count:status.count+1,latest:d,error:''});if(enabled)broadcast(d);}catch{update({error:'Invalid subtitle message'});}};
 s.onerror=()=>{if(g===generation)update({error:'WebSocket failed; check server port and configured Origin'});};
 s.onclose=e=>{if(g!==generation)return;clearTimeout(expiry);update({connection:'Disconnected',auth:'Not verified',source:null,error:e.code===1008?'Authentication rejected (check token)':status.error||`Connection closed (${e.code})`});ltPageMetrics.clear();broadcast({type:'reset'});retry=setTimeout(connect,2000);};
 }catch(e){update({connection:'Disconnected',error:e.message});retry=setTimeout(connect,2000);}
}
chrome.runtime.onConnect.addListener(p=>{if(p.name!=='subtitle'||!p.sender?.tab)return;ports.add(p);send(p,{type:'overlay',enabled});p.onMessage.addListener(m=>ltReceiveMetric(p,m));p.onDisconnect.addListener(()=>{ports.delete(p);ltPageMetrics.delete(p.sender?.tab?.id);});if(!ws||ws.readyState>=2)connect();});
chrome.runtime.onMessage.addListener((m,s,reply)=>{if(s.tab||s.id!==chrome.runtime.id)return; if(m.type==='status'){reply({...status,tabs:ports.size});return;}if(m.type==='latency-page'){reply(ltPageStats(m.tabId));return;}if(m.type==='connect'){connect();reply({ok:true});return;}if(m.type==='test'){let n=0;for(const p of ports)if(p.sender?.tab?.id===m.tabId){send(p,{type:'test'});n++;}reply({ok:n>0});return;}});
chrome.storage.onChanged.addListener((changes,area)=>{if(area!=='local')return;if(changes.overlay){enabled=changes.overlay.newValue!==false;broadcast({type:'overlay',enabled});}if(changes.token||changes.port)connect();});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='reconnect'&&(!ws||ws.readyState>=2))connect();});
chrome.alarms.create('reconnect',{periodInMinutes:.5});connect();

let audioBusy=false;
async function audioRequest(m){
 const contexts=await chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT'],documentUrls:[chrome.runtime.getURL('offscreen.html')]});
 if(m.type==='audio-status'&&!contexts.length)return {state:'Idle',frames:0,rms:0,error:''};
 if(m.type==='audio-stop'&&!contexts.length)return {ok:true};
 if(m.type==='audio-start'){
  if(audioBusy)throw Error('Capture request in progress');audioBusy=true;
  try{
   const [tab]=await chrome.tabs.query({active:true,currentWindow:true});if(!tab?.id)throw Error('No active tab');
   if(!/^https:\/\/www\.(youtube\.com|twitch\.tv)\//.test(tab.url||''))throw Error('Open YouTube or Twitch first');
   if(!contexts.length)await chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'Capture selected tab audio for local subtitles'});
   const cfg=await chrome.storage.local.get({token:'',port:8766});
   if(typeof cfg.token!=='string'||!cfg.token)throw Error('Save token first');
   if(!Number.isInteger(cfg.port)||cfg.port<1||cfg.port>65535)throw Error('Invalid port');
   let channel='';
   try{const info=await chrome.tabs.sendMessage(tab.id,{type:'lt-channel',url:tab.url});if(typeof info?.channel==='string'&&info.channel.length<=100)channel=info.channel;}catch{}
   if((await chrome.tabs.get(tab.id)).url!==tab.url)throw Error('Tab changed; start again');
   const streamId=await chrome.tabCapture.getMediaStreamId({targetTabId:tab.id});
   const result=await chrome.runtime.sendMessage({target:'audio-offscreen',type:m.type,streamId,tabId:tab.id,tabTitle:tab.title||'Selected tab',channel,cfg:{token:cfg.token,port:cfg.port}});
   if(result?.ok){
    let unchanged=false;try{unchanged=(await chrome.tabs.get(tab.id)).url===tab.url;}catch{}
    if(!unchanged){await chrome.runtime.sendMessage({target:'audio-offscreen',type:'audio-stop'}).catch(()=>{});throw Error('Tab changed; start again');}
   }
   return result;
  }finally{audioBusy=false;}
 }
 return await chrome.runtime.sendMessage({target:'audio-offscreen',type:m.type});
}
chrome.runtime.onMessage.addListener((m,s,reply)=>{if(s.id!==chrome.runtime.id||s.tab||m.target!=='audio-worker')return;audioRequest(m).then(reply,e=>reply({ok:false,error:e.message}));return true;});

async function stopNavigatingTab(tabId){
 try{const a=await audioRequest({type:'audio-status'});if(a.tabId===tabId)await audioRequest({type:'audio-stop'});}catch{}
}
chrome.tabs.onUpdated.addListener((id,change)=>{if(change.status==='loading'||change.url)stopNavigatingTab(id);});
chrome.tabs.onRemoved.addListener(id=>stopNavigatingTab(id));
