'use strict';
const $ = id => document.getElementById(id);
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = p => '¥' + Number(p).toLocaleString('zh-CN',{maximumFractionDigits:2});
const tag = (text,kind='') => '<span class="tag '+kind+'">'+esc(text)+'</span>';
const option = (label,value=label) => '<option value="'+esc(value)+'">'+esc(label)+'</option>';
const tier = r => tag(({BUY:'🔥 建议购买',WATCH:'👀 重点关注',WAIT:'继续观望'})[r.tier],r.tier);
const perks = r => r.perks.map(p=>tag(({hotel:'🏨',meal:'🍽️',lounge:'🛋️',airport:'🎫',bus:'🚌'})[p.kind]+' '+p.title,'perk')).join(' ');
const air = r => esc(r.airlines.join(' / ')+' '+r.numbers.join(' / '));
const airports = new Map();
const city = code => airports.get(code)?.city || code;
const label = code => airports.has(code) ? city(code)+' '+code : code;
const routeName = t => label(t.origin)+' → '+label(t.destination);
const dateName = t => t.depart_date+(t.return_date?' / '+t.return_date:'');
const times = r => r.departure.slice(11)+'<span>⟶</span>'+(r.offset?'<small>'+(r.offset>0?'+':'')+r.offset+'天 </small>':'')+r.arrival.slice(11);
const price = r => '<div class="price">'+money(r.price)+' <small>含接驳 '+money(r.total)+'</small></div>';
const empty = msg => '<div class="empty">'+esc(msg)+'</div>';
let data = JSON.parse($('data').textContent), live = !data, panel, watch, rows, day='', compact=false, watches=[];
const root=document.documentElement;
function theme(dark){
 root.classList.toggle('dark',dark);
 $('theme').textContent=dark?'☀':'☾';
 try{localStorage.setItem('flight-theme',dark?'dark':'light')}catch{}
}
try{theme(localStorage.getItem('flight-theme')==='dark')}catch{}
$('theme').onclick=()=>theme(!root.classList.contains('dark'));

function heroes(){
 const normal=rows.find(r=>!r.redeye_penalized);
 const options=panel.comparison.map(i=>rows[i]);
 const hubs=codes=>codes.includes('HKG')&&codes.includes('SZX');
 const side=hubs(watch.destinations)?'destination':'origin';
 const codes=side==='origin'?watch.origins:watch.destinations;
 const picks=codes.map(code=>options.find(r=>r[side]===code)).filter(Boolean);
 const other=side==='origin'?'destination':'origin';
 const diff=picks.length===2&&picks[0][other]===picks[1][other]?picks[1].total-picks[0].total:0;
 const comparison=picks.length?'<div class="compare">'+picks.map(r=>'<div><b>'+label(r[side])+'</b><br><small>'+money(r.price)+' + '+money(r.total-r.price)+'</small><strong>'+money(r.total)+'</strong>'+(r.is_redeye?tag('红眼','night'):'')+'</div>').join('')+'</div>'+
 (diff?'<b class="save">'+label(picks[diff>0?0:1][side])+' 省 '+money(Math.abs(diff))+'</b>':'<small>票价 + 接驳费 = 总成本</small>'):empty('暂无可比较报价');
 const titles=['正常作息推荐最低',hubs(codes)?'深港机场成本联比':'出发机场成本联比','最低直飞方案','🏙️ 最佳中转顺玩方案'];
 $('heroes').innerHTML=[normal,null,rows[panel.nonstop],rows[panel.best_stopover]].map((r,i)=>{
   let body=empty(i===3&&rows.some(x=>x.stops&&!x.layovers.length)?'旧报价缺少中转时刻，请重新巡检':'暂无符合条件的航班');
   if(i===1) body=comparison;
   if(r) body=price(r)+'<div>'+routeName(r)+' · '+dateName(r)+'</div><small>'+air(r)+'</small>'+
     '<div class="flex">'+(i===3?tag(r.stopover_summary,'play')+perks(r):times(r)+' '+tier(r)+(r.is_redeye?tag(r.redeye_override?'⚡ 红眼神价豁免':'🌙 红眼','night'):''))+'</div>';
   return '<article><h2>'+titles[i]+'</h2>'+body+'</article>'
 }).join('');
}

