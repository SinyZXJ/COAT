/* Deterministic audio-graph tests; these do not measure hardware latency. */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function recorder() {
  const messages = [];
  let Processor;
  class AudioWorkletProcessor {
    constructor() { this.port = {postMessage: message => messages.push(message)}; }
  }
  const context = vm.createContext({AudioWorkletProcessor, Float32Array, Math,
    Number, sampleRate:48000, currentFrame:0,
    registerProcessor: (name, constructor) => { Processor = constructor; }});
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../coat/web/recorder-worklet.js'),'utf8'),context);
  const instance = new Processor();
  return {messages, instance, context, arm(start,length) {
    instance.port.onmessage({data:{type:'arm',startFrame:start,length}});
  }, block(start,size,missing=false) {
    context.currentFrame=start;
    const left=Float32Array.from({length:size},(_,i)=>(start+i)/1000);
    const right=Float32Array.from({length:size},(_,i)=>(start+i)/2000);
    const output=new Float32Array(size).fill(1);
    instance.process(missing?[[]]:[[left,right]],[[output]]);
    assert.ok(output.every(value=>value===0),'microphone monitoring stays off');
  }};
}

test('captures exactly the requested non-block-aligned interval with variable quantum sizes',()=>{
  const r=recorder(); r.arm(37,333);
  r.block(0,128); r.block(128,64); r.block(192,256); r.block(448,128);
  const completed=r.messages.filter(m=>m.type==='complete');
  assert.equal(completed.length,1);
  const take=completed[0];
  assert.equal(take.startFrame,37); assert.equal(take.length,333);
  for(let n=0;n<333;n++) assert.ok(Math.abs(take.samples[n]-(37+n)*0.00075)<0.000001);
  assert.equal(r.messages.filter(m=>m.type==='error').length,0);
});

test('a discontinuity cannot silently create a successful take',()=>{
  const r=recorder(); r.arm(37,333); r.block(0,64); r.block(256,256);
  assert.equal(r.messages.filter(m=>m.type==='complete').length,0);
  assert.equal(r.messages.filter(m=>m.type==='error').length,1);
});

test('missing microphone input during capture fails visibly',()=>{
  const r=recorder(); r.arm(37,333); r.block(0,128,true);
  assert.equal(r.messages.filter(m=>m.type==='complete').length,0);
  assert.equal(r.messages.filter(m=>m.type==='error').length,1);
});

test('cancellation never submits a partial capture',()=>{
  const r=recorder(); r.arm(37,333); r.block(0,128);
  r.instance.port.onmessage({data:{type:'cancel'}}); r.block(128,256);
  assert.equal(r.messages.filter(m=>m.type==='complete').length,0);
});

test('a stale scheduled start is rejected',()=>{
  const r=recorder(); r.context.currentFrame=256; r.arm(128,333);
  assert.equal(r.messages.filter(m=>m.type==='armed').length,0);
  assert.equal(r.messages.filter(m=>m.type==='error').length,1);
});
