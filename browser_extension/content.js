// LiveTranslate V1.7.4 latency telemetry
// LiveTranslate V1.7.3 dynamic glossary
// LiveTranslate V1.7.2 subtitle stabilization
// LiveTranslate V1.7.1 ASR preview
let port,retry,host,root,original,translated,timer,latest=-1,revision=-1,enabled=true,dead=false;
let appearance={...APPEARANCE_DEFAULTS}, lastShown=0;
let preview,previewTimer,previewRaw='';
// Display-only exact suffix/prefix overlap. Never alter committed text or ASR.
function previewTail(previous,next){
 const a=Array.from(previous||''),b=Array.from(next||'');
 for(let n=Math.min(a.length,b.length,160);n>=8;n--){
  const prefix=b.slice(0,n).join('');
  if(!(/[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}]/u.test(prefix))&&n<12)continue;
  if(a.slice(-n).join('')===prefix)return b.slice(n).join('').trimStart();
 }
 return next;
}
function renderPreview(){if(preview){const text=previewTail(original?.textContent||'',previewRaw);if(preview.textContent!==text)preview.textContent=text;}}
function resetPreview(){clearPreview();}
function clearPreview(){clearTimeout(previewTimer);previewRaw='';if(preview)preview.textContent='';}
function showPreview(text){if(!mount())return;previewRaw=text;renderPreview();clearTimeout(previewTimer);previewTimer=setTimeout(clearPreview,Math.max(5000,appearance.duration*1000));}
function clear(){clearTimeout(timer);lastShown=0;if(host){original.textContent='';translated.textContent='';translated.classList.remove('waiting');}}
function valid(){try{return !!chrome.runtime.id;}catch{return false;}}
function scheduleHide(){clearTimeout(timer);if(lastShown){const remaining=appearance.duration*1000-(Date.now()-lastShown);if(remaining<=0)clear();else timer=setTimeout(clear,remaining);}}
function applyAppearance(){if(!host)return;for(const [k,v] of Object.entries({font:appearance.font+'px',bottom:appearance.bottom+'%',width:appearance.width+'%',background:`rgba(0,0,0,${appearance.opacity/100})`}))host.style.setProperty('--lt-'+k,v);original.hidden=appearance.mode==='zh';preview.hidden=appearance.mode==='zh';translated.hidden=appearance.mode==='ja';if(appearance.mode!=='dual')translated.classList.remove('waiting');scheduleHide();}
function mount(){
 const video=[...document.querySelectorAll('video')].filter(v=>v.getBoundingClientRect().width>0).sort((a,b)=>b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight)[0];if(!video)return false;
 const player=document.fullscreenElement||video.closest('#movie_player,[data-a-target="video-player"]')||video.parentElement;if(!player||player.tagName==='VIDEO')return false;
 if(!host){document.getElementById('livetranslate-subtitle')?.remove();host=document.createElement('div');host.id='livetranslate-subtitle';root=host.attachShadow({mode:'closed'});const style=document.createElement('style');style.textContent=`
 :host{all:initial;position:absolute;bottom:var(--lt-bottom,12%);left:50%;transform:translateX(-50%);width:var(--lt-width,80%);max-width:95%;box-sizing:border-box;z-index:2147483647;pointer-events:none;text-align:center;color:white;font:600 var(--lt-font,22px)/1.35 sans-serif;text-shadow:0 2px 3px black,1px 0 black,-1px 0 black;white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;}
 .line{display:block;width:fit-content;max-width:100%;box-sizing:border-box;margin:2px auto;padding:2px 7px;border-radius:4px;background:var(--lt-background,rgba(0,0,0,.35));white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;line-break:strict;}
 .source{font-size:.78em}.preview{font-size:.78em;color:#ffe3a3;font-style:italic;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}.line.waiting:empty:not([hidden]){display:block!important;visibility:hidden;min-height:1.35em;padding:2px 7px;width:1px}.line[hidden]{display:none!important}.preview:not(:empty)::before{content:"… "}.line:empty,.line[hidden]{display:none!important}`;original=document.createElement('div');original.className='line source';translated=document.createElement('div');translated.className='line';preview=document.createElement('div');preview.className='line preview';root.append(style,preview,original,translated);applyAppearance();}
 if(host.parentElement!==player)player.append(host);return true;
}
function show(a,b,state='final'){if(!mount())return false;if(original.textContent!==a)original.textContent=a;if(translated.textContent!==b)translated.textContent=b;translated.classList.toggle('waiting',!!a&&!b&&(state==='source'||state==='streaming')&&appearance.mode==='dual');renderPreview();lastShown=Date.now();scheduleHide();return true;}
function reconnect(){clearTimeout(retry);if(!valid()){dead=true;clear();clearPreview();host?.remove();return;}retry=setTimeout(connect,2000);}
function connect(){if(dead||!valid())return;try{port=chrome.runtime.connect({name:'subtitle'});port.onMessage.addListener(d=>{if(d.type==='overlay'){enabled=d.enabled;if(!enabled){clear();clearPreview();}return;}if(d.type==='reset'){latest=revision=-1;clear();resetPreview();return;}if(d.type==='test'){show('\u30c6\u30b9\u30c8','LiveTranslate overlay OK');return;}if(!enabled||d.type!=='subtitle'||!Number.isSafeInteger(d.segment_id)||!Number.isSafeInteger(d.revision))return;if(d.state==='asr_partial'||d.state==='asr_clear'){if(d.state==='asr_clear')clearPreview();else showPreview(d.source||'');return;}if(d.segment_id<latest||(d.segment_id===latest&&d.revision<=revision))return;const started=performance.now();if(show(d.source||'',d.translation||'',d.state)){latest=d.segment_id;revision=d.revision;if(d.state==='final'&&d.translation&&Number.isFinite(d.published_ms)){const age=Date.now()-d.published_ms;try{port.postMessage({type:'lt-latency',age,dom:performance.now()-started});}catch{}}}});port.onDisconnect.addListener(()=>{if(valid())void chrome.runtime.lastError;latest=revision=-1;clear();resetPreview();reconnect();});}catch{reconnect();}}
chrome.storage.onChanged.addListener((changes,area)=>{if(area==='local'&&changes.appearance){appearance=normalizeAppearance(changes.appearance.newValue);applyAppearance();}});
chrome.storage.local.get('appearance').then(s=>{appearance=normalizeAppearance(s.appearance);applyAppearance();}).catch(()=>{});
document.addEventListener('fullscreenchange',()=>{if(host)mount();});connect();