const color=i=>['var(--bar)','var(--alt)','var(--violet)','var(--amber)'][i%4];
const key=(color,label)=>'<span><i style="background:'+color+'"></i>'+esc(label)+'</span>';
function chart(id,items,values,paint,bar=false){
 const el=$(id), W=Math.max(300,el.clientWidth,bar?items.length*36+60:0), H=196, L=49, R=W-15, B=166;
 const high=Math.max(...values),low=bar?0:Math.min(...values);
 const step=Math.max(1,Math.ceil((high-low||high)/4/50)*50);
 const base=Math.max(0,Math.floor(low/50)*50-(bar?0:50));
 const top=base+Math.ceil((high-base)/step)*step;
 const span=Math.max(1,top-base);
 const y=v=>B-(v-base)/span*150;
 const width=(R-L)/items.length;
 const x=i=>L+(i+.5)*width;
 let svg='';
 for(let n=base;n<=top;n+=step){
   svg+='<path d="M'+L+' '+y(n)+' H'+R+'" stroke="var(--line)"/><text x="42" y="'+(y(n)+4)+'" text-anchor="end">'+n+'</text>';
 }
 svg+=paint({x,y,L,R,B,width});
 const stride=Math.ceil(items.length*43/(R-L));
 items.forEach((item,i)=>{
   if(i%stride===0) svg+='<text x="'+x(i)+'" y="187" text-anchor="middle">'+esc(item.label)+'</text>';
   svg+='<rect tabindex="0" aria-label="'+esc(item.tip)+'" class="hit '+(bar&&day===item.date?'selected':'')+'" x="'+(x(i)-width/2)+'" y="0" width="'+width+'" height="196"/>';
 });
 el.innerHTML='<svg viewBox="0 0 '+W+' '+H+'" style="min-width:'+W+'px">'+svg+'</svg>';
 el.querySelectorAll('.hit').forEach((hit,i)=>{
   const tip=$('tip');
   hit.onpointermove=hit.onfocus=e=>{
     const rect=hit.getBoundingClientRect();
     tip.textContent=items[i].tip;tip.hidden=false;
     tip.style.left=Math.max(4,Math.min(innerWidth-tip.offsetWidth-6,(e.clientX||rect.left)+10))+'px';
     tip.style.top=Math.max(4,(e.clientY||rect.top)-tip.offsetHeight-10)+'px';
   };
   hit.onpointerleave=hit.onblur=()=>tip.hidden=true;
   if(bar){
     hit.onclick=()=>{
       tip.hidden=true;day=day===items[i].date?'':items[i].date;
       daily();list();$('toolbar').scrollIntoView({behavior:'smooth',block:'start'});
     };
     hit.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();hit.onclick()}};
   }
 });
}
function daily(){
 const origins=watch.origins,target=watch.target_price_cny,buffer=target?target*watch.ota_buffer_ratio:0;
 const prices=new Map();
 for(const r of rows.filter(r=>!r.redeye_penalized)){
   const k=r.depart_date+r.origin;
   prices.set(k,Math.min(prices.get(k)??Infinity,r.price));
 }
 if(!prices.size){$('keys').textContent='';$('daily').innerHTML=empty('暂无正常作息报价');return}
 const items=[];
 for(let n=Date.parse(watch.date_start);n<=Date.parse(watch.date_end);n+=86400000){
   const date=new Date(n).toISOString().slice(0,10);
   const values=origins.map(o=>prices.get(date+o));
   items.push({date,label:date.slice(5).replace('-','/'),values,
     tip:[date,...origins.map((o,j)=>label(o)+'  '+(values[j]?money(values[j]):'暂无'))].join('\n')});
 }
 $('keys').innerHTML=origins.map((o,i)=>key(color(i),label(o))).join('')+(target?key('var(--green)','目标价 '+money(target))+key('var(--amber)','OTA 缓冲线 '+money(buffer)):'');
 chart('daily',items,[...prices.values(),...(buffer?[buffer]:[])],({x,y,L,R,B,width})=>{
   const group=Math.min(width*.72,88*origins.length),w=group/origins.length;
   let svg=items.map((item,i)=>item.values.map((v,j)=>v?'<rect x="'+(x(i)-group/2+j*w)+'" y="'+y(v)+'" width="'+w*.87+'" height="'+(B-y(v))+'" rx="3" fill="'+color(j)+'"/>':'').join('')).join('');
   if(target) [target,buffer].forEach((v,i)=>svg+='<path d="M'+L+' '+y(v)+' H'+R+'" stroke="var(--'+(i?'amber':'green')+')" stroke-width="1.6" stroke-dasharray="5 4"/>');
   return svg;
 },true);
}
function trend(){
 const route=panel.routes[$('route').value];
 $('range').innerHTML='';
 if(!route){$('history').innerHTML=empty('暂无历史报价');return}
 const {typical_low:lo,typical_high:hi,history_points:points}=route.insights;
 const band=lo&&hi&&hi>=lo;
 $('range').innerHTML=(band?key('var(--alt)','Google 同期典型区间 '+money(lo)+' – '+money(hi)):'')+key('var(--bar)','当前 '+money(route.current));
 if(!points.length){$('history').innerHTML=empty('暂无 Google 历史点，待下次巡检更新');return}
 const items=points.slice().sort((a,b)=>a[0]-b[0]).map(([ts,v])=>{
   const d=new Date(ts<1e11?ts*1000:ts);
   const date=isNaN(d)?'未知':d.toISOString().slice(0,10);
   return {label:date.slice(5).replace('-','/'),tip:date+'  '+money(v),v}
 });
 items.push({label:'当前',tip:'当前最低 '+money(route.current),v:route.current});
 chart('history',items,[...items.map(t=>t.v),...(band?[lo,hi]:[])],({x,y,L,R})=>{
   let svg=band?'<rect x="'+L+'" y="'+y(hi)+'" width="'+(R-L)+'" height="'+(y(lo)-y(hi))+'" fill="var(--alt)" opacity=".16"/>':'';
   svg+='<polyline points="'+items.map((t,i)=>x(i)+','+y(t.v)).join(' ')+'" fill="none" stroke="var(--bar)" stroke-width="2.4" stroke-linejoin="round"/>';
   return svg+'<circle cx="'+x(items.length-1)+'" cy="'+y(route.current)+'" r="5" fill="var(--bar)" stroke="var(--paper)" stroke-width="2"/>';
 });
}
$('route').onchange=trend;
new ResizeObserver(()=>{if(panel){daily();trend()}}).observe($('daily'));

