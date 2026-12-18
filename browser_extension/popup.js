// V1.8.5 reliability
// V1.8.3 Realtime1 glossary
// V1.8.2 Realtime1 preview
// V1.8.1 bilingual
// LiveTranslate V1.8.0 Realtime1 direct mode
// LiveTranslate V1.7.5 tab isolation
// LiveTranslate V1.7.4 latency telemetry
// LiveTranslate V1.7.3 dynamic glossary
const el=id=>document.getElementById(id);
const msg=s=>el('message').textContent=s;

let ltBackendMetrics={},ltPage={},ltPageTab=null,ltSkip=0,ltPolling=false;
let ltPipeline='unknown',ltReasons={},ltPreviewReasons={};
const ltLabels={rt1_queue:'Realtime1 queue',rt1_call:'Realtime1 call',rt1_preview_queue:'Preview queue',rt1_preview_call:'Preview call',asr_final_queue:'ASR final queue',asr_interim_queue:'ASR preview queue',asr_final:'ASR final call',asr_interim:'ASR preview call',tl_queue:'TL queue',tl_first_text:'TL first text',tl_total:'TL complete',tl_queue_to_final:'TL queue→final',publish_to_dom:'Publish→DOM',dom_update:'DOM update'};
function ltRender(){const body=el('ltLatencyRows');body.replaceChildren();const all={...ltBackendMetrics,...ltPage};for(const [key,label] of Object.entries(ltLabels)){const row=all[key];if(!row)continue;const tr=document.createElement('tr');for(const value of [label,row.n,row.latest,row.p50,row.p95,row.mean,row.max]){const td=document.createElement('td');td.textContent=typeof value==='number'?String(Math.round(value*10)/10):String(value??'--');if(value===label)td.style.textAlign='left';tr.append(td);}body.append(tr);}el('ltLatencyNote').textContent=`${ltPipeline==='realtime1_bilingual'?'Realtime1 bilingual | ':ltPipeline==='realtime1'?'Realtime1 direct | ':ltPipeline==='cascade'?'ASR + LLM | ':''}Skipped TL: ${ltSkip} | Browser: ${ltPageTab==null?'no captured tab':'captured tab only'}`;const fmt=o=>Object.entries(o).map(([k,v])=>`${k}:${v}`).join(', ');if(Object.keys(ltReasons).length)el('ltLatencyNote').textContent+=` | Final drops: ${fmt(ltReasons)}`;if(Object.keys(ltPreviewReasons).length)el('ltLatencyNote').textContent+=` | Preview drops: ${fmt(ltPreviewReasons)}`;}
async function ltPollPage(){if(ltPolling)return;ltPolling=true;try{const a=await audioRequest('audio-status');ltPageTab=a?.state==='Capturing'?a.tabId:null;ltPage=ltPageTab==null?{}:await request({type:'latency-page',tabId:ltPageTab})||{};}catch{ltPage={};ltPageTab=null;}finally{ltPolling=false;ltRender();}}

async function request(m){return chrome.runtime.sendMessage(m);}
async function refresh(){try{const s=await request({type:'status'});el('connection').textContent=s.connection;el('subtitleRoute').textContent=s.subtitleRoute==='all'?'All supported tabs':Number.isInteger(s.subtitleRoute)?'Captured tab only':'Waiting / none';ltPipeline=s.source?.pipeline_mode||'unknown';ltBackendMetrics=s.source?.latency?.metrics||{};ltSkip=s.source?.latency?.skipped||0;ltReasons=s.source?.latency?.skip_reasons||{};ltPreviewReasons=s.source?.latency?.preview_skip_reasons||{};ltRender();el('backendSource').textContent=s.source?(s.source.pending?'Switching...':!s.source.running?'Stopped':s.source.mode==='browser'?'Browser tab':'WASAPI'):'Unknown';el('backendSource').title=s.source?.error||'';const g=s.source?.rt1_glossary_hints;const profile=s.source?.glossary_mode?`${s.source.glossary_mode}: ${(s.source.glossary_files||[]).join(', ')||'(none)'}`:'--';el('glossaryProfile').textContent=['realtime1','realtime1_bilingual'].includes(ltPipeline)?`${profile} | hints F:${g?.final??'--'} P:${g?.preview??'--'}`:profile;el('glossaryChannel').textContent=s.source?.glossary_channel||'No channel detected';el('auth').textContent=s.auth;el('count').textContent=`${s.count} / ${s.tabs}`;el('error').textContent=s.error;el('source').textContent=s.latest?.source||'';el('translation').textContent=s.latest?.translation||'';el('connection').style.color=s.connection==='Connected'?'#4ade80':'#fbbf24';}catch(e){el('error').textContent=e.message;}}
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

ltPollPage();setInterval(ltPollPage,1000);