// Only read the selected video's own channel metadata. No title guessing.
function ltChannel(requestUrl){
 try{
  const requested=new URL(requestUrl), current=new URL(location.href);
  if(requested.origin!=='https://www.youtube.com'||current.origin!==requested.origin||requested.pathname!=='/watch'||current.pathname!=='/watch')return '';
  const id=requested.searchParams.get('v');if(!id||current.searchParams.get('v')!==id)return '';
  const watch=[...document.querySelectorAll('ytd-watch-flexy[video-id]')].find(e=>e.getAttribute('video-id')===id);
  if(!watch)return '';
  const owner=watch.querySelector('ytd-watch-metadata #owner, ytd-video-owner-renderer');
  if(!owner)return '';
  const keys=[];
  for(const a of owner.querySelectorAll('a[href]')){
   const u=new URL(a.getAttribute('href'),location.origin);if(u.origin!==current.origin)continue;
   const p=decodeURIComponent(u.pathname).replace(/\/$/,'');
   if(/^\/channel\/UC[A-Za-z0-9_-]{22}$/.test(p))keys.push('youtube:'+p.slice(9));
   else if(/^\/@[\p{L}\p{N}_.-]{3,30}$/u.test(p))keys.push('youtube:'+p.slice(1).toLowerCase());
  }
  return keys.find(k=>k.startsWith('youtube:UC'))||keys[0]||'';
 }catch{return '';}
}
chrome.runtime.onMessage.addListener((m,s,reply)=>{
 if(s.id!==chrome.runtime.id||m?.type!=='lt-channel')return;
 reply({channel:ltChannel(m.url)});
});