function flight(r){
 const {typical_low:lo,typical_high:hi}=r.insights;
 const range=lo&&hi&&hi>lo?'<div class="track"><i style="left:'+Math.max(0,Math.min(96,20+60*(r.price-lo)/(hi-lo)))+'%"></i></div><small>Google 典型 '+money(lo)+' – '+money(hi)+'</small>':'';
 const route='<b>'+routeName(r)+'</b><br>'+dateName(r)+'<br><small>'+air(r)+'</small>';
 const stops=r.layovers.map(s=>s.city+' '+s.airport_code+' · '+(s.duration_minutes/60).toFixed(1)+'h').join(' / ')||(r.stops?r.stops+' 次中转 · 时刻缺失':'直飞');
 const time='<div class="times">'+times(r)+'</div><small>'+Math.floor(r.duration/60)+'h '+r.duration%60+'m</small> '+tag(stops);
 const labels=[tier(r),r.is_redeye?tag(r.redeye_override?'⚡ 红眼神价豁免':r.redeye_penalized?'🌙 红眼降权':'🌙 红眼','night'):'',
   r.stopover_playable?tag('🏙️ 中转可逛','play'):'',perks(r)].join(' ');
 const fare='<div class="fare">'+price(r)+range+'</div>';
 const reasons=esc(r.reasons.join(' · '));
 const links='<div class="links">'+Object.entries(r.links).map(([name,url])=>'<a target="_blank" rel="noopener noreferrer" href="'+esc(url)+'">'+esc(name)+'</a>').join('')+'</div>';
 const details=r.layovers.length?'<details><summary>中转时刻'+(r.perks.length?'与权益预约说明':'')+'</summary>'+
   r.layovers.map(s=>'<p>'+esc(s.airport_name+' '+s.arrival.replace('T',' ')+' → '+s.departure.replace('T',' '))+'</p>').join('')+
   (r.stopover_summary?'<p>'+esc(r.stopover_summary)+'</p>':'')+r.perks.map(p=>'<p><strong>'+esc(p.title)+'</strong> · '+esc(p.detail)+' · '+esc(p.booking_tip)+'</p>').join('')+
   (r.perks.length?'仅供初筛，请向航司或机场核实资格与名额。':'')+'</details>':'';
 if(compact) return '<tr>'+[route,time,labels+details,fare,reasons,links].map(v=>'<td>'+v+'</td>').join('')+'</tr>';
 return '<article><div class="flight"><div>'+route+'</div><div>'+time+'</div><div>'+labels+'</div>'+fare+'</div><div class="flex bottom"><span class="muted">'+reasons+'</span>'+links+'</div>'+details+'</article>';
}
const pills=[...$('filters').children];
function list(){
 const [hide,direct,play,hotel,buy]=pills.map(b=>b.classList.contains('active'));
 const visible=rows.filter(r=>(!day||r.depart_date===day)&&(!hide||!r.is_redeye)&&(!direct||!r.stops)&&
   (!play||r.stopover_playable)&&(!hotel||r.perks.length>0)&&(!buy||r.tier!=='WAIT')&&
   (!$('origin').value||r.origin===$('origin').value)&&(!$('airline').value||r.airlines.includes($('airline').value)));
 const by=[null,'total','price','duration','departure'][$('sort').selectedIndex];
 if(by) visible.sort((a,b)=>by==='departure'?a.departure.slice(11).localeCompare(b.departure.slice(11)):a[by]-b[by]);
 else visible.sort((a,b)=>Number(a.redeye_penalized)-Number(b.redeye_penalized)||['BUY','WATCH','WAIT'].indexOf(a.tier)-['BUY','WATCH','WAIT'].indexOf(b.tier));
 $('count').textContent=visible.length+' / '+rows.length+' 个方案';
 $('day').hidden=!day;$('day').textContent=day+' ×';
 const html=visible.map(flight).join('');
 $('list').innerHTML=!html?empty(rows.length?'没有符合筛选条件的航班，可重置筛选':panel===instant?'本次未找到匹配报价，请调整日期或查看查询记录':'暂无报价，请运行巡检'):
   compact?'<div class="table"><table><thead><tr><th>航线 / 航班</th><th>时刻 / 中转</th><th>建议与权益</th><th>价格</th><th>评分依据</th><th>核价</th></tr></thead><tbody>'+html+'</tbody></table></div>':html;
}
function reset(){
 pills.forEach((b,i)=>b.classList.toggle('active',!i && watch.avoid_redeye));
 ['origin','airline','sort'].forEach(k=>$(k).selectedIndex=0);
 day='';daily();list();
}
pills.forEach(b=>b.onclick=()=>{b.classList.toggle('active');list()});
['origin','airline','sort'].forEach(k=>$(k).onchange=list);
$('day').onclick=()=>{day='';daily();list()};
$('reset').onclick=reset;
['cards','compact'].forEach((k,i)=>$(k).onclick=()=>{
 compact=!!i;$('cards').classList.toggle('active',!compact);$('compact').classList.toggle('active',compact);list();
});
async function api(path,method='GET',body){
 const opts={method};
 if(body!==undefined){opts.headers={'Content-Type':'application/json'};opts.body=JSON.stringify(body)}
 const res=await fetch('/api/'+path,opts);
 const result=await res.json();
 if(!res.ok) throw Error(result.error||'请求失败');
 return result;
}

