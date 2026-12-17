let ws, generation=0, retry, expiry, ports=new Set(), status={connection:'Disconnected',auth:'Not verified',count:0,error:'',latest:null};
let enabled=true;
function update(p){Object.assign(status,p);chrome.action.setBadgeText({text:status.connection==='Connected'?(status.auth==='Verified'?'ON':'WS'):status.error?'!':''}).catch(()=>{});}
function send(p,d){try{p.postMessage(d);}catch{ports.delete(p);}}
function broadcast(d){for(const p of ports)send(p,d);}
async function connect(){
 const g=++generation;clearTimeout(retry);clearTimeout(expiry);if(ws){ws.close();ws=null;}
 const cfg=await chrome.storage.local.get({token:'',port:8766,overlay:true});if(g!==generation)return;
 enabled=cfg.overlay;broadcast({type:'overlay',enabled});
 if(!cfg.token){update({connection:'Disconnected',auth:'Not verified',error:'Save your token first'});return;}
 if(!Number.isInteger(cfg.port)||cfg.port<1||cfg.port>65535){update({connection:'Disconnected',error:'Invalid port'});return;}
 update({connection:'Connecting',auth:'Not verified',error:''});
 try{const s=new WebSocket(`ws://127.0.0.1:${cfg.port}/`);ws=s;
 expiry=setTimeout(()=>{if(g===generation&&s.readyState===WebSocket.CONNECTING){update({error:'Connection timed out'});s.close();}},5000);
 s.onopen=()=>{if(g!==generation)return;clearTimeout(expiry);update({connection:'Connected',auth:'Waiting for subtitle',error:''});s.send(JSON.stringify({token:cfg.token}));};
 s.onmessage=e=>{if(g!==generation)return;try{const d=JSON.parse(e.data);if(d.type!=='subtitle'||!Number.isSafeInteger(d.segment_id)||!Number.isSafeInteger(d.revision))return;update({auth:'Verified',count:status.count+1,latest:d,error:''});if(enabled)broadcast(d);}catch{update({error:'Invalid subtitle message'});}};
 s.onerror=()=>{if(g===generation)update({error:'WebSocket failed; check server port and configured Origin'});};
 s.onclose=e=>{if(g!==generation)return;clearTimeout(expiry);update({connection:'Disconnected',auth:'Not verified',error:e.code===1008?'Authentication rejected (check token)':status.error||`Connection closed (${e.code})`});broadcast({type:'reset'});retry=setTimeout(connect,2000);};
 }catch(e){update({connection:'Disconnected',error:e.message});retry=setTimeout(connect,2000);}
}
chrome.runtime.onConnect.addListener(p=>{if(p.name!=='subtitle'||!p.sender?.tab)return;ports.add(p);send(p,{type:'overlay',enabled});p.onDisconnect.addListener(()=>ports.delete(p));if(!ws||ws.readyState>=2)connect();});
chrome.runtime.onMessage.addListener((m,s,reply)=>{if(s.tab||s.id!==chrome.runtime.id)return; if(m.type==='status'){reply({...status,tabs:ports.size});return;}if(m.type==='connect'){connect();reply({ok:true});return;}if(m.type==='test'){let n=0;for(const p of ports)if(p.sender?.tab?.id===m.tabId){send(p,{type:'test'});n++;}reply({ok:n>0});return;}});
chrome.storage.onChanged.addListener((changes,area)=>{if(area!=='local')return;if(changes.overlay){enabled=changes.overlay.newValue!==false;broadcast({type:'overlay',enabled});}if(changes.token||changes.port)connect();});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='reconnect'&&(!ws||ws.readyState>=2))connect();});
chrome.alarms.create('reconnect',{periodInMinutes:.5});connect();
