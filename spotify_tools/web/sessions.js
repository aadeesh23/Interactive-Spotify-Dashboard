import {$,escape,format,table,chart,download,palette} from '/ui.js';
const resultIds=['consistency-results','session-results','artist-results','session-eval-results','public-results'];
export function resetSessions(){
  resultIds.forEach(id=>$(id).hidden=true);$('session-detail-card').hidden=true;$('download-playlist').hidden=true;$('relationship-matrix').hidden=true;
  for(const id of ['relationship-table','pair-sessions-table','session-playlist-table','relationship-note','session-playlist-note','consistency-status','session-status','relationship-status','artist-status','session-eval-status','public-status'])$(id).replaceChildren();
}
export function initializeSessions({api,run,pick,selected,epoch}){
  const settings=()=>({gap:$('session-gap').value,minimum:$('session-minimum').value,reach:$('session-reach').value,half_life:$('relationship-memory').value});
  const valid=()=>['session-gap','session-minimum'].every(id=>$(id).reportValidity());
  const seeds=kind=>{const value=selected();if(value.kind!==kind||!value.ids.length)throw new Error(`Select ${kind==='song'?'one or more songs':'an artist'} in the explorer first.`);return value.ids;};
  const failure=(id,e)=>{$(id).textContent=e.message;$(id).classList.add('error');};
  setupArtistModels({api,run,pick,selected,epoch},settings,valid);
  setupPublic({run,selected});
  let detailRequest=0;
  const detail=async (row,gap)=>{
    const generation=epoch(),request=++detailRequest;
    try{const data=await api('session-detail',{gap,session:row.id,session_start:row.start,session_end:row.end});if(generation!==epoch()||request!==detailRequest)return;
      $('session-detail-card').hidden=false;$('session-detail-title').textContent=`${format(data.summary.start)} · ${format(data.summary.plays)} qualifying plays`;
      const known=data.rows.filter(r=>r.seconds!==null);
      chart('session-timeline',[{type:'bar',orientation:'h',base:known.map(r=>(Date.parse(r.estimated_start)-Date.parse(data.summary.start))/60000),x:known.map(r=>r.seconds/60),y:known.map((r,i)=>i+1),
        text:known.map(r=>`${escape(r.track)} — ${escape(r.artist)}<br>${format(r.ts)} · ${format(r.seconds)} seconds`),marker:{color:known.map(r=>r.qualified?palette[0]:palette[1])},hovertemplate:'%{text}<extra></extra>'}],
        {xaxis:{title:{text:'Minutes from estimated session start'},gridcolor:'#2c372f'},yaxis:{title:{text:'Known-duration event order'},autorange:'reversed',gridcolor:'#2c372f'},hovermode:'closest'});
      table('session-events',data.rows,[['ts','Recorded time'],['track','Song'],['artist','Artist'],['seconds','Seconds'],['qualified','Counted play'],['reason_end','Ended by'],['shuffle','Shuffle']],r=>pick('song',r.uri,r.track+' — '+r.artist));
      $('session-detail-card').scrollIntoView({behavior:'smooth'});
    }catch(e){if(generation===epoch())failure('session-status',e)}
  };
  setupRelationships({api,run,pick,selected,epoch},settings,valid,seeds,failure,detail);
  $('run-sessions').onclick=()=>{if(valid())run('run-sessions','session-status','sessions',data=>{
    $('session-results').hidden=false;const s=data.summary;
    $('session-stats').innerHTML=[['Inferred sessions',s.sessions],['At least two songs',s.multi_song_sessions],['Median minutes',s.median_minutes],['Unknown durations',s.unknown_duration]].map(([name,n])=>`<div class="stat"><small>${name}</small><b>${format(n)}</b></div>`).join('');
    $('session-note').textContent=data.note;
    chart('session-histogram',[{x:data.histogram,type:'histogram',nbinsx:50,marker:{color:palette[0]},name:'Sessions with ≥2 plays'}],{xaxis:{title:{text:'Measured listening minutes'},gridcolor:'#2c372f'},yaxis:{title:{text:'Session count'},gridcolor:'#2c372f'}});
    table('session-boundaries',Object.entries(data.boundaries).map(([reason,count])=>({reason,count})),[['reason','Why a session began'],['count','Count']]);
    table('session-table',data.rows,[['start','Estimated start'],['end','Last record'],['plays','Plays'],['songs','Songs'],['artists','Artists'],['listening_minutes','Minutes'],['leading_artist','Leading artist'],['artist_share','Artist share']],row=>detail(row,data.gap));
  },settings())};
  $('run-consistency').onclick=()=>{if(!$('consistency-min').reportValidity())return;const kind=$('consistency-kind').value;
    run('run-consistency','consistency-status','consistency',data=>{
      $('consistency-results').hidden=false;$('consistency-note').textContent=data.note;$('consistency-insight').textContent=data.insight||'';
      chart('consistency-chart',[{x:data.points.map(r=>r.plays),y:data.points.map(r=>r.consistency),text:data.points.map(r=>escape(r.label)),customdata:data.points.map(r=>r.id),type:'scattergl',mode:'markers',marker:{size:7,opacity:.7,color:data.points.map(r=>r.limited_support?palette[1]:palette[0])},hovertemplate:'%{text}<br>%{x} plays · consistency %{y:.1%}<extra></extra>'}],
        {hovermode:'closest',xaxis:{title:{text:'Qualifying plays · log scale'},type:'log',gridcolor:'#2c372f'},yaxis:{title:{text:'Consistency'},tickformat:'.0%',range:[0,Math.min(1.03,Math.max(.1,...data.points.map(r=>r.consistency*1.15)))],gridcolor:'#2c372f'}}).then(()=>{
          $('consistency-chart').removeAllListeners?.('plotly_click');$('consistency-chart').on('plotly_click',e=>{const p=e.points[0];pick(kind,p.customdata,data.points.find(r=>r.id===p.customdata).label)});
        });
      table('consistency-table',data.rows,[['label',kind==='song'?'Song':'Artist'],['plays','Plays'],['consistency','Consistency (0–1)'],['active_weeks','Active weeks'],['observed_weeks','Eligible weeks'],['active_week_share','Week coverage'],['effective_weeks','Effective weeks'],['evenness','Evenness (0–1)'],['peak_week_share','Peak week share'],['limited_support','Limited support']],r=>pick(kind,r.id,r.label));
    },{kind,since_first:$('consistency-scope').value,min_plays:$('consistency-min').value})};
}
function setupRelationships({api,run,pick,selected,epoch},settings,valid,seeds,failure,detail){
  $('run-relationships').onclick=()=>{try{if(!valid())return;run('run-relationships','relationship-status','relationships',data=>{
    const m=data.matrix;$('relationship-matrix').hidden=m.ids.length<2;
    if(m.ids.length>=2)chart('relationship-matrix',[{type:'heatmap',z:m.affinity,x:m.labels.map((s,i)=>i+1),y:m.labels.map((s,i)=>i+1),customdata:m.labels.map((left,i)=>m.labels.map((right,j)=>escape(left)+'<br>'+escape(right)+'<br>'+m.shared_sessions[i][j]+' shared sessions')),colorscale:[[0,'#1d2920'],[1,'#c3ee9a']],hovertemplate:'%{customdata}<br>Affinity %{z:.3f}<extra></extra>'}],{xaxis:{title:{text:'Seed selection order'},dtick:1},yaxis:{title:{text:'Seed selection order'},dtick:1},hovermode:'closest'});
    $('relationship-note').textContent=`${data.known_seeds} known seeds · ${format(data.eligible_songs)} eligible songs. ${data.note}`;
    table('relationship-table',data.rows,[['label','Related song'],['score','Affinity'],['strongest_seed','Connected by'],['supporting_seeds','Supporting seeds'],['shared_sessions','Shared sessions'],['conditional_share','Given strongest seed'],['cosine','Cosine'],['jaccard','Jaccard'],['lift_ratio','Lift ×']],r=>pick('song',r.id,r.label));
  },{...settings(),ids:JSON.stringify(seeds('song')),method:$('relationship-method').value})}catch(e){failure('relationship-status',e)}};
  $('run-pair-sessions').onclick=()=>{try{if(valid())run('run-pair-sessions','relationship-status','pair-sessions',data=>{
    $('relationship-note').textContent=`${data.total} shared sessions. ${data.note}`;table('pair-sessions-table',data.rows,[['start','Estimated start'],['end','Last record'],['plays','Plays'],['songs','Songs'],['listening_minutes','Minutes']],row=>detail(row,data.gap));
  },{...settings(),ids:JSON.stringify(seeds('song'))})}catch(e){failure('relationship-status',e)}};
  $('run-session-playlist').onclick=()=>{try{if(!valid())return;run('run-session-playlist','relationship-status','session-playlist',data=>{
    $('session-playlist-note').textContent=`${data.summary.songs} songs · ${data.summary.artists} artists · mean consistency ${format(data.summary.mean_consistency)}. ${data.note}`;
    table('session-playlist-table',data.rows,[['position','#'],['track','Song'],['artist','Artist'],['score','Affinity'],['consistency','Consistency (0–1)'],['from_song','Previous song'],['connected_by','Connected by'],['shared_sessions','Shared sessions'],['uri','Spotify URI']]);
    $('download-playlist').hidden=!data.rows.length;$('download-playlist').onclick=()=>download('listening-session-playlist.txt',data.rows.map(r=>'https://open.spotify.com/track/'+r.uri.split(':').at(-1)).join('\n'),'text/plain');
  },{...settings(),ids:JSON.stringify(seeds('song')),method:$('relationship-method').value,diversity:$('playlist-diversity').value,steadiness:$('playlist-steadiness').value})}catch(e){failure('relationship-status',e)}};
}
function setupArtistModels({api,run,pick,selected,epoch},settings,valid){
  $('run-artists').onclick=()=>{if(!valid())return;if(!$('map-minimum').reportValidity())return;const value=selected(),kind=$('map-kind').value;run('run-artists','artist-status','artist-groups',data=>{
    $('artist-results').hidden=false;$('artist-note').textContent=`${data.note} Separation: ${format(data.silhouette)}. Agreement across two seeds: ${format(data.seed_ari)}. Items with public artist tags used: ${format(data.metadata_items)} of ${format(data.rows.length)}.`;
    const groups=[...new Set(data.rows.map(r=>r.group))];
    chart('artist-map',groups.map(group=>{const rows=data.rows.filter(r=>r.group===group);return {x:rows.map(r=>r.x),y:rows.map(r=>r.y),text:rows.map(r=>escape(r.label)),customdata:rows.map(r=>r.id),mode:'markers',type:'scattergl',name:'Group '+group,marker:{size:rows.map(r=>Math.min(18,5+Math.log1p(r.sessions))),opacity:.7},hovertemplate:'%{text}<extra>%{fullData.name}</extra>'}}),{hovermode:'closest'}).then(()=>{
      $('artist-map').removeAllListeners?.('plotly_click');$('artist-map').on('plotly_click',e=>{const id=e.points[0].customdata;pick(kind,id,data.rows.find(r=>r.id===id).label)});
    });
    table('artist-profiles',data.profiles,[['group','Group'],['items','Members'],['examples','Most observed members'],['sessions_median','Median sessions']]);
    table('artist-members',data.rows,[['label',kind==='song'?'Song':'Artist'],['group','Group'],['sessions','Sessions'],['plays','Plays'],['genres','Cached artist genres']],r=>pick(kind,r.id,r.label));
    table('artist-neighbors',data.neighbors,[['label','Neighbor'],['shared_sessions','Shared sessions'],['score','Affinity'],['conditional_share','Given selected item']],r=>pick(kind,r.id,r.label));
  },{...settings(),kind,map_minimum:$('map-minimum').value,artist_groups:$('artist-group-count').value,dimensions:$('artist-dimensions').value,genre_weight:$('genre-weight').value,ids:JSON.stringify(value.kind===kind?value.ids:[])})};
  $('run-artist-validation').onclick=()=>{if(valid())run('run-artist-validation','artist-validation-status','artist-validation',data=>{
    $('artist-validation-note').textContent=data.note;table('artist-validation-table',data.rows,[['groups','Groups'],['items','Items'],['silhouette','Separation'],['seed_ari','Seed agreement'],['bootstrap_ari','Resample agreement'],['smallest_group','Smallest group'],['retained_share','Resample coverage']]);
  },{...settings(),kind:$('map-kind').value,map_minimum:$('map-minimum').value,dimensions:$('artist-dimensions').value})};
  $('run-session-eval').onclick=()=>{if(!valid())return;run('run-session-eval','session-eval-status','session-evaluate',data=>{
    $('session-eval-results').hidden=false;$('session-eval-note').textContent=data.note;
    const methods=[...new Set(data.rows.map(r=>r.method))];
    chart('session-eval-chart',methods.map(method=>{const rows=data.rows.filter(r=>r.method===method);return {name:method,type:'bar',x:rows.map(r=>r.cutoff),y:rows.map(r=>r.hit_at_10)}}),{barmode:'group',yaxis:{tickformat:'.0%',title:{text:'Next new song · Hit @ 10'},gridcolor:'#2c372f'}});
    table('session-eval-table',data.rows,[['cutoff','Train before'],['method','Method'],['samples','Sessions tested'],['hit_at_10','Hit @ 10'],['mrr_at_10','MRR @ 10'],['remainder_recall','Rest-of-session recall'],['precision_at_10','Rest-of-session precision'],['lift','Lift vs recent'],['lift_low','95% lower'],['lift_high','95% upper'],['vocabulary_coverage','Known target coverage']]);
    table('session-eval-breakdown',data.breakdown,[['cutoff','Train before'],['method','Method'],['shuffle','Shuffle'],['samples','Sessions'],['hit_at_10','Hit @ 10']]);
    $('download-session-eval').onclick=()=>download('session-model-evaluation.json',JSON.stringify(data,null,2));
  },{...settings(),control:$('session-control').checked})};
}
function setupPublic({run,selected}){
  $('refresh-public').onclick=()=>{const value=selected();
    if(value.kind!=='artist'||!value.ids.length){$('public-status').textContent='Select an artist in the explorer first.';return;}
    run('refresh-public','public-status','public-refresh',render,{},
      {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({artist:value.ids.at(-1)})});
  };
  const render=data=>{
    $('public-results').hidden=false;$('public-note').textContent=`${data.matched} matched artists cached. ${data.note}`;
    table('public-table',data.rows,[['artist','Artist'],['plays','Your plays'],['status','Match'],['genres','Public genres'],['fetched_at','Fetched'],['source','Source']],r=>{if(/^https:\/\/www.wikidata.org\/wiki\/Q\d+$/.test(r.source))window.open(r.source,'_blank','noopener,noreferrer')});
    $('public-chart-title').textContent=(data.artist||'Selected artist')+' · listening and article interest';
    $('public-correlation').textContent=`${data.paired_months} complete paired months. Spearman rank correlation: ${format(data.correlation)}. Fetch pageviews in Terminal if the public series is empty.`;
    chart('public-chart',[{x:data.series.map(r=>r.month),y:data.series.map(r=>r.plays),name:'Your qualifying plays',mode:'lines',connectgaps:false},
      {x:data.series.map(r=>r.month),y:data.series.map(r=>r.pageviews),name:'Wikipedia human pageviews',mode:'lines',yaxis:'y2',connectgaps:false}],
      {yaxis:{title:{text:'Your plays'},gridcolor:'#2c372f'},yaxis2:{title:{text:'Article pageviews'},overlaying:'y',side:'right',showgrid:false},margin:{t:25,r:75,b:45,l:52}});
  };
  $('run-public').onclick=()=>{const value=selected();run('run-public','public-status','public-context',render,{ids:JSON.stringify(value.kind==='artist'?value.ids:[])})};
}