let instant=null, from, to, round=false;
const presets=[['SZX','HKG'],['SZX'],['HKG'],['HRB']];
const popular={TYO:'🇯🇵',KIX:'🇯🇵',SIN:'🇸🇬',ICN:'🇰🇷',BKK:'🇹🇭',KUL:'🇲🇾',HRB:'❄️',LHR:'🇬🇧',SYD:'🇦🇺'};
const notice=message=>$('notice').textContent=message;
const error=e=>notice(e.message);
const dialog=document.querySelector('dialog');

function picker(id,title,initial,placeholder,limit=3,changed=()=>{}){
 const box=$(id);
 box.className='picker';
 box.innerHTML='<div class="tags"><input type="text" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false"></div><div class="choices" role="listbox" hidden></div>';
 const [tags,menu]=box.children,input=tags.lastElementChild;
 input.setAttribute('aria-label',title);
 menu.id=id+'-options';
 input.setAttribute('aria-controls',menu.id);
 let codes=[],active=-1,matches=[];
 function close(){
   menu.hidden=true;
   input.setAttribute('aria-expanded','false');
   input.removeAttribute('aria-activedescendant');
 }
 function set(next){
   codes=[...next];
   input.value='';
   input.placeholder=codes.length?'＋ 添加城市':placeholder;
   input.hidden=codes.length>=limit;
   tags.querySelectorAll('button').forEach(b=>b.remove());
   for(const code of codes){
     const b=document.createElement('button');
     b.type='button';
     b.textContent=label(code)+' ×';
     b.title='移除 '+label(code);
     b.onclick=()=>set(codes.filter(c=>c!==code));
     tags.insertBefore(b,input);
   }
   close();
   changed(codes);
 }
 function highlight(i){
   active=i;
   [...menu.children].forEach((el,j)=>{
     el.classList.toggle('active',j===i);
     el.setAttribute('aria-selected',j===i);
   });
   if(i>=0){
     input.setAttribute('aria-activedescendant',menu.children[i].id);
     menu.children[i].scrollIntoView({block:'nearest'});
   }
 }
 function choose(i){
   if(matches[i]){
     set([...codes,matches[i].code]);
     input.blur();
   }
 }
 function suggest(){
   const q=input.value.trim().toLowerCase();
   const all=[...airports.values()];
   matches=(q?all.filter(a=>[a.code,a.name,a.country,a.region,a.keywords].some(s=>s.toLowerCase().includes(q)))
     .sort((a,b)=>Number(b.code.toLowerCase()===q)-Number(a.code.toLowerCase()===q)):
     [...new Set([...Object.keys(popular),...airports.keys()])].map(c=>airports.get(c)))
     .filter(a=>a&&!codes.includes(a.code));
   if(/^[a-z]{3}$/.test(q)&&!airports.has(q.toUpperCase())&&!codes.includes(q.toUpperCase()))
     matches.push({code:q.toUpperCase(),name:'使用机场代码',country:'自定义'});
   menu.innerHTML=matches.map((a,i)=>'<button role="option" id="'+menu.id+'-'+i+'" type="button" tabindex="-1"><b>'+esc(a.name)+'</b>'+esc(a.code)+'<small>'+esc(a.country)+'</small></button>').join('')||'<small>没有匹配项，请换个城市或输入三字码</small>';
   [...menu.querySelectorAll('button')].forEach((b,i)=>b.onclick=()=>choose(i));
   menu.hidden=false;
   input.setAttribute('aria-expanded','true');
   highlight(-1);
   menu.scrollTop=0;
 }
 menu.onmousedown=e=>e.preventDefault();
 tags.onclick=e=>{if(e.target===tags)input.focus()};
 input.onblur=close;
 input.onclick=()=>{if(menu.hidden)suggest()};
 input.onfocus=input.oninput=suggest;
 input.onkeydown=e=>{
   if(e.isComposing)return;
   if(e.key==='Escape'&&!menu.hidden){e.preventDefault();close()}
   if(e.key==='Backspace'&&!input.value)set(codes.slice(0,-1));
   if(['ArrowDown','ArrowUp','Enter'].includes(e.key)){
     e.preventDefault();
     if(menu.hidden)suggest();
     if(!matches.length)return;
     if(e.key==='Enter')choose(Math.max(0,active));
     else highlight(e.key==='ArrowDown'?(active+1)%matches.length:active<=0?matches.length-1:active-1);
   }
 };
 set(initial);
 return {set,get codes(){return [...codes]},read(){
   if(input.value.trim()||!codes.length){input.focus();throw Error('请从列表中选择'+title)}
   return [...codes];
 }};
}

