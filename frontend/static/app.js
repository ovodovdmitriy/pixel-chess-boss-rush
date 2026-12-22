'use strict';
const $=id=>document.getElementById(id);
const START='rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const LEVELS=[[500,'Новичок','p'],[1000,'Ученик','n'],[1500,'Тактик','b'],[2000,'Мастер','r'],[2500,'Гроссмейстер','q']];
const ROLES={player:'Игрок',viewer:'Наблюдатель',admin:'Администратор'};
let token=sessionStorage.getItem('chess-token'), me=null, game=null, selected=null, busy=false, flipped=false, timer=null, currentScreen='auth-screen';
let socket=null, opening=null, nextId=0; const pending=new Map();
function show(id){currentScreen=id;document.querySelectorAll('.screen').forEach(el=>el.hidden=el.id!==id);$('account').hidden=!me;}
function msg(id,text='',ok=false){$(id).textContent=text;$(id).classList.toggle('ok',ok);}
function node(tag,text,cls){const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e;}
function button(text,cls,fn){const b=node('button',text,cls);b.type='button';b.addEventListener('click',fn);return b;}
function formatTime(ms){const s=Math.max(0,Math.floor(ms/1000));return String(Math.floor(s/60)).padStart(2,'0')+':'+String(s%60).padStart(2,'0');}
function image(piece){const i=document.createElement('img');i.src=PIECES[piece];i.alt='';i.draggable=false;return i;}
function errors(data){if(typeof data?.detail==='string')return data.detail;if(Array.isArray(data?.detail))return 'Проверьте введённые данные.';return 'Запрос не выполнен.';}
async function http(path,options){const res=await fetch('/api'+path,options);if(res.status===429)throw Error('Лимит запросов. Подождите минуту.');let data={};try{data=await res.json();}catch{}if(!res.ok)throw Error(errors(data));return data;}
function connect(){
 if(socket?.readyState===WebSocket.OPEN)return Promise.resolve(socket);
 if(opening)return opening;
 opening=new Promise((resolve,reject)=>{
  const ws=new WebSocket('wss://'+location.host+'/api/ws');socket=ws;
  ws.onopen=()=>{opening=null;resolve(ws);};
  ws.onmessage=e=>{let m;try{m=JSON.parse(e.data);}catch{return;}const p=pending.get(m.id);if(!p)return;pending.delete(m.id);clearTimeout(p.timer);if(m.status>=400){if(m.status===401)logout();p.reject(Error(errors(m.data)));}else p.resolve(m.data);};
  ws.onclose=()=>{if(socket===ws){socket=null;opening=null;for(const p of pending.values()){clearTimeout(p.timer);p.reject(Error('Соединение прервано. Проверьте позицию.'));}pending.clear();}reject(Error('Не удалось соединиться. Проверьте сеть или подождите минуту.'));};
  ws.onerror=()=>ws.close();
 });
 return opening;
}
async function rpc(method,path,body){if(!token)throw Error('Войдите в аккаунт');const ws=await connect();return new Promise((resolve,reject)=>{
 const id=++nextId;const timeout=setTimeout(()=>{pending.delete(id);reject(Error('Сервер не ответил.'));},12000);
 pending.set(id,{resolve,reject,timer:timeout});ws.send(JSON.stringify({id,method,path,body,token}));
});}
async function auth(register=false){if(!$('auth-form').reportValidity())return;const username=$('username').value,password=$('password').value;$('btn-login').disabled=$('btn-register').disabled=true;msg('auth-msg');
 try{
  if(register){await http('/auth/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username,password})});msg('auth-msg','Аккаунт создан. Вход…',true);}
  const data=await http('/auth/login',{method:'POST',body:new URLSearchParams({username,password})});token=data.access_token;sessionStorage.setItem('chess-token',token);
  $('password').value='';await lobby();
 }catch(e){msg('auth-msg',e.message);}finally{$('btn-login').disabled=$('btn-register').disabled=false;}
}
function logout(){token=null;me=null;game=null;busy=false;clearDrag();sessionStorage.removeItem('chess-token');socket?.close();clearInterval(timer);show('auth-screen');}
function levelList(){const levels=$('levels');levels.replaceChildren();for(const [elo,name,piece] of LEVELS){
 const row=node('div',undefined,'level'),icon=node('div',undefined,'level-img');icon.append(image(piece));const info=node('div',undefined,'level-info');info.append(node('div',name,'level-name'),node('span',elo+' Elo · ориентировочно','small muted'));
 const start=button('Играть','primary',async()=>{if(busy)return;busy=true;start.disabled=true;msg('lobby-msg');try{enterGame(await rpc('POST','/games/bot',{elo}));}catch(e){msg('lobby-msg',e.message);}finally{busy=false;start.disabled=false;updateStatus();}});
 start.disabled=me?.role==='viewer';row.append(icon,info,start);levels.append(row);
}}
async function lobby(){clearInterval(timer);clearDrag();game=null;selected=null;busy=false;
 try{me=await rpc('GET','/me');$('user-label').textContent=me.username;$('btn-admin').hidden=me.role!=='admin';$('role-label').textContent=ROLES[me.role];show('boss-select');levelList();msg('lobby-msg');
 const [games,records]=await Promise.all([rpc('GET','/games/active'),rpc('GET','/speedrun/progress')]);if(currentScreen!=='boss-select')return;
 const list=$('active-games');list.replaceChildren();if(!games.length)list.append(node('p','Нет незавершённых партий.','empty'));
 for(const g of games){const row=node('div',undefined,'game-row'),desc=node('div');desc.append(node('b','Stockfish '+g.bot_elo),node('span',g.moves_count+' полуходов · '+new Date(g.started_at).toLocaleDateString('ru-RU'),'small muted'));const actions=node('div',undefined,'row-actions');
 actions.append(button('Открыть','outline',async()=>{if(busy)return;busy=true;try{enterGame(await rpc('GET','/games/'+g.id));}catch(e){msg('lobby-msg',e.message);}finally{busy=false;updateStatus();}}));
 if(me.role!=='viewer')actions.append(button('Удалить','quiet',async()=>{if(!confirm('Удалить партию?'))return;try{await rpc('DELETE','/games/'+g.id);await lobby();}catch(e){msg('lobby-msg',e.message);}}));row.append(desc,actions);list.append(row);}
 const rec=$('speedrun-list');rec.replaceChildren();if(!records.length)rec.append(node('p','Первая победа появится здесь.','empty'));
 for(const r of records){const row=node('div',undefined,'record-row');row.append(node('span','Stockfish '+r.elo),node('b',formatTime(r.best_time_ms)));rec.append(row);}
 }catch(e){msg(me?'lobby-msg':'auth-msg',e.message);}
}
function parseFen(fen){const map={};fen.split(' ')[0].split('/').forEach((row,r)=>{let f=0;for(const ch of row){if(/[1-8]/.test(ch))f+=Number(ch);else map['abcdefgh'[f++]+(8-r)]=ch;}});return map;}
function initBoard(el,interactive){el.replaceChildren();const files=flipped&&interactive?'hgfedcba':'abcdefgh';const ranks=flipped&&interactive?[1,2,3,4,5,6,7,8]:[8,7,6,5,4,3,2,1];
 ranks.forEach((rank,r)=>[...files].forEach((file,f)=>{const coord=file+rank;const cell=node(interactive?'button':'div',undefined,'square '+((r+f)%2?'dark':'light'));cell.dataset.square=coord;if(interactive){cell.type='button';cell.setAttribute('aria-label',coord);}if(f===0)cell.append(node('span',String(rank),'coord rank'));if(r===7)cell.append(node('span',file,'coord file'));el.append(cell);}));
}
function draw(el,position,last=[],check=null,legal=[]){for(const cell of el.children){const sq=cell.dataset.square,piece=position[sq];const old=cell.querySelector('img');if((old?.dataset.piece||null)!==(piece||null)){old?.remove();if(piece){const img=image(piece);img.dataset.piece=piece;img.draggable=false;cell.append(img);}}
 cell.classList.toggle('last',last.includes(sq));cell.classList.toggle('selected',el.id==='board'&&selected===sq);cell.classList.toggle('check',sq===check);cell.classList.toggle('legal',legal.includes(sq));cell.classList.toggle('occupied',!!piece);}}
function render(){if(!game)return;const last=game.moves.at(-1);draw($('board'),parseFen(game.fen),last?[last.slice(0,2),last.slice(2,4)]:[],game.check,selected&&!busy?game.legal_moves_uci.filter(m=>m.startsWith(selected)).map(m=>m.slice(2,4)):[]);
 const hist=$('history');hist.replaceChildren();if(!game.san.length)hist.append(node('p','История партии пока пуста.','empty'));
 for(let i=0;i<game.san.length;i+=2){const row=node('div',undefined,'history-row');row.append(node('span',String(i/2+1)+'.'),node('span',game.san[i]),node('span',game.san[i+1]||'—'));hist.append(row);}hist.scrollTop=hist.scrollHeight;$('move-count').textContent=game.san.length+' полуходов';updateStatus();updateTimer();}
function updateStatus(){if(!game)return;const done=game.status!=='ongoing';$('status-dot').className='status-dot'+(busy?' busy':done?' finished':'');$('game-status').textContent=done?(game.result==='1-0'?'Вы победили':game.status==='resigned'?'Вы сдались':game.result==='0-1'?'Победил Stockfish':'Ничья'):busy?'Stockfish думает…':me?.role==='viewer'?'Просмотр партии':game.check?'Шах. Ваш ход':'Ваш ход';
 $('game-hint').textContent=done?game.result:busy?'Подождите ответа':me?.role==='viewer'?'Роль не позволяет делать ходы':'Нажмите или перетащите фигуру';
 $('btn-resign').disabled=busy||done||me?.role==='viewer';$('btn-back').disabled=busy;$('btn-flip').disabled=busy;}
function updateTimer(){if(!game)return;$('timer').textContent=formatTime((game.finished_at?Date.parse(game.finished_at):Date.now())-Date.parse(game.started_at));}
function enterGame(data){game=data;selected=null;flipped=false;msg('game-msg');$('game-title').textContent='Stockfish · '+game.bot_elo+' Elo';$('bot-label').textContent=game.bot_elo+' Elo';$('white-label').textContent=me.username;show('game-screen');initBoard($('board'),true);render();clearInterval(timer);timer=setInterval(updateTimer,1000);}
function canMove(){return game&&!busy&&game.status==='ongoing'&&game.turn==='white'&&me?.role!=='viewer';}
function selectSquare(sq){if(!canMove())return;if(selected&&game.legal_moves_uci.some(m=>m.startsWith(selected+sq))){chooseMove(selected,sq);return;}selected=game.legal_moves_uci.some(m=>m.startsWith(sq))&&selected!==sq?sq:null;render();}
function chooseMove(from,to,dragged=false){if(!canMove())return;const moves=game.legal_moves_uci.filter(m=>m.startsWith(from+to));if(!moves.length){selected=null;render();return;}if(moves.length===1){sendMove(moves[0],dragged);return;}
 const options=$('promotion-options');options.replaceChildren();for(const m of moves){const b=button('', '',()=>{$('promotion').close();sendMove(m,dragged);});b.setAttribute('aria-label',({q:'Ферзь',r:'Ладья',b:'Слон',n:'Конь'})[m[4]]);b.append(image(m[4].toUpperCase()));options.append(b);}$('promotion').showModal();}
function boardCell(square){return $('board').querySelector('[data-square="'+square+'"]');}
function slide(from,to,enabled=true){
 if(!enabled||matchMedia('(prefers-reduced-motion: reduce)').matches)return Promise.resolve();
 const a=boardCell(from),b=boardCell(to),img=b?.querySelector('img');
 if(!a||!b||!img||typeof img.animate!=='function')return Promise.resolve();
 const ra=a.getBoundingClientRect(),rb=b.getBoundingClientRect();
 const dx=ra.left-rb.left,dy=ra.top-rb.top;
 b.classList.add('in-flight');
 try{
  const animation=img.animate([{transform:'translate('+dx+'px,'+dy+'px)'},{transform:'translate(0,0)'}],{duration:145,easing:'cubic-bezier(.2,.7,.25,1)'});
  return animation.finished.catch(()=>{}).finally(()=>b.classList.remove('in-flight'));
 }catch{b.classList.remove('in-flight');return Promise.resolve();}
}
function animateMove(uci,position,dragged=false){
 const a=uci.slice(0,2),b=uci.slice(2,4),piece=position[a];
 const animations=[slide(a,b,!dragged)];
 // При рокировке перемещается и ладья.
 if(piece?.toLowerCase()==='k'&&Math.abs(a.charCodeAt(0)-b.charCodeAt(0))===2){
  const rank=a[1],kingSide=b[0]==='g';animations.push(slide((kingSide?'h':'a')+rank,(kingSide?'f':'d')+rank));
 }
 return Promise.all(animations);
}
function optimistic(uci,dragged){
 const before=parseFen(game.fen),p={...before},a=uci.slice(0,2),b=uci.slice(2,4),piece=p[a];
 if(piece==='P'&&a[0]!==b[0]&&!p[b])delete p[b[0]+a[1]];
 if(piece==='K'&&Math.abs(a.charCodeAt(0)-b.charCodeAt(0))===2){const from=b[0]==='g'?'h1':'a1',to=b[0]==='g'?'f1':'d1';p[to]=p[from];delete p[from];}
 p[b]=uci[4]?uci[4].toUpperCase():piece;delete p[a];draw($('board'),p,[a,b]);
 return {position:p,finished:animateMove(uci,before,dragged)};
}
async function sendMove(uci,dragged=false){
 if(!canMove())return;
 const initial=game,id=initial.id,session=token;
 const stillCurrent=()=>game?.id===id&&token===session&&currentScreen==='game-screen';
 busy=true;selected=null;msg('game-msg');updateStatus();
 const player=optimistic(uci,dragged);
 try{
  const response=await rpc('POST','/games/'+id+'/move',{move:uci,version:initial.version});
  await player.finished;
  if(!stillCurrent())return;
  game=response;render();
  if(response.moves.length===initial.moves.length+2)await animateMove(response.moves.at(-1),player.position);
 }catch(e){
  await player.finished;
  if(!stillCurrent())return;
  msg('game-msg',e.message);
  try{
   const fresh=await rpc('GET','/games/'+id);
   if(stillCurrent())game=fresh;
  }catch{if(stillCurrent())msg('game-msg',e.message+' Откройте партию заново для сверки.');}
 }finally{if(stillCurrent()){busy=false;render();}}
}
async function resign(){if(!canMove()||!confirm('Завершить партию поражением?'))return;busy=true;updateStatus();try{game=await rpc('POST','/games/'+game.id+'/resign');}catch(e){msg('game-msg',e.message);}finally{busy=false;render();}}
async function adminScreen(){show('admin-screen');msg('admin-msg');try{const users=await rpc('GET','/admin/users');const el=$('users');el.replaceChildren();for(const u of users){const row=node('div',undefined,'user-row');row.append(node('b',u.username));const sel=node('select');for(const [value,name] of Object.entries(ROLES)){const o=node('option',name);o.value=value;sel.append(o);}sel.value=u.role;sel.disabled=u.id===me.id;sel.addEventListener('change',async()=>{sel.disabled=true;try{await rpc('PATCH','/admin/users/'+u.id,{role:sel.value});msg('admin-msg','Роль сохранена.',true);}catch(e){sel.value=u.role;msg('admin-msg',e.message);}finally{sel.disabled=false;}});row.append(sel);el.append(row);}}catch(e){msg('admin-msg',e.message);}}
$('auth-form').addEventListener('submit',e=>{e.preventDefault();auth();});$('btn-register').addEventListener('click',()=>auth(true));$('btn-logout').addEventListener('click',logout);$('btn-back').addEventListener('click',lobby);$('home').addEventListener('click',e=>{e.preventDefault();if(me&&!busy)lobby();});$('btn-admin').addEventListener('click',()=>{if(!busy)adminScreen();});$('btn-admin-back').addEventListener('click',lobby);$('btn-resign').addEventListener('click',resign);$('btn-flip').addEventListener('click',()=>{flipped=!flipped;initBoard($('board'),true);render();});$('cancel-promotion').addEventListener('click',()=>{$('promotion').close();selected=null;render();});
let drag=null,suppressClick=false;
function clearDrag(){
 if(!drag)return;
 const d=drag;drag=null;d.ghost?.remove();d.cell.classList.remove('drag-source');
 const board=$('board');try{if(board.hasPointerCapture?.(d.id))board.releasePointerCapture(d.id);}catch{}
}
function dragPosition(e){if(!drag?.ghost)return;drag.ghost.style.left=e.clientX+'px';drag.ghost.style.top=e.clientY+'px';}
$('board').addEventListener('click',e=>{
 if(suppressClick&&e.detail!==0)return;
 const cell=e.target.closest('.square');if(cell)selectSquare(cell.dataset.square);
});
$('board').addEventListener('pointerdown',e=>{
 if(!e.isPrimary||e.button!==0||!canMove())return;
 const cell=e.target.closest('.square'),from=cell?.dataset.square;
 if(!cell||!game.legal_moves_uci.some(m=>m.startsWith(from)))return;
 clearDrag();drag={id:e.pointerId,from,cell,x:e.clientX,y:e.clientY,ghost:null};
});
window.addEventListener('pointermove',e=>{
 if(!drag||drag.id!==e.pointerId)return;
 if(!canMove()){clearDrag();return;}
 if(!drag.ghost){
  if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)<6)return;
  const source=drag.cell.querySelector('img');if(!source){clearDrag();return;}
  selected=drag.from;render();
  const r=source.getBoundingClientRect(),ghost=image(source.dataset.piece);
  ghost.className='drag-ghost';ghost.setAttribute('aria-hidden','true');
  ghost.style.width=r.width+'px';ghost.style.height=r.height+'px';document.body.append(ghost);
  drag.ghost=ghost;drag.cell.classList.add('drag-source');
  try{$('board').setPointerCapture(e.pointerId);}catch{}
 }
 e.preventDefault();dragPosition(e);
},{passive:false});
window.addEventListener('pointerup',e=>{
 if(!drag||drag.id!==e.pointerId)return;
 const {from,ghost}=drag;
 const target=document.elementFromPoint(e.clientX,e.clientY)?.closest('#board .square');
 clearDrag();
 if(!ghost)return;
 suppressClick=true;setTimeout(()=>{suppressClick=false;},100);
 if(target&&target.dataset.square!==from)chooseMove(from,target.dataset.square,true);
 else{selected=from;render();}
});
window.addEventListener('pointercancel',clearDrag);
window.addEventListener('blur',clearDrag);
$('board').addEventListener('lostpointercapture',clearDrag);
$('board').addEventListener('dragstart',e=>e.preventDefault());
initBoard($('preview-board'),false);draw($('preview-board'),parseFen('r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w KQkq - 6 6'),['f8','c5']);
if(token)lobby();
