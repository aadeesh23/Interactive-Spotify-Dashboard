// Rendering helpers; user metadata is escaped before entering markup.
export const $ = id => document.getElementById(id);
export const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const palette = ['#c3ee9a','#e2a17f','#93c8db','#beacf0','#e9d68e','#82c7ad','#e49bb6','#abc1f4'];
let zone = 'America/Los_Angeles';
export function setZone(value) { zone = value; }
export function format(value, key = '') {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') {
    if (key !== "lift_ratio" && /rate|share|precision|recall|hit_at|known_context|lift|vocabulary_coverage/.test(key)) return (100*value).toFixed(1)+'%';
    return value.toLocaleString(undefined, {maximumFractionDigits:Number.isInteger(value)?0:3});
  }
  if (/^\d{4}-\d\d-\d\d[ T]/.test(value)) return new Date(value.replace(' ','T').replace(/(\.\d{3})\d+/,'$1')).toLocaleString(undefined, {timeZone:zone,year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  return String(value);
}
export function table(id, rows, columns, onClick) {
  const target = $(id); target.classList.remove('error'); if (!rows.length) { target.innerHTML='<div class="empty">No qualifying results in this range.</div>'; return; }
  let ordered=[...rows], ascending=false, page=0;const pageSize=25;
  const draw = () => {
    target.innerHTML='<div class="table-wrap"><table><thead><tr>'+columns.map(([key,label])=>`<th scope="col" data-key="${escape(key)}" tabindex="0">${escape(label)} ↕</th>`).join('')+'</tr></thead><tbody>'+ordered.slice(page*pageSize,(page+1)*pageSize).map((row,i)=>`<tr data-row="${i+page*pageSize}" ${onClick?'class="clickable" tabindex="0"':''}>`+columns.map(([key])=>`<td>${escape(format(row[key],key))}</td>`).join('')+'</tr>').join('')+'</tbody></table></div><div class="table-actions">'+(rows.length>pageSize?`<span>${page*pageSize+1}–${Math.min((page+1)*pageSize,rows.length)} of ${format(rows.length)}</span><button data-prev ${page===0?'disabled':''} aria-label="Previous page">←</button><button data-next ${(page+1)*pageSize>=rows.length?'disabled':''} aria-label="Next page">→</button>`:'')+'<button data-download type="button">Download all CSV ↓</button></div>';
    target.querySelectorAll('th').forEach(th=>{
      const sort=()=>{ascending=!ascending;page=0;ordered.sort((a,b)=>{let x=a[th.dataset.key],y=b[th.dataset.key];return (typeof x==='number'&&typeof y==='number'?x-y:String(x??'').localeCompare(String(y??'')))*(ascending?1:-1)});draw();};
      th.onclick=sort;th.onkeydown=e=>{if(e.key==='Enter')sort()};
    });
    if(onClick) target.querySelectorAll('tbody tr').forEach(tr=>{tr.onclick=()=>onClick(ordered[Number(tr.dataset.row)]);tr.onkeydown=e=>{if(e.key==='Enter')tr.click()};});
    if(rows.length>pageSize){target.querySelector('[data-prev]').onclick=()=>{page--;draw()};target.querySelector('[data-next]').onclick=()=>{page++;draw()};}
    target.querySelector('[data-download]').onclick=()=>{
      const cell=value=>'"'+(typeof value==='string'?value.replace(/^[=+@-]/,"'$&"):String(value??'')).replace(/"/g,'""')+'"';
      download(id+'.csv', [columns.map(c=>cell(c[1])).join(','),...ordered.map(r=>columns.map(c=>cell(r[c[0]])).join(','))].join('\n'),'text/csv');
    };
  }; draw();
}
export function download(name, content, type='application/json') {
  const url=URL.createObjectURL(new Blob([content],{type}));const link=document.createElement('a');link.href=url;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
export function chart(id, traces, layout={}) {
  return Plotly.react(id,traces,{paper_bgcolor:'transparent',plot_bgcolor:'transparent',font:{family:'Inter, -apple-system, sans-serif',size:11,color:'#a4b2a8'},colorway:palette,
    margin:{t:25,r:16,b:45,l:52},xaxis:{gridcolor:'#2c372f',zeroline:false},yaxis:{gridcolor:'#2c372f',zeroline:false},
    legend:{orientation:'h',y:-.22},hovermode:'x unified',...layout},{responsive:true,displaylogo:false,scrollZoom:false});
}
export function line(id, rows, x, y, name, color=palette[0]) {
  chart(id,[{x:rows.map(r=>r[x]),y:rows.map(r=>r[y]),name,type:'scatter',mode:'lines',connectgaps:false,line:{color,width:2},fill:'tozeroy',fillcolor:color+'13'}]);
}
export function showOverview(data, pick) {
  const s=data.summary;
  $('stats').innerHTML=[['Qualifying plays',s.qualifying_plays,'Within the selected range'],['Measured hours',Math.round(s.measured_hours),'Including short plays'],['Distinct recordings',s.songs,'Matching releases grouped'],['Artists',s.artist_labels,'Normalized saved artist labels']].map(([label,n,note])=>`<div class="stat"><small>${label}</small><b>${format(n)}</b><span>${note}</span></div>`).join('');
  line('hours-chart',data.months,'month','hours','Listening hours');
  table('top-songs',data.tracks,[['label','Song'],['plays','Plays'],['hours','Hours']],r=>pick('song',r.id,r.label));
  table('top-artists',data.artists,[['artist','Artist'],['plays','Plays'],['songs','Songs']],r=>pick('artist',r.artist,r.artist));
  table('repeats',data.repeats,[['label','Song'],['max_run','Run'],['repeat_start','Started'],['repeat_end','Ended']]);
  table('bursts',data.bursts,[['label','Song'],['peak_day_plays','Plays'],['peak_date','Date'],['peak_day_share','Share of range']]);
  table('transitions',data.transitions,[['from','From'],['to','To'],['count','Count'],['share','Share of changes']]);
  for(const n of [3,4])table('sequence'+n,data.sequences[n],[['sequence','Sequence'],['count','Count'],['last_seen','Last observed'],['cycle','Returns to start']]);
  table('skips',data.skips,[['label','Song'],['skip_rate','Skip flag rate'],['skip_known','Known flags'],['forward_rate','Forward-button rate']]);
  table('flag-quality',data.flag_quality,[['year','Year'],['events','Events'],['skip_rate','Skip flag rate'],['forward_rate','Forward-button rate']]);
  for(const context of ['shuffle','offline'])table(context+'-context',data.contexts[context],[['context','Setting'],['events','Events'],['qualifying_share','Qualifying share'],['hours','Hours'],['forward_rate','Forward-button rate']]);
  table('end-reasons',data.end_reasons,[['reason','Playback end reason'],['events','Events'],['share','Share']]);
  table('platforms',data.platforms,[['platform','Platform'],['hours','Hours'],['skip_rate','Skip rate']]);
  table('new-artists',data.new_artists,[['artist','Artist'],['first_seen','First observed'],['plays','Plays']]);
  const months=[...new Set(data.contributors.map(r=>r.month))].reverse();
  $('shift-month').innerHTML=months.map(m=>`<option>${escape(m)}</option>`).join('');
  const showShift=()=>{const rows=data.contributors.filter(r=>r.month===$('shift-month').value);table('contributors',rows,[['artist','Artist'],['share_before','Previous share'],['share_after','New share'],['plays_before','Prior month plays'],['plays_after','Month plays']]);
    chart('contributors-chart',[{x:rows.map(r=>r.change),y:rows.map(r=>r.artist),type:'bar',orientation:'h',marker:{color:rows.map(r=>r.change>=0?palette[0]:palette[1])},hovertemplate:'%{y}<br>%{x:+.1%} share change<extra></extra>'}],{margin:{l:130,t:20,b:35,r:20},xaxis:{gridcolor:'#2c372f',tickformat:'.0%'},height:270});};
  $('shift-month').onchange=showShift;showShift();
  chart('habits-chart',[{z:data.habits,x:Array.from({length:24},(_,i)=>i),y:['Mon','Tue','Wed','Thu','Fri','Sat','Sun'],type:'heatmap',colorscale:[[0,'#1d2920'],[1,'#c3ee9a']],hovertemplate:'%{y} %{x}:00<br>%{z:.1f} hours<extra></extra>'}],{margin:{t:20,r:40,b:35,l:45}});
  chart('discovery-chart',[{x:data.discovery.map(r=>r.month),y:data.discovery.map(r=>r.artists_first_seen),type:'bar',marker:{color:palette[1]},name:'Artists first observed'}]);
  const sparse=data.taste.filter(r=>r.low_support&&r.distance!==null);
  chart('taste-chart',[{x:data.taste.map(r=>r.month),y:data.taste.map(r=>r.distance),name:'Artist mix distance',mode:'lines',line:{color:palette[2]},connectgaps:false},
    {x:sparse.map(r=>r.month),y:sparse.map(r=>r.distance),text:sparse.map(r=>`${r.plays} plays / ${r.observed_days} observed days; previous ${r.previous_plays} plays / ${r.previous_days} days`),name:'Limited support',mode:'markers',marker:{color:palette[1],size:8},hovertemplate:'%{x}<br>%{text}<extra>Limited support</extra>'}]);
  $('data-notes').textContent=`Selected records: ${format(s.from)} through ${format(s.through)}. ${format(s.events)} events, ${format(s.unknown_duration_events)} with unknown duration. Skip flags cover ${format(s.skip_flag_coverage,'share')}. Counts describe supplied data only.`;
}
export function showML(data, pick) {
  $('ml-results').hidden=false;
  const groups=[...new Set(data.clusters.map(r=>r.group))];
  chart('cluster-chart',groups.map((g,i)=>{const rows=data.clusters.filter(r=>r.group===g);return {x:rows.map(r=>r.x),y:rows.map(r=>r.y),text:rows.map(r=>r.label),customdata:rows.map(r=>r.id),name:'Group '+g+' · '+data.cluster_info.descriptions.find(r=>r.group===g).name,mode:'markers',type:'scattergl',marker:{size:5,opacity:.6,color:palette[i]},hovertemplate:'%{text}<extra>%{fullData.name}</extra>'}}),{hovermode:'closest'}).then(()=>{
    $('cluster-chart').removeAllListeners?.('plotly_click');$('cluster-chart').on('plotly_click',event=>{const point=event.points[0];pick('song',point.customdata,point.text)});
  });
  $('cluster-note').textContent=`${data.cluster_info.note} Separation: ${data.cluster_info.silhouette??'unavailable'}.`;
  table('profiles',data.profiles,[['group','Group'],['name','Strongest characteristic'],['plays','Median plays'],['mean_seconds','Seconds'],['forward_rate','Forward-button rate'],['peak_day_share','Peak share'],['max_run','Repeat run']]);
  $('recommendation-note').textContent=`${data.recommendation_info.model}. ${data.recommendation_info.training_rows.toLocaleString()} training examples; ${data.recommendation_info.positive_examples.toLocaleString()} positive returns. ${data.recommendation_info.fallback_reason||''} ${data.recommendation_info.note}`;
  table('recommendations',data.recommendations,[['label','Song'],['score','Relative score'],['reason','Context']]);
  $('anomaly-note').textContent=`${data.anomaly_info.note} Scored ${data.anomaly_info.scored_days} of ${data.anomaly_info.observed_days} observed days. Median rank correlation across two seeds: ${format(data.anomaly_info.seed_rank_correlation)}.`;
  line('anomaly-chart',data.daily,'day','anomaly_score','Unusual-day score',palette[1]);
  table('anomalies',data.anomalies,[['day','Date'],['anomaly_score','Score'],['reason','What happened'],['hour_ratio','Hours / prior median']]);
}
export function showEvaluation(data) {
  $('evaluation-results').innerHTML='<h3 class="spaced">Next-song prediction</h3><p id="next-note"></p><p class="caption">Hit @ 10 is the fraction of observed next songs found in the top ten predictions. MRR also rewards a higher rank; 1 is perfect. Unknown targets count as misses.</p><div id="next-eval-chart" class="chart"></div><div id="next-eval"></div><h3 class="spaced">Resurfacing favorites</h3><p id="rec-note"></p><p class="caption">Precision @ 20 is the share of the top twenty candidates actually heard in the following 30 days. Recall is the fraction of returning candidates captured. Average precision assesses the entire ranking.</p><div id="rec-eval-chart" class="chart"></div><div id="rec-eval"></div><h3 class="spaced">Cluster stability</h3><p id="stability-note"></p><p class="caption">Silhouette measures separation (−1 to 1). Adjusted Rand index measures agreement after fitting again (1 is identical). Neither measures musical quality.</p><div id="cluster-eval"></div><button id="download-eval" class="subtle">Download evaluation JSON ↓</button>';
  $('next-note').textContent=data.next_song.note;$('rec-note').textContent=data.rediscovery.note;$('stability-note').textContent=data.clusters.note;
  table('next-eval',data.next_song.folds,[['cutoff','Train before'],['model','Model'],['samples','Test examples'],['hit_at_10','Hit @ 10'],['mrr_at_10','MRR @ 10'],['known_context','Known context'],['lift','Lift vs recent'],['lift_low','95% lower'],['lift_high','95% upper']]);
  const breakdown=document.createElement('div');breakdown.innerHTML='<h3 class="spaced">Ordered versus shuffled listening</h3><p class="caption">Sequence models mainly learn recurring order, including albums and playlists. Shuffle can be substantially harder to predict. Unknown flags remain separate.</p><div id="shuffle-eval"></div>';$('next-eval').after(breakdown);
  table('shuffle-eval',data.next_song.shuffle_breakdown||[],[['cutoff','Train before'],['model','Model'],['shuffle','Playback context'],['samples','Examples'],['hit_at_10','Hit @ 10']]);
  table('rec-eval',data.rediscovery.folds,[['cutoff','Train before'],['model','Model'],['candidates','Candidates'],['returned','Returned'],['precision_at_20','Precision @ 20'],['recall_at_20','Recall @ 20'],['average_precision','Avg precision']]);
  table('cluster-eval',data.clusters.rows,[['groups','Groups'],['songs','Songs'],['silhouette','Separation'],['seed_ari','Seed stability'],['bootstrap_ari','Resample stability'],['smallest_group','Smallest group']]);
  for(const [id,rows,metric] of [['next-eval-chart',data.next_song.folds,'hit_at_10'],['rec-eval-chart',data.rediscovery.folds,'precision_at_20']]){
    const methods=[...new Set(rows.map(r=>r.model))];
    chart(id,methods.map(method=>{const part=rows.filter(r=>r.model===method);return {name:method,x:part.map(r=>r.cutoff),y:part.map(r=>r[metric]),type:'bar'}}),{barmode:'group',yaxis:{gridcolor:'#2c372f',tickformat:'.0%'}});
  }
  $('download-eval').onclick=()=>download('listening-evaluation.json',JSON.stringify(data,null,2));
}