function trip(value){
 round=value;
 $('one').classList.toggle('active',!round);
 $('round').classList.toggle('active',round);
 $('stayBox').hidden=!round;
}
function defaultDate(){
 const d=new Date();
 d.setDate(d.getDate()+14);
 d.setMinutes(d.getMinutes()-d.getTimezoneOffset());
 return d.toISOString().slice(0,10);
}
function setup(){
 for(const a of data.airports)airports.set(a.code,a);
 const buttons=[...$('presets').querySelectorAll('button')];
 from=picker('from','出发地',presets[0],'输入出发城市',3,codes=>{
   buttons.forEach((b,i)=>b.classList.toggle('active',String(codes)===String(presets[i])));
 });
 to=picker('to','目的地',[],'输入城市或国家，如：日本、东京、新加坡、大阪、首尔…');
 buttons.forEach((b,i)=>b.onclick=()=>from.set(presets[i]));
 $('swap').onclick=()=>{
   const old=from.codes;
   from.set(to.codes);to.set(old);
 };
 $('one').onclick=()=>trip(false);
 $('round').onclick=()=>trip(true);
 $('start').value=defaultDate();
 $('start').onchange=()=>{$('end').min=$('start').value};
 $('start').onchange();
 const stays=[...$('stayBox').querySelectorAll('button')];
 $('stay').oninput=()=>stays.forEach(b=>b.classList.toggle('active',parseInt(b.textContent)===$('stay').valueAsNumber));
 stays.forEach(b=>b.onclick=()=>{$('stay').value=parseInt(b.textContent);$('stay').oninput()});
 $('stay').oninput();
 for(const [code,flag] of Object.entries(popular)){
   const b=document.createElement('button');
   b.textContent=flag+' '+city(code);
   b.onclick=()=>{
     to.set([code]);trip(code!=='HRB');
     $('stay').value=5;$('stay').oninput();
     if(!$('start').value){$('start').value=defaultDate();$('start').onchange()}
     notice('');
   };
   $('popular').append(b);
 }
 $('offline').hidden=live;
 $('save').disabled=$('search').disabled=$('check').disabled=!live;
}
function transfer(origins,destinations){
 const codes=[...origins,...destinations];
 return codes.includes('SZX')&&codes.includes('HKG')?{SZX:0,HKG:120}:{};
}
function query(){
 const origins=from.read(),destinations=to.read();
 if(origins.some(c=>destinations.includes(c)))throw Error('出发地与目的地不能重复，请移除相同机场');
 for(const id of ['start','end','budget',...(round?['stay']:[])]){
   if(!$(id).reportValidity())throw Error('请检查日期、停留天数和目标价');
 }
 return {origins,destinations,trip_type:round?'round-trip':'one-way',
   date_start:$('start').value,date_end:$('end').value||$('start').value,
   stay_days:round?[Number($('stay').value)]:[],target_price_cny:Number($('budget').value)||null,
   avoid_redeye:$('avoid').checked,nonstop_only:$('direct').checked,
   airport_transfer_cost_cny:transfer(origins,destinations)};
}
function identify(w){
 const names=codes=>codes.length===2&&codes.includes('HKG')&&codes.includes('SZX')?'深港':codes.map(city).join('/');
 const date=d=>d.slice(5).replace('-','/');
 const dates=date(w.date_start)+(w.date_end!==w.date_start?'–'+date(w.date_end):'');
 return {...w,id:[...w.origins,...w.destinations,w.date_start,Date.now().toString(36)].join('-').toLowerCase(),
   name:w.name||names(w.origins)+(w.stay_days.length?' ⇄ ':' → ')+names(w.destinations)+' ('+dates+')'};
}
async function save(button,get){
 button.disabled=true;
 try{
   const w=await api('watches','POST',identify(get()));
   await refresh(w.id);
   notice('已加入长期监控 · '+w.name+'。点击「刷新此航线」获取首次报价。');
 }catch(e){error(e)}finally{button.disabled=!live}
}
$('save').onclick=()=>save($('save'),query);
$('saveResult').onclick=()=>save($('saveResult'),()=>instant.watch);

