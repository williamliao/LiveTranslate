// LiveTranslate V1.7.3 dynamic glossary
const el=id=>document.getElementById(id);
const msg=s=>el('message').textContent=s;
async function request(m){return chrome.runtime.sendMessage(m);}
async function refresh(){try{const s=await request({type:'status'});el('connection').textContent=s.connection;el('backendSource').textContent=s.source?(s.source.pending?'Switching...':!s.source.running?'Stopped':s.source.mode==='browser'?'Browser tab':'WASAPI'):'Unknown';el('backendSource').title=s.source?.error||'';el('glossaryProfile').textContent=s.source?.glossary_mode?`${s.source.glossary_mode}: ${(s.source.glossary_files||[]).join(', ')||'(none)'}`:'--';el('glossaryChannel').textContent=s.source?.glossary_channel||'No channel detected';el('auth').textContent=s.auth;el('count').textContent=`${s.count} / ${s.tabs}`;el('error').textContent=s.error;el('source').textContent=s.latest?.source||'';el('translation').textContent=s.latest?.translation||'';el('connection').style.color=s.connection==='Connected'?'#4ade80':'#fbbf24';}catch(e){el('error').textContent=e.message;}}
async function init(){el('origin').textContent=chrome.runtime.getURL('').replace(/\/$/,'');const s=await chrome.storage.local.get({token:'',port:8766,overlay:true});el('token').value=s.token;el('port').value=s.port;el('overlay').checked=s.overlay;
 el('save').onclick=async()=>{try{const token=el('token').value.trim(),port=Number(el('port').value);if(token.length<32||!Number.isInteger(port)||port<1||port>65535){msg('Invalid token or port');return;}await chrome.storage.local.set({token,port});await request({type:'connect'});msg('Saved. Connecting...');}catch(e){msg(e.message);}};
 el('connect').onclick=async()=>{try{await request({type:'connect'});msg('Testing saved settings...');}catch(e){msg(e.message);}};
 el('overlay').onchange=()=>chrome.storage.local.set({overlay:el('overlay').checked}).catch(e=>msg(e.message));
 el('test').onclick=async()=>{try{const [tab]=await chrome.tabs.query({active:true,currentWindow:true});const r=await request({type:'test',tabId:tab?.id});msg(r.ok?'Test sent to current page':'No content script. Open or refresh YouTube/Twitch.');}catch(e){msg(e.message);}};
 await initAppearance(); refresh();setInterval(refresh,500);}
init().catch(e=>msg(e.message));

async function initAppearance(){
 const stored=await chrome.storage.local.get('appearance');
 const keys=Object.keys(APPEARANCE_DEFAULTS);
 const units={font:'px',bottom:'%',width:'%',opacity:'%',duration:' s'};
 function render(a){
  for(const k of keys){el(k).value=a[k];if(units[k])el(k+'Value').textContent=a[k]+units[k];}
  const src=el('previewSource'),tl=el('previewTranslation');
  src.textContent='もう一回、猫カフェの前だ。';
  tl.textContent='再來一次，在貓咪咖啡廳前面。';
  for(const n of [src,tl]){n.style.maxWidth='100%';n.style.backgroundColor=`rgba(0,0,0,${a.opacity/100})`;n.style.padding='2px 5px';n.style.boxSizing='border-box';}
  el('previewLines').style.width=a.width+'%';el('previewLines').style.bottom=a.bottom+'%';src.style.fontSize=a.font*.78*.7+'px';tl.style.fontSize=a.font*.7+'px';src.hidden=a.mode==='zh';tl.hidden=a.mode==='ja';
 }
 let a=normalizeAppearance(stored.appearance);render(a);
 for(const k of keys)el(k).addEventListener('input',()=>{a=normalizeAppearance({...a,[k]:k==='mode'?el(k).value:Number(el(k).value)});render(a);chrome.storage.local.set({appearance:a}).catch(e=>msg(e.message));});
 el('resetAppearance').onclick=()=>{a={...APPEARANCE_DEFAULTS};render(a);chrome.storage.local.set({appearance:a}).catch(e=>msg(e.message));};
}

async function audioRequest(type){return chrome.runtime.sendMessage({target:'audio-worker',type});}
let audioPending=false, lastAudio=null, polling=false;
function renderAudio(a){
 lastAudio=a;
 el('audioState').textContent=`${a.state||'Unknown'} | TX: ${a.frames||0} | RMS: ${(a.rms||0).toFixed(3)}`;
 el('audioTab').textContent=a.tabId!=null?(a.tabTitle||'Selected tab'):'';
 el('audioRx').textContent=a.received==null?'--':String(a.received);
 el('audioMeter').value=Math.min(1,Math.max(0,(a.rms||0)*4));
 el('audioError').textContent=a.error||'';
 const active=Boolean(a.starting)||['Connecting','Capturing'].includes(a.state);
 el('audioStart').disabled=audioPending||active;
 el('audioStop').disabled=audioPending||!active;
}
async function refreshAudio(){if(polling)return;polling=true;try{const a=await audioRequest('audio-status');if(!a||a.ok===false)throw Error(a?.error||'No status');renderAudio(a);}catch(e){el('audioError').textContent=e.message;}finally{polling=false;}}
async function audioCommand(type){if(audioPending)return;audioPending=true;if(lastAudio)renderAudio(lastAudio);else{el('audioStart').disabled=true;el('audioStop').disabled=true;}try{const a=await audioRequest(type);msg(a?.ok?(type==='audio-start'?'Tab audio started':'Tab audio stopped'):(a?.error||'Request failed'));}catch(e){msg(e.message);}finally{audioPending=false;if(lastAudio)renderAudio(lastAudio);await refreshAudio();}}
el('audioStart').onclick=()=>audioCommand('audio-start');
el('audioStop').onclick=()=>audioCommand('audio-stop');
refreshAudio();setInterval(refreshAudio,750);

;document.getElementById('appVersion').textContent = chrome.runtime.getManifest().version;
