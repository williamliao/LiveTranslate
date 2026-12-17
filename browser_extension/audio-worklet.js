class PCM16 extends AudioWorkletProcessor {
  constructor(){super();this.phase=0;this.sum=0;this.weight=0;this.buffer=new Int16Array(512);this.index=0;}
  process(inputs){const channels=inputs[0];if(!channels?.length)return true;
    const ratio=sampleRate/16000;
    for(let i=0;i<channels[0].length;i++){
      let v=0;for(const c of channels)v+=c[i]||0;v/=channels.length;
      let left=1;
      while(left>1e-8){const take=Math.min(left,ratio-this.phase);this.sum+=v*take;this.weight+=take;this.phase+=take;left-=take;
        if(this.phase>=ratio-1e-8){const x=Math.max(-1,Math.min(1,this.sum/this.weight));this.buffer[this.index++]=x<0?Math.round(x*32768):Math.round(x*32767);this.phase=0;this.sum=0;this.weight=0;
          if(this.index===512){this.port.postMessage(this.buffer.buffer,[this.buffer.buffer]);this.buffer=new Int16Array(512);this.index=0;}}
      }
    }return true;
  }
}
registerProcessor('pcm16',PCM16);