let searchJobId;
async function searchStatus(){
 try{
   const state=await api('search/status'+(searchJobId?'?job_id='+encodeURIComponent(searchJobId):''));
   $('progress').hidden=!state.running;
   $('search').disabled=state.running;
   if(state.running){
     const bar=$('progress').querySelector('progress');
     bar.max=state.total;
     if(state.completed)bar.value=state.completed;
     else bar.removeAttribute('value');
     $('progress').firstElementChild.textContent='正在实时抓取 '+Math.min(state.completed+1,state.total)+'/'+state.total+'：'+state.current+'…';
     setTimeout(searchStatus,800);
   }else if(state.error)notice(state.error);
   else if(state.result){
     instant=state.result;
     selectWatch(instant);
     $('banner').scrollIntoView({behavior:'smooth',block:'nearest'});
   }
 }catch(e){searchError(e)}
}
function searchError(e){
 $('progress').hidden=true;$('search').disabled=false;error(e);
}
$('search').onclick=async()=>{
 notice('');$('search').disabled=true;
 try{
   const res=await api('search','POST',query());
   searchJobId=res.job_id;
   $('welcome').hidden=true;
   await searchStatus();
 }catch(e){searchError(e)}
};

function selectWatch(next){
 panel=next;
 $('content').hidden=$('banner').hidden=!panel;
 const panels=instant?[instant,...data.watches]:data.watches;
 $('tabs').innerHTML=panels.map(p=>'<button class="'+(p===panel?'active':'')+'">'+
   (p===instant?'🔍 实时搜索：':'📡 ')+esc(p.watch.name)+'</button>').join('');
 [...$('tabs').children].forEach((b,i)=>b.onclick=()=>selectWatch(panels[i]));
 $('issues').textContent='';
 watch=panel?.watch;
 const guest = live && data.mode === 'public-search';
 $('welcome').hidden=!guest||!!panel||!!searchJobId;
 if(!panel&&guest)return;
 if(!panel){$('tabs').textContent=live?'暂无启用航线，选好目的地后即可查价或加入长期监控。':'暂无启用航线';return}
 const temporary=panel===instant;
 $('banner').classList.toggle('instant',temporary);
 $('actions').hidden=guest||!live||temporary;
 $('saveResult').hidden=guest||!temporary;
 rows=panel.offers.map(r=>({...r,...panel.routes[r.route]}));
 const stamp=panel.last_check===undefined?data.last_check:panel.last_check;
 $('stamp').textContent=(live?'':'离线快照 · ')+(stamp?(temporary?'实时查询 ':'上次巡检 ')+new Date(stamp).toLocaleString('zh-CN',{hour12:false}):'尚未巡检');
 $('summary').textContent=watch.origins.map(label).join(' / ')+(watch.stay_days.length?' ⇄ ':' → ')+watch.destinations.map(label).join(' / ')+
   ' · '+watch.date_start+(watch.date_end!==watch.date_start?' 至 '+watch.date_end:'')+' · '+(watch.stay_days.length?'往返 '+watch.stay_days.join('/')+' 天':'单程')+' · '+(watch.nonstop_only?'仅直飞':'最多 '+watch.max_stops+' 次中转');
 const issues=panel.issues||data.issues||[];
 $('issues').innerHTML=issues.length?'<details><summary>'+issues.length+' 条查询记录</summary>'+issues.map(esc).join('<br>')+'</details>':'';
 $('origin').innerHTML=option('全部出发机场','')+watch.origins.map(o=>option(label(o),o)).join('');
 $('airline').innerHTML=option('全部航司','')+[...new Set(rows.flatMap(r=>r.airlines))].filter(Boolean).sort().map(a=>option(a)).join('');
 $('route').innerHTML=panel.routes.map(r=>option(routeName(r)+' · '+dateName(r),r.index)).join('');
 heroes();reset();trend();
}
async function refresh(id){
 data=await api('dashboard');
 const key=id??watch?.id;
 selectWatch(instant&&key===instant.watch.id?instant:data.watches.find(p=>p.watch.id===key)||data.watches[0]||instant);
}
function busy(value){
 for(const id of ['check','single','remove'])$(id).disabled=value;
}
async function poll(initial=false){
 try{
   const state=await api('status');
   busy(state.running);
   $('checkStatus').textContent=state.running?(state.watch_id?'正在刷新所选航线…':'正在巡检全部启用航线…'):state.error||'';
   if(state.running)setTimeout(()=>poll(),1500);
   else if(!initial)await refresh();
 }catch(e){busy(false);error(e)}
}
async function check(body){
 busy(true);notice('');
 try{await api('check','POST',body);await poll()}catch(e){busy(false);error(e)}
}
$('check').onclick=()=>check({});
$('single').onclick=()=>check({watch_id:watch.id});
$('remove').onclick=async()=>{
 if(!confirm('确定删除「'+watch.name+'」的长期监控？历史报价将保留。'))return;
 try{
   await api('watches/'+encodeURIComponent(watch.id),'DELETE');
   await refresh();notice('已删除该航线的长期监控。');
 }catch(e){error(e)}
};

