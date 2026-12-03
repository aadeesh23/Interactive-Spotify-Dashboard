import {$,escape,format,table,chart,showOverview,showML,showEvaluation,setZone,palette} from '/ui.js';
import {initializeSessions,resetSessions} from '/sessions.js';
let meta, selection=new Map(), generation=0, searchTimer, activeRange={}, timelineRequest=0;
const values=()=>({start:$('start').value,end:$('end').value,limit:$('limit').value});
async function api(name,extra={},options={}) {
  const response=await fetch('/api/'+name+'?'+new URLSearchParams({...activeRange,...extra}),options);
  const result=await response.json();if(!response.ok)throw new Error(result.error||'Request failed');return result;
}
function error(target,e){$(target).textContent=e.message;$(target).classList.add('error');}
async function choices(){
  const kind=$('kind').value, query=$('search').value, epoch=generation;
  try {
    const rows=await api('options',{kind,q:query});if(epoch!==generation||kind!==$('kind').value||query!==$('search').value)return;
    $('choices').innerHTML=rows.map(r=>`<label class="choice"><input type="checkbox" value="${escape(r.id)}" ${selection.has(r.id)?'checked':''}><span>${escape(r.label)}</span><small>${format(r.plays)}</small></label>`).join('')||'<div class="empty">No matches in this date range.</div>';
    $('choices').querySelectorAll('input').forEach(box=>box.onchange=()=>{
      if(box.checked&&selection.size>=12){box.checked=false;return;}
      if(box.checked)selection.set(box.value,rows.find(r=>r.id===box.value).label);else selection.delete(box.value);
      updateTimeline();
    });
  }catch(e){error('status',e);}
}
async function updateTimeline(){
  $('selected').innerHTML=[...selection].map(([key,label],i)=>`<button class="chip" style="color:${palette[i%palette.length]}" data-id="${escape(key)}">${escape(label)} ×</button>`).join('');
  $('selected').querySelectorAll('button').forEach(b=>b.onclick=()=>{selection.delete(b.dataset.id);choices();updateTimeline()});
  const epoch=generation,request=++timelineRequest,ids=JSON.stringify([...selection.keys()]),kind=$('kind').value;
  try{
    const rows=await api('timeline',{ids,kind,bucket:$('bucket').value,metric:$('metric').value});
    if(epoch!==generation||request!==timelineRequest||ids!==JSON.stringify([...selection.keys()])||kind!==$('kind').value)return;
    chart('timeline-chart',rows.map(r=>({...r,type:'scatter',mode:'lines',connectgaps:false})),{showlegend:rows.length<=4,yaxis:{gridcolor:'#2c372f',title:{text:$('metric').selectedOptions[0].text},tickformat:['share','skip_rate'].includes($('metric').value)?'.0%':undefined},annotations:rows.length?[]:[{text:'Select a song or artist to start exploring',showarrow:false,xref:'paper',yref:'paper',x:.5,y:.5,font:{color:'#a4b2a8'}}]});
  }catch(e){error('status',e);}
}
async function pick(kind,id,label){
  if($('kind').value!==kind){selection.clear();$('kind').value=kind;}
  if(selection.size<12)selection.set(id,label);
  $('search').value='';await choices();await updateTimeline();$('explore').scrollIntoView({behavior:'smooth'});
}
async function refresh(){
  if(!$('filters').reportValidity())return;
  if($('start').value>$('end').value){error('status',new Error('Start date must be on or before end date.'));return;}
  const epoch=++generation;
  activeRange=values();document.body.classList.add('range-pending');document.body.classList.remove('range-empty');
  $('status').classList.remove('error');$('status').textContent='Computing this date range…';
  $('ml-results').hidden=true;$('evaluation-results').replaceChildren();$('rediscovery-results').replaceChildren();$('predictions').replaceChildren();
  resetSessions();
  $('ml-status').textContent='';$('evaluation-status').textContent='';selection.clear();
  history.replaceState({},'', '?'+new URLSearchParams(values()));
  try{
    const data=await api('overview');if(epoch!==generation)return;
    showOverview(data,pick);document.body.classList.remove('range-pending');
    const s=data.summary;
    $('status').textContent=`${format(s.events)} saved events · ${$('start').value} → ${$('end').value} inclusive · counts require ${meta.threshold}s or unknown API duration. Actual last record: ${format(s.through)}.`;
    await choices();await updateTimeline();
  }catch(e){if(epoch===generation){error('status',e);document.body.classList.remove('range-pending');document.body.classList.add('range-empty');}}
}
async function run(buttonId,statusId,endpoint,render,extra={},options={}){
  const button=$(buttonId),epoch=generation,range={...activeRange};button.disabled=true;$(statusId).classList.remove('error');$(statusId).textContent='Working on your selected history… This can take a minute for long ranges.';
  try{const data=await api(endpoint,extra,options);if(epoch===generation){render(data);$(statusId).textContent='Complete for '+range.start+' through '+range.end+'.';}}
  catch(e){if(epoch===generation)error(statusId,e);}finally{button.disabled=false;}
}
async function initialize(){
  try{
    meta=await api('meta');setZone(meta.timezone);
    if(meta.empty){document.body.classList.add('range-empty');$('coverage').textContent='No history imported';$('status').textContent='Select your Extended streaming history ZIP above to start.';return;}
    document.body.classList.remove('range-empty');
    const query=new URLSearchParams(location.search);
    $('start').value=query.get('start')||meta.first;$('end').value=query.get('end')||meta.last;
    $('limit').value=query.get('limit')||30;
    $('zone').textContent=meta.timezone;$('coverage').textContent=`${meta.first} — ${meta.last}`;
    $('filters').onsubmit=e=>{e.preventDefault();refresh()};
    $('use-lookback').onclick=()=>{if(!$('lookback').reportValidity())return;const n=Number($('lookback').value);if(!Number.isInteger(n)||n<1){error('status',new Error('Lookback must be a positive whole number.'));return;}const start=new Date($('end').value+'T12:00:00Z');start.setUTCDate(start.getUTCDate()-n+1);$('start').value=start.toISOString().slice(0,10);refresh();};
    document.querySelectorAll('[data-days]').forEach(b=>b.onclick=()=>{
      const end=new Date($('end').value+'T12:00:00Z');if(b.dataset.days==='all'){$('start').value=meta.first;$('end').value=meta.last;}
      else{end.setUTCDate(end.getUTCDate()-Number(b.dataset.days)+1);$('start').value=end.toISOString().slice(0,10);}refresh();
    });
    $('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(choices,200)};
    $('kind').onchange=()=>{selection.clear();$('search').value='';choices();updateTimeline()};
    for(const id of ['bucket','metric'])$(id).onchange=updateTimeline;
    $('clear-selection').onclick=()=>{selection.clear();choices();updateTimeline()};
    $('run-ml').onclick=()=>{if($('quiet').reportValidity())run('run-ml','ml-status','ml',data=>showML(data,pick),{method:$('recommend-method').value,quiet:$('quiet').value,groups:$('groups').value});};
    $('run-evaluation').onclick=()=>run('run-evaluation','evaluation-status','evaluate',showEvaluation);
    $('run-rediscovery').onclick=async()=>{
      $('rediscovery-results').textContent='Finding earlier favorites…';const epoch=generation;
      try{const rows=await api('rediscovery',{ambiguous:$('include-ambiguous').checked});if(epoch!==generation)return;table('rediscovery-results',rows,[['track','Song'],['artist','Artist'],['plays','Earlier plays'],['last_heard','Last heard before range'],['review_note','Identity review']]);}
      catch(e){error('rediscovery-results',e)};
    };
    $('predict').onclick=async()=>{
      if($('kind').value!=='song'||!selection.size||selection.size>2){error('predictions',new Error('Select exactly one or two songs in the explorer first.'));return;}
      const epoch=generation;
      try{const rows=await api('next',{ids:JSON.stringify([...selection.keys()].slice(-2))});if(epoch===generation)table('predictions',rows,[['song','Predicted next song'],['score','Relative score'],['observed_pair_count','Observed pair count']]);}
      catch(e){error('predictions',e)};
    };
    const updateNav=()=>{const sections=[...document.querySelectorAll('main>section')];const current=sections.filter(s=>s.getBoundingClientRect().top<=180).at(-1)||sections[0];document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash==='#'+current.id));};
    addEventListener('scroll',updateNav,{passive:true});updateNav();
    initializeSessions({api,run,pick,selected:()=>({kind:$('kind').value,ids:[...selection.keys()]}),epoch:()=>generation});
    await refresh();
  }catch(e){error('status',e);}
}
$('import-history').onsubmit=async event=>{
  event.preventDefault();const file=$('history-zip').files[0];if(!file)return;
  if(file.size>512*1024*1024){error('import-status',new Error('Choose a ZIP up to 512 MB.'));return;}
  const button=$('import-button');button.disabled=true;$('import-status').classList.remove('error');
  $('import-status').textContent='Importing on this computer. Keep this page open…';
  try{
    const response=await fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/zip'},body:file});
    const result=await response.json();if(!response.ok)throw new Error(result.error||'Import failed');
    location.href='/';
  }catch(e){error('import-status',e);}finally{button.disabled=false;}
};
initialize();
