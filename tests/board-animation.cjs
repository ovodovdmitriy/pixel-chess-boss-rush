const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const moves=[];
class Element{
  constructor(tag='div'){this.tag=tag;this.children=[];this.dataset={};this.style={};this.className='';this.listeners={};this.parent=null;this.textContent='';this.classList={toggle:(name,on)=>{let set=new Set(this.className.split(/\s+/).filter(Boolean));if(on??!set.has(name))set.add(name);else set.delete(name);this.className=[...set].join(' ')},add:name=>this.classList.toggle(name,true),remove:name=>this.classList.toggle(name,false)}}
  append(...items){items.forEach(e=>{e.parent=this;this.children.push(e)})}
  replaceChildren(...items){this.children=[];this.append(...items)}
  remove(){if(this.parent){this.parent.children=this.parent.children.filter(e=>e!==this);this.parent=null}}
  querySelector(sel){const m=sel.match(/data-square="(.+)"/);if(m)return this.children.find(e=>e.dataset.square===m[1])||null;if(sel==='img')return this.children.find(e=>e.tag==='img')||null;return null}
  addEventListener(name,fn){this.listeners[name]=fn}
  setAttribute(){}
  getBoundingClientRect(){const sq=this.dataset.square||this.parent?.dataset.square||'a1';return {left:(sq.charCodeAt(0)-97)*64,top:(8-Number(sq[1]))*64,width:64,height:64}}
  animate(frames,options){moves.push({square:this.parent.dataset.square,from:frames[0].transform,duration:options.duration});return {finished:Promise.resolve()}}
  closest(){return this.tag==='img'?this.parent:this}
  setPointerCapture(){this.capture=true}
  releasePointerCapture(){this.capture=false}
  hasPointerCapture(){return this.capture}
}
const elements=new Map(),e=(id)=>{if(!elements.has(id)){const a=new Element();a.id=id;elements.set(id,a)}return elements.get(id)};
const document={getElementById:e,createElement:t=>new Element(t),querySelectorAll:()=>[],body:new Element('body'),elementFromPoint:()=>e('board').querySelector('[data-square="f3"]')};
const window=new Element('window');
const context=vm.createContext({document,window,sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){},matchMedia:()=>({matches:false}),PIECES:Object.fromEntries([...'KQRBNPkqrbnp'].map(x=>[x,'data:'+x])),console});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../frontend/static/app.js'),'utf8'),context);
const run=code=>vm.runInContext(code,context);
const getPiece=square=>e('board').querySelector('[data-square="'+square+'"]').querySelector('img')?.dataset.piece;
(async()=>{
  const base={id:'one',fen:'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1',moves:[],san:[],status:'ongoing',result:null,version:0,turn:'white',check:null,bot_elo:1000,started_at:new Date().toISOString(),legal_moves_uci:['e2e4']};
  context.base=base;
  context.reply={...base,fen:'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2',moves:['e2e4','e7e5'],san:['e4','e5'],version:1,legal_moves_uci:['g1f3']};
  run("token='test';me={username:'test',role:'player'};enterGame(base);rpc=async()=>reply;");
  await run("sendMove('e2e4')");
  assert.equal(getPiece('e2'),undefined);
  assert.equal(getPiece('e4'),'P');assert.equal(getPiece('e5'),'p');
  assert.deepEqual(moves.map(m=>m.square),['e4','e5']);
  assert.ok(moves.every(m=>m.duration===145 && m.from!=='translate(0px,0px)'));
  // Controlled pointer drag: follow the cursor and submit exactly one move.
  context.reply={...context.reply,fen:'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3',moves:['e2e4','e7e5','g1f3','b8c6'],san:['e4','e5','Nf3','Nc6'],version:2,legal_moves_uci:['f1c4']};
  const source=e('board').querySelector('[data-square="g1"]');
  e('board').listeners.pointerdown({target:source,isPrimary:true,button:0,pointerId:1,clientX:5,clientY:5});
  window.listeners.pointermove({pointerId:1,clientX:50,clientY:40,preventDefault(){}});
  assert.equal(document.body.children.length,1);assert.equal(document.body.children[0].style.left,'50px');
  window.listeners.pointerup({pointerId:1,clientX:70,clientY:80});
  await new Promise(resolve=>setTimeout(resolve,10));
  assert.equal(document.body.children.length,0);assert.equal(getPiece('f3'),'N');assert.equal(getPiece('c6'),'n');
  assert.deepEqual(moves.map(m=>m.square),['e4','e5','c6']);
  // Reduced-motion preference skips animations without skipping the position update.
  context.matchMedia=()=>({matches:true});run('enterGame(base);');
  context.reply={...base,fen:'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2',moves:['e2e4','e7e5'],san:['e4','e5'],version:1};
  await run("sendMove('e2e4')");
  assert.equal(getPiece('e4'),'P');assert.equal(moves.length,3);
  console.log('PASS: player and bot slide, drag preview/drop, authoritative FEN, reduced motion');
})().catch(err=>{console.error(err);process.exitCode=1});