let editFrom,editTo;
$('close').onclick=()=>dialog.close();
$('manage').onclick=$('configure').onclick=async()=>{
 try{
   watches=live?await api('watches'):data.watches.map(p=>p.watch);
   $('edit').innerHTML=watches.map((w,i)=>option((w.enabled?'':'[停用] ')+w.name,i)).join('')+(live?option('＋ 新增航线','new'):'');
   $('edit').value=watches.length?String(Math.max(0,watches.findIndex(w=>w.id===watch?.id))):'new';
   editor();dialog.showModal();
 }catch(e){error(e)}
};
const fields=[
 ['name','航线名称','text'],['stay_days','往返停留天数（单程留空）','text','placeholder="如 3,5"'],
 ['date_start','开始日期','date'],['date_end','结束日期','date'],
 ['target_price_cny','目标价 ¥（可选）','number','min="0.01" step="any"'],
 ['max_stops','最多中转次数','number','min="0"'],
 ['avoid_redeye','避开红眼','checkbox'],['nonstop_only','仅直飞','checkbox'],['enabled','启用监控','checkbox']
];
const advanced=[
 ['redeye_start_hour','红眼开始（含）','number','min="0" max="23"'],
 ['redeye_end_hour','红眼结束（不含）','number','min="0" max="23"'],
 ['redeye_override_ratio','红眼豁免比例','number','min="0.000001" max="1" step="any"'],
 ['layover_play_min_hours','最短顺玩时长（小时）','number','min="0" step="any"'],
 ['layover_play_max_hours','最长顺玩时长（小时）','number','min="0" step="any"'],
 ['costs','机场接驳费（如 HKG:120, SZX:0）','text']
];
function editor(){
 const old=watches[$('edit').value],w=old||{enabled:true,max_stops:1,avoid_redeye:true,redeye_start_hour:0,
   redeye_end_hour:5,redeye_override_ratio:.55,layover_play_min_hours:6,layover_play_max_hours:24,
   origins:presets[0],destinations:[],date_start:defaultDate(),date_end:defaultDate(),airport_transfer_cost_cny:{SZX:0,HKG:120}};
 const costs=Object.entries(w.airport_transfer_cost_cny).map(([k,v])=>k+':'+v).join(', ');
 const field=([k,title,type,attrs=''])=>'<label>'+title+' <input name="'+k+'" type="'+type+'" '+attrs+
   (type==='checkbox'?(w[k]?' checked':''):' value="'+esc(k==='costs'?costs:w[k])+'"'+(['target_price_cny','stay_days','costs'].includes(k)?'':' required'))+'></label>';
 $('feedback').textContent='';
 $('form').innerHTML='<div class="wide">出发地<div id="editFrom"></div></div><div class="wide">目的地<div id="editTo"></div></div>'+
   fields.map(field).join('')+'<details><summary>高级规则：红眼时段 / 半价豁免 / 顺玩时长</summary><div class="rules">'+advanced.map(field).join('')+'</div></details>'+
   (live?'<small>保存后，请刷新此航线获取最新报价。</small><button class="primary">保存航线</button>':'<small>离线快照只读，运行 ./run_web.sh 可编辑配置。</small>');
 editFrom=picker('editFrom','出发地',w.origins,'如 深圳、香港',Infinity);
 editTo=picker('editTo','目的地',w.destinations,'如 东京、新加坡',Infinity);
 if(!live)$('form').querySelectorAll('button,input').forEach(el=>el.disabled=true);
}
$('edit').onchange=editor;
$('form').addEventListener('invalid',e=>{
 const details=e.target.closest('details');
 if(details)details.open=true;
},true);
$('form').onsubmit=async e=>{
 e.preventDefault();
 if(!live)return;
 const old=watches[$('edit').value],body={};
 try{
   for(const [k,,type] of [...fields,...advanced]){
     const input=e.target.elements[k],v=input.value.trim();
     body[k]=type==='checkbox'?input.checked:type==='number'?(v?Number(v):null):v;
   }
   body.origins=editFrom.read();body.destinations=editTo.read();
   body.stay_days=body.stay_days?body.stay_days.split(/[,，]/).map(Number):[];
   body.trip_type=body.stay_days.length?'round-trip':'one-way';
   body.airport_transfer_cost_cny={};
   if(body.costs)for(const pair of body.costs.split(/[,，]/)){
     const match=pair.trim().match(/^([a-z]{3})\s*[:：]\s*(\d+(?:\.\d+)?)$/i);
     if(!match)throw Error('接驳费请按 HKG:120, SZX:0 格式填写');
     body.airport_transfer_cost_cny[match[1].toUpperCase()]=Number(match[2]);
   }
   delete body.costs;
   const saved=await api('watches'+(old?'/'+encodeURIComponent(old.id):''),old?'PUT':'POST',old?body:identify(body));
   await refresh(saved.id);dialog.close();notice('航线已保存，重新巡检可获取最新报价。');
 }catch(e){$('feedback').textContent=e.message}
};
async function init(){
 if(live)data=await api('dashboard');
 setup();
 selectWatch(data.watches[0]);
 const guest = live && data.mode === 'public-search';
 for(const id of ['check','manage','save'])$(id).hidden=guest;
 $('guestBadge').hidden=!guest;
 if(guest){
   $('actions').hidden=$('saveResult').hidden=true;
   $('limitHint').textContent='弹性多天可填结束日期 · 访客模式单次最多 8 组（15 分钟内同航线秒出缓存）';
 }
 if(live&&!guest){$('search').disabled=true;poll(true);searchStatus()}
}
init().catch(error);
