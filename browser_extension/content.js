let port,retry,host,root,original,translated,timer,latest=-1,revision=-1,enabled=true,dead=false;
let appearance={...APPEARANCE_DEFAULTS}, lastShown=0;
function clear(){clearTimeout(timer);lastShown=0;if(host){original.textContent='';translated.textContent='';}}
function valid(){try{return !!chrome.runtime.id;}catch{return false;}}
function scheduleHide(){clearTimeout(timer);if(lastShown){const remaining=appearance.duration*1000-(Date.now()-lastShown);if(remaining<=0)clear();else timer=setTimeout(clear,remaining);}}
function applyAppearance(){if(!host)return;for(const [k,v] of Object.entries({font:appearance.font+'px',bottom:appearance.bottom+'%',width:appearance.width+'%',background:`rgba(0,0,0,${appearance.opacity/100})`}))host.style.setProperty('--lt-'+k,v);original.hidden=appearance.mode==='zh';translated.hidden=appearance.mode==='ja';scheduleHide();}
function mount(){
 const video=[...document.querySelectorAll('video')].filter(v=>v.getBoundingClientRect().width>0).sort((a,b)=>b.clientWidth*b.clientHeight-a.clientWidth*a.clientHeight)[0];if(!video)return false;
 const player=document.fullscreenElement||video.closest('#movie_player,[data-a-target="video-player"]')||video.parentElement;if(!player||player.tagName==='VIDEO')return false;
 if(!host){document.getElementById('livetranslate-subtitle')?.remove();host=document.createElement('div');host.id='livetranslate-subtitle';root=host.attachShadow({mode:'closed'});const style=document.createElement('style');style.textContent=`
 :host{all:initial;position:absolute;bottom:var(--lt-bottom,12%);left:50%;transform:translateX(-50%);width:var(--lt-width,80%);max-width:95%;box-sizing:border-box;z-index:2147483647;pointer-events:none;text-align:center;color:white;font:600 var(--lt-font,22px)/1.35 sans-serif;text-shadow:0 2px 3px black,1px 0 black,-1px 0 black;white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;}
 .line{display:block;width:fit-content;max-width:100%;box-sizing:border-box;margin:2px auto;padding:2px 7px;border-radius:4px;background:var(--lt-background,rgba(0,0,0,.35));white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal;line-break:strict;}
 .source{font-size:.78em}.line:empty,.line[hidden]{display:none!important}`;original=document.createElement('div');original.className='line source';translated=document.createElement('div');translated.className='line';root.append(style,original,translated);applyAppearance();}
 if(host.parentElement!==player)player.append(host);return true;
}
function show(a,b){if(!mount())return false;original.textContent=a;translated.textContent=b;lastShown=Date.now();scheduleHide();return true;}
function reconnect(){clearTimeout(retry);if(!valid()){dead=true;clear();host?.remove();return;}retry=setTimeout(connect,2000);}
function connect(){if(dead||!valid())return;try{port=chrome.runtime.connect({name:'subtitle'});port.onMessage.addListener(d=>{if(d.type==='overlay'){enabled=d.enabled;if(!enabled)clear();return;}if(d.type==='reset'){latest=revision=-1;clear();return;}if(d.type==='test'){show('\u30c6\u30b9\u30c8','LiveTranslate overlay OK');return;}if(!enabled||d.type!=='subtitle'||!Number.isSafeInteger(d.segment_id)||!Number.isSafeInteger(d.revision))return;if(d.segment_id<latest||(d.segment_id===latest&&d.revision<=revision))return;if(show(d.source||'',d.translation||'')){latest=d.segment_id;revision=d.revision;}});port.onDisconnect.addListener(()=>{if(valid())void chrome.runtime.lastError;latest=revision=-1;reconnect();});}catch{reconnect();}}
chrome.storage.onChanged.addListener((changes,area)=>{if(area==='local'&&changes.appearance){appearance=normalizeAppearance(changes.appearance.newValue);applyAppearance();}});
chrome.storage.local.get('appearance').then(s=>{appearance=normalizeAppearance(s.appearance);applyAppearance();}).catch(()=>{});
document.addEventListener('fullscreenchange',()=>{if(host)mount();});connect();
