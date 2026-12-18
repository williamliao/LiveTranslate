// LiveTranslate V1.7.5 tab isolation
// LiveTranslate V1.7.3 dynamic glossary
let stream,ctx,ws,node,starting=false,state='Idle',error='',frames=0,rms=0,tabId=null,cancelled=false,received=0,tabTitle="",watchdog=null,lastFrame=0,lastRx=0;
let ltSession=null; // V1.8.5 reliability
async function stop(reason=''){
 chrome.runtime.sendMessage({type:'lt-capture-ended',capture_session:ltSession}).catch(()=>{});ltSession=null;
 state='Stopping';
 clearInterval(watchdog);watchdog=null;
 const socket=ws;ws=null;if(socket)socket.close();
 if(node){node.port.onmessage=null;node.disconnect();node=null;}
 if(stream){stream.getTracks().forEach(t=>t.stop());stream=null;}
 if(ctx){const c=ctx;ctx=null;await c.close().catch(()=>{});}
 state=reason?'Error':'Idle';error=reason;tabId=null;
}
async function start(m){
 if(starting||stream)throw Error('Already capturing or starting');starting=true;cancelled=false;tabId=m.tabId;tabTitle=m.tabTitle||'Selected tab';received=0;frames=0;rms=0;error='';state='Connecting';
 try{
  const cfg=m.cfg;
  if(!cfg||typeof cfg.token!=='string'||!cfg.token)throw Error('Audio configuration missing; save settings first');
  if(!Number.isInteger(cfg.port)||cfg.port<1||cfg.port>65535)throw Error('Invalid audio server port');
  const s=new WebSocket(`ws://127.0.0.1:${cfg.port}/audio`);ws=s;
  await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('Audio handshake timed out')),5000);const done=(e)=>{clearTimeout(timer);e?reject(e):resolve();};s.onopen=()=>s.send(JSON.stringify({token:cfg.token,channel:m.channel||''}));s.onmessage=e=>{try{const d=JSON.parse(e.data);if(d.type==='audio_ready'){if(typeof d.capture_session!=='string'||!/^[a-f0-9]{32}$/.test(d.capture_session)){done(Error('Capture session missing; update backend'));return;}ltSession=d.capture_session;done();}}catch{}};s.onerror=()=>done(Error('Audio WebSocket failed'));s.onclose=e=>done(Error(e.reason||`Audio closed ${e.code}`));});
  s.onmessage=e=>{try{const d=JSON.parse(e.data);if(ws===s&&d.type==='audio_stats'&&Number.isSafeInteger(d.frames)){received=d.frames;lastRx=Date.now();}}catch{}};
  s.onclose=e=>{if(ws===s)stop(e.code===1000&&e.reason==='Audio source changed'?'':e.reason||`Audio closed ${e.code}`);};s.onerror=()=>{if(ws===s)stop('Audio connection failed');};
  stream=await navigator.mediaDevices.getUserMedia({audio:{mandatory:{chromeMediaSource:'tab',chromeMediaSourceId:m.streamId}},video:false});
  if(ws!==s||cancelled)throw Error('Audio capture cancelled or server disconnected');
  ctx=new AudioContext();const source=ctx.createMediaStreamSource(stream);source.connect(ctx.destination); // restore tab playback
  await ctx.audioWorklet.addModule('audio-worklet.js');node=new AudioWorkletNode(ctx,'pcm16');const mute=ctx.createGain();mute.gain.value=0;source.connect(node);node.connect(mute);mute.connect(ctx.destination);
  node.port.onmessage=e=>{if(ws!==s||s.readyState!==WebSocket.OPEN)return;if(s.bufferedAmount>32768){stop('Audio network backlog');return;}const a=new Int16Array(e.data);let sum=0;for(const v of a)sum+=(v/32768)**2;rms=Math.sqrt(sum/a.length);s.send(e.data);frames++;lastFrame=Date.now();};
  stream.getTracks().forEach(t=>t.addEventListener('ended',()=>stop('Tab capture ended'),{once:true}));await ctx.resume();if(cancelled||ws!==s)throw Error('Audio capture cancelled');state='Capturing';lastFrame=lastRx=Date.now();watchdog=setInterval(()=>{if(state!=='Capturing'||ws!==s)return;const now=Date.now();if(now-lastFrame>5000)stop('Audio frames stalled; start tab audio again');else if(now-lastRx>8000)stop('Python RX stalled; start tab audio again');},1000);
 }catch(e){await stop(e.message);throw e;}finally{starting=false;}
}
chrome.runtime.onMessage.addListener((m,s,reply)=>{if(s.id!==chrome.runtime.id||s.tab||m.target!=='audio-offscreen')return;if(m.type==='audio-status'){reply({state,error,frames,rms,tabId,tabTitle,received,starting,capture_session:ltSession});return;}if(m.type==='audio-start'){start(m).then(()=>reply({ok:true,capture_session:ltSession}),e=>reply({ok:false,error:e.message}));return true;}if(m.type==='audio-stop'){if(starting){cancelled=true;reply({ok:true});return;}stop().then(()=>reply({ok:true}));return true;}});
