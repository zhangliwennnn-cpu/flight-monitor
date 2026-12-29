'use strict';
const $ = id => document.getElementById(id);
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = p => '¥' + Number(p).toLocaleString('zh-CN',{maximumFractionDigits:2});
const tag = (text,kind='') => '<span class="tag '+kind+'">'+esc(text)+'</span>';
const option = (label,value=label) => '<option value="'+esc(value)+'">'+esc(label)+'</option>';
const tier = r => tag(({BUY:'🔥 建议购买',WATCH:'👀 重点关注',WAIT:'继续观望'})[r.tier],r.tier);
const perks = r => r.perks.map(p=>tag(({hotel:'🏨',meal:'🍽️',lounge:'🛋️',airport:'🎫',bus:'🚌'})[p.kind]+' '+p.title,'perk')).join(' ');
const air = r => esc(r.airlines.join(' / ')+' '+r.numbers.join(' / '));
const routeName = t => t.origin+' → '+t.destination;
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
 const picks=watch.origins.map(code=>options.find(r=>r.origin===code)).filter(Boolean);
 const diff=picks.length===2?picks[1].total-picks[0].total:0;
 const comparison=picks.length?'<div class="compare">'+picks.map(r=>'<div><b>'+r.origin+'</b><br><small>'+money(r.price)+' + '+money(r.total-r.price)+'</small><strong>'+money(r.total)+'</strong>'+(r.is_redeye?tag('红眼','night'):'')+'</div>').join('')+'</div>'+
 (diff?'<b class="save">'+picks[diff>0?0:1].origin+' 省 '+money(Math.abs(diff))+'</b>':'<small>票价 + 接驳费 = 总成本</small>'):empty('暂无可比较报价');
 const titles=['正常作息推荐最低',watch.origins.includes('HKG')&&watch.origins.includes('SZX')?'深港机场成本联比':'出发机场成本联比','最低直飞方案','🏙️ 最佳中转顺玩方案'];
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
     hit.onkeydown=e=>{if(e.key==='Enter'||e.key===' ')hit.click()};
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
 const items=[];
 for(let n=Date.parse(watch.date_start);n<=Date.parse(watch.date_end);n+=86400000){
   const date=new Date(n).toISOString().slice(0,10);
   const values=origins.map(o=>prices.get(date+o));
   items.push({date,label:date.slice(5).replace('-','/'),values,
     tip:[date,...origins.map((o,j)=>o+'  '+(values[j]?money(values[j]):'暂无'))].join('\n')});
 }
 $('keys').innerHTML=origins.map((o,i)=>key(color(i),o)).join('')+(target?key('var(--green)','目标价 '+money(target))+key('var(--amber)','OTA 缓冲线 '+money(buffer)):'');
 if(!prices.size){$('daily').innerHTML=empty('暂无正常作息报价');return}
 chart('daily',items,[...prices.values(),...(buffer?[buffer]:[])],({x,y,L,R,B,width})=>{
   const w=width*.72/origins.length;
   let svg=items.map((item,i)=>item.values.map((v,j)=>v?'<rect x="'+(x(i)-width*.36+j*w)+'" y="'+y(v)+'" width="'+w*.87+'" height="'+(B-y(v))+'" rx="3" fill="'+color(j)+'"/>':'').join('')).join('');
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
 $('list').innerHTML=!html?empty(rows.length?'没有符合筛选条件的航班，可重置筛选':'暂无报价，请运行巡检'):
   compact?'<div class="table"><table><thead><tr><th>航线 / 航班</th><th>时刻 / 中转</th><th>建议与权益</th><th>价格</th><th>评分依据</th><th>核价</th></tr></thead><tbody>'+html+'</tbody></table></div>':html;
}
function reset(){
 pills.forEach((b,i)=>b.classList.toggle('active',!i));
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
function selectWatch(index){
 panel=data.watches[index];$('content').hidden=!panel;
 $('tabs').innerHTML=data.watches.map((p,i)=>'<button class="'+(i===index?'active':'')+'">'+esc(p.watch.name)+'</button>').join('');
 $('tabs').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>selectWatch(i));
 if(!panel){$('tabs').textContent='暂无启用航线，请打开航线配置';$('stamp').textContent='';$('issues').textContent='';return}
 watch=panel.watch;
 rows=panel.offers.map(r=>({...r,...panel.routes[r.route]}));
 const stamp=panel.last_check===undefined?data.last_check:panel.last_check;
 $('stamp').textContent=(live?'':'离线快照 · ')+(stamp?'上次巡检 '+new Date(stamp).toLocaleString('zh-CN',{hour12:false}):'尚未巡检');
 $('tabs').innerHTML+='<small>'+watch.date_start+' 至 '+watch.date_end+' · '+(watch.trip_type==='one-way'?'单程':'往返')+' · '+(watch.nonstop_only?'仅直飞':'最多 '+watch.max_stops+' 次中转')+'</small>';
 $('tabs').querySelectorAll('button').forEach((b,i)=>b.onclick=()=>selectWatch(i));
 const issues=panel.issues||data.issues;
 $('issues').innerHTML=issues.length?'<details><summary>'+issues.length+' 条查询记录</summary>'+issues.map(esc).join('<br>')+'</details>':'';
 $('origin').innerHTML=option('全部出发机场','')+watch.origins.map(o=>option(o)).join('');
 $('airline').innerHTML=option('全部航司','')+[...new Set(rows.flatMap(r=>r.airlines))].filter(Boolean).sort().map(a=>option(a)).join('');
 $('route').innerHTML=panel.routes.map(r=>option(routeName(r)+' · '+dateName(r),r.index)).join('');
 heroes();reset();trend();
}

async function api(path,method='GET',body){
 const opts={method};
 if(body!==undefined){opts.headers={'Content-Type':'application/json'};opts.body=JSON.stringify(body)}
 const res=await fetch('/api/'+path,opts);
 const result=await res.json();
 if(!res.ok) throw Error(result.error||'请求失败');
 return result;
}
async function refresh(id=watch?.id){
 data=await api('dashboard');
 selectWatch(Math.max(0,data.watches.findIndex(p=>p.watch.id===id)));
}
function error(e){$('check').disabled=!live;$('notice').textContent=e.message}
async function poll(start=false){
 const state=await api('status');
 $('check').disabled=state.running;
 $('notice').textContent=state.running?'正在巡检全部启用航线，请稍候…':state.error||'';
 if(state.running)setTimeout(()=>poll().catch(error),1500);
 else if(!start)await refresh();
}
$('check').onclick=async()=>{
 $('check').disabled=true;
 try{await api('check','POST',{});await poll()}catch(e){error(e)}
};
const dialog=document.querySelector('dialog');
$('close').onclick=()=>dialog.close();
$('manage').onclick=async()=>{
 try{
   watches=live?await api('watches'):data.watches.map(p=>p.watch);
   $('edit').innerHTML=watches.map((w,i)=>option((w.enabled?'':'[停用] ')+w.name,i)).join('')+(live?option('＋ 新增航线','new'):'');
   $('edit').value=String(Math.max(0,watches.findIndex(w=>w.id===watch?.id)));
   if(!watches.length)$('edit').value='new';
   editor();dialog.showModal();
 }catch(e){error(e)}
};
const fields=[
 ['id','航线 ID','text'],['name','名称','text'],['origins','出发机场（逗号分隔）','text'],['destinations','到达机场（逗号分隔）','text'],
 ['date_start','开始日期','date'],['date_end','结束日期','date'],['target_price_cny','目标价（可留空）','number','min="0.01" step="any"'],
 ['max_stops','最多中转次数','number','min="0"'],['redeye_start_hour','红眼开始（含）','number','min="0" max="23"'],
 ['redeye_end_hour','红眼结束（不含）','number','min="0" max="23"'],['redeye_override_ratio','红眼豁免比例','number','min="0.000001" max="1" step="any"'],
 ['stay_days','往返停留天数（单程留空）','text'],['avoid_redeye','避开红眼','checkbox'],['nonstop_only','仅直飞','checkbox'],['enabled','启用监控','checkbox']
];
function editor(){
 const old=watches[$('edit').value], w=old||{enabled:true,max_stops:1,avoid_redeye:true,redeye_start_hour:0,redeye_end_hour:5,redeye_override_ratio:.55};
 $('feedback').textContent='';
 $('form').innerHTML=fields.map(([k,title,type,attrs=''])=>'<label>'+title+' <input name="'+k+'" type="'+type+'" '+attrs+
   (!live||old&&k==='id'?' disabled':'')+(type==='checkbox'?(w[k]?' checked':''):' value="'+esc(w[k])+'"'+(['target_price_cny','stay_days'].includes(k)?'':' required'))+'></label>').join('')+
   (live?'<small>机场使用三字码，如 SZX,HKG。停留天数可用逗号分隔。保存后请重新巡检以补齐报价。</small><button class="primary">保存航线</button>':'<small>离线快照只读，运行 ./run_web.sh 可编辑配置。</small>');
}
$('edit').onchange=editor;
$('form').onsubmit=async e=>{
 e.preventDefault();
 const old=watches[$('edit').value],body={};
 for(const [k,,type] of fields){
   const input=e.target.elements[k],v=input.value.trim();
   body[k]=type==='checkbox'?input.checked:type==='number'?(v?Number(v):null):v;
 }
 for(const k of ['origins','destinations']) body[k]=body[k].toUpperCase().split(/[,，]/).map(s=>s.trim());
 body.stay_days=body.stay_days?body.stay_days.split(/[,，]/).map(Number):[];
 body.trip_type=body.stay_days.length?'round-trip':'one-way';
 try{
   await api('watches'+(old?'/'+encodeURIComponent(old.id):''),old?'PUT':'POST',body);
   await refresh(body.id);dialog.close();$('notice').textContent='航线已保存，重新巡检可获取最新报价。';
 }catch(e){$('feedback').textContent=e.message}
};
if(live){refresh().then(()=>poll(true)).catch(error)}
else{
 $('check').disabled=true;$('check').title='离线快照无法巡检，请启动 ./run_web.sh';
 selectWatch(0);
}
