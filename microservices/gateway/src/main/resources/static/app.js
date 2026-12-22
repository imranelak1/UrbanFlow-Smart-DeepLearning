'use strict';
const $=id=>document.getElementById(id);
const names={gcn_lstm:'GCN-LSTM',lstm:'LSTM',gated_gcn_lstm:'GCN-LSTM à porte'};
const fmt=(v,d=2)=>v==null?'—':v.toFixed(d).replace('.',',');
const hours=stamp=>stamp.slice(11,16);
const api=async(path,body)=>{
  const res=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{});
  if(!res.ok)throw Error(({400:'Paramètres incorrects.',409:'Les mesures nécessaires sont incomplètes.',503:'Service indisponible. Vérifiez les conteneurs.'})[res.status]||'Erreur HTTP '+res.status);
  return res.json();
};
let graph, models, revision=0;
function message(text=''){$('message').hidden=!text;$('message').textContent=text}
function showError(e){message(e.message);$('status').className='';$('status').textContent='Requête interrompue'}
function connected(){$('status').className='ok';$('status').textContent='Services connectés'}
function tab(history){
  $('title').textContent=history?'Historique des prévisions':'Prévision du trafic';
  $('work').hidden=history;$('history').hidden=!history;
  $(history?'live':'past').removeAttribute('aria-current');
  $(history?'past':'live').setAttribute('aria-current','page');
  message();
}
function displayGraph(){
  const idx=+$('sensor').value, selected=graph.sensors.find(s=>s.sensorId===idx);
  const pos={};
  for(const s of graph.sensors){
    pos[s.sensorId]=[29+(s.longitude+118.319)*2100,28+(34.042-s.latitude)*4900];
  }
  // Separate co-located markers slightly. The station list always exposes every node.
  for(let k=0;k<24;k++) for(const [i,p] of Object.entries(pos)) for(const [j,q] of Object.entries(pos)){
    if(+i>=+j)continue;
    const dx=p[0]-q[0], dy=p[1]-q[1],d=Math.hypot(dx,dy);
    if(d>=14)continue;
    const ax=d?dx/d:0,ay=d?dy/d:1;
    p[0]+=ax*(14-d)/2;q[0]-=ax*(14-d)/2;p[1]+=ay*(14-d)/2;q[1]-=ay*(14-d)/2;
  }
  let markup='<defs><pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="0.85" fill="#345b65"/></pattern></defs><rect width="420" height="236" fill="url(#dots)"/>';
  const nearby=new Set();
  for(const e of graph.edges){
    const [a,b]=pos[e.source],[x,y]=pos[e.target],hit=[e.source,e.target].includes(idx);
    if(hit)nearby.add(e.source===idx?e.target:e.source);
    markup+='<line x1="'+a+'" y1="'+b+'" x2="'+x+'" y2="'+y+'" stroke="'+(hit?'#6de2c3':'#57818c')+'" stroke-width="'+(hit?2:1.1)+'" opacity="'+(hit?1:.69)+'"/>';
  }
  const [x,y]=pos[idx];
  for(const s of [...graph.sensors.filter(s=>s.sensorId!==idx),selected]){
    const id=s.sensorId,[a,b]=pos[id];
    markup+='<g role="button" aria-label="Capteur '+s.ordinal+'" tabindex="0" data-id="'+id+'"><title>Capteur '+s.ordinal+' · PeMS '+s.stationId+'</title><circle cx="'+a+'" cy="'+b+'" r="'+(idx===id?13:8)+'" fill="'+(idx===id?'#a4f2da44':'transparent')+'"/><circle cx="'+a+'" cy="'+b+'" r="'+(idx===id?7.5:4.6)+'" fill="'+(id===idx?'#ffce71':nearby.has(id)?'#8af2ce':'#b9d1dc')+'" stroke="#0b3341" stroke-width="1.5"/></g>';
  }
  const a=Math.min(376,Math.max(2,x-20)),b=y<53?y+14:y-38;
  markup+='<g pointer-events="none"><rect x="'+a+'" y="'+b+'" width="41" height="22" rx="6" fill="#ffce71"/><text x="'+(a+20)+'" y="'+(b+15)+'" font-size="13" font-weight="650" text-anchor="middle" fill="#143643">#'+selected.ordinal+'</text></g>';
  $('graph').innerHTML='<svg role="group" aria-label="Réseau des 26 capteurs, positions schématiques" viewBox="0 0 420 236">'+markup+'</svg>';
  $('locator').innerHTML='<strong>Capteur '+selected.ordinal+' &nbsp; · &nbsp; I-'+selected.freeway+' '+selected.direction+'</strong>Station PeMS '+selected.stationId+' &nbsp; · &nbsp; '+nearby.size+' voisins directs';
  $('graph').querySelectorAll('g[data-id]').forEach(g=>{
    g.onclick=()=>{$('sensor').value=g.dataset.id;predict()};
    g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick()}};
  });
}
function showForecast(f,value){
  const points=value.points.filter(p=>p.sensorId===+$('sensor').value);
  if(points.length!==value.points.length){
    const errors=points.filter(p=>p.observedMph!=null).map(p=>p.predictedMph-p.observedMph);
    value={mae:errors.length?errors.reduce((s,v)=>s+Math.abs(v),0)/errors.length:null,
           rmse:errors.length?Math.sqrt(errors.reduce((s,v)=>s+v*v,0)/errors.length):null};
  }
  const W=604,H=243,right=582,left=41,top=22,bottom=210;
  const max=Math.max(50,10*Math.ceil((Math.max(...points.flatMap(p=>[p.observedMph,p.predictedMph]))+4)/10));
  const x=i=>points.length===1?(left+right)/2:left+i*(right-left)/(points.length-1),y=v=>bottom-(bottom-top)*v/max;
  let svg='<g font-size="12" fill="#58717c">';
  for(let v=0;v<=max;v+=10){
    svg+='<line x1="'+left+'" y1="'+y(v)+'" x2="'+right+'" y2="'+y(v)+'" stroke="'+(v===40?'#de934d':'#e2eaee')+'" '+(v===40?'stroke-dasharray="4 4"':'')+'/><text x="29" y="'+(y(v)+4)+'" text-anchor="end">'+v+'</text>';
  }
  svg+='<text x="11" y="8" font-size="11">mph</text>';
  points.forEach((p,i)=>{if(points.length<=6||i%2===0&&i<points.length-2||i===points.length-1)svg+='<text x="'+x(i)+'" y="231" text-anchor="middle">'+hours(p.targetTime)+'</text>'});
  for(const [field,color,dash] of [['observedMph','#275dd7',''],['predictedMph','#007569','7 5']]){
    const pp=points.map((p,i)=>p[field]==null?'':x(i)+','+y(p[field])).join(' ');
    svg+='<polyline stroke-linecap="round" stroke-linejoin="round" fill="none" stroke="'+color+'" stroke-width="2.8" stroke-dasharray="'+dash+'" points="'+pp+'"/>';
    points.forEach((p,i)=>{if(p[field]!=null)svg+='<circle cx="'+x(i)+'" cy="'+y(p[field])+'" r="3.7" fill="white" stroke="'+color+'" stroke-width="2"><title>'+hours(p.targetTime)+' · '+fmt(p[field])+' mph</title></circle>'});
  }
  $('chart').innerHTML='<svg role="img" aria-label="Prévisions et observations, seuil de congestion à 40 mph" viewBox="0 0 '+W+' '+H+'">'+svg+'</g></svg>';
  $('metrics').innerHTML=[['Erreur MAE',fmt(value.mae),'mph'],['Erreur RMSE',fmt(value.rmse),'mph'],['Inférence',fmt(f.latencyMs),'ms']].map(([k,n,u])=>'<div>'+k+'<b>'+n+' <i>'+u+'</i></b></div>').join('');
  let alert=f.alerts.find(a=>a.sensorId===+$('sensor').value);
  $('notice').className=alert?'warning':'';
  $('notice').textContent=alert?'Sous 40 mph dès '+hours(alert.expectedAt)+'   ·   '+fmt(alert.predictedMph,1)+' mph prévus':'Aucun passage prévu sous 40 mph';
  $('version').textContent=names[f.model]+' · '+f.modelVersion+' · '+points.length+' échéances';
  $('values').innerHTML='<table><thead><tr><th>Heure</th><th>Prévue (mph)</th><th>Observée (mph)</th><th>Erreur absolue</th></tr></thead><tbody>'+points.map(p=>'<tr><td>'+hours(p.targetTime)+'</td><td>'+fmt(p.predictedMph)+'</td><td>'+fmt(p.observedMph)+'</td><td>'+fmt(p.observedMph==null?null:Math.abs(p.observedMph-p.predictedMph))+'</td></tr>').join('')+'</tbody></table>';
}
async function predict(archived=null){
  if(!graph||!models)return;
  const ticket=++revision;
  message();displayGraph();$('launch').disabled=true;
  for(const id of ['metrics','values','notice','version'])$(id).textContent='';
  $('chart').textContent='Chargement de la prévision…';
  try{
    const f=archived||await api('predictions',{graphId:1,model:$('model').value,sensorIds:[+$('sensor').value],issuedAt:'2012-06-19T'+$('time').value,horizonSteps:+$('horizon').value});
    const metrics=await api('predictions/'+f.predictionId+'/evaluation');
    if(ticket===revision){
      showForecast(f,metrics);
      if(archived){
        $('status').textContent='Archive consultée';
        $('version').textContent='Archive · '+$('version').textContent;
        if(f.points.some(p=>p.sensorId!==+$('sensor').value)){
          message('Affichage du premier capteur de cette prévision. ');
          const link=document.createElement('a');link.href='/api/predictions/'+f.predictionId;link.textContent='Tous les capteurs (JSON)';$('message').append(link);
        }
      }else connected()
    }
  }catch(e){if(ticket===revision){showError(e);$('chart').textContent='Prévision indisponible.'}}
  finally{if(ticket===revision)$('launch').disabled=false}
}
$('controls').onsubmit=e=>{e.preventDefault();predict()};
$('controls').onchange=()=>predict();
$('live').onclick=()=>tab(false);
async function showAlerts(){
  $('alerts').textContent='Chargement…';
  try{
    const list=await api('alerts');
    if(!list.length){$('alerts').textContent='Aucune alerte reçue.';return}
    const station=id=>graph?'#'+graph.sensors.find(s=>s.sensorId===id).ordinal:'ID '+id;
    $('alerts').innerHTML='<table><thead><tr><th>Départ</th><th>Capteur</th><th>Modèle</th><th>Sous 40 mph dès</th><th>Échéance</th><th>Vitesse prévue</th><th>Niveau</th></tr></thead><tbody>'+list.map(a=>'<tr><td>'+(a.issuedAt?a.issuedAt.slice(0,10)+' · '+hours(a.issuedAt):'–')+'</td><td>'+station(a.sensorId)+'</td><td>'+(names[a.model]||'–')+'</td><td>'+hours(a.expectedAt)+'</td><td>'+(a.leadMinutes?'+'+a.leadMinutes+' min':'–')+'</td><td>'+fmt(a.predictedMph,1)+' mph</td><td>'+({severe:'Forte',moderate:'Modérée'}[a.severity]||'–')+'</td></tr>').join('')+'</tbody></table>';
  }catch{$('alerts').textContent='Service d’alertes indisponible. Les prévisions archivées restent consultables.'}
}
$('past').onclick=async()=>{
  tab(true);$('records').textContent='Chargement…';showAlerts();
  try{
    const list=await api('predictions');
    if(!list.length){$('records').textContent='Aucune prévision archivée.';return}
    $('records').innerHTML='<table><thead><tr><th>Départ</th><th>Capteurs</th><th>Modèle</th><th>Horizon</th><th>Alertes</th><th>Résultats</th></tr></thead><tbody>'+list.map((f,i)=>'<tr><td>'+f.issuedAt.slice(0,10)+' · '+hours(f.issuedAt)+'</td><td>'+[...new Set(f.points.map(p=>graph?'#'+graph.sensors.find(s=>s.sensorId===p.sensorId).ordinal:'ID '+p.sensorId))].join(', ')+'</td><td>'+names[f.model]+'</td><td>'+f.points.at(-1).stepAhead*5+' min</td><td>'+f.alerts.length+'</td><td><button class="open" data-row="'+i+'">Consulter</button></td></tr>').join('')+'</tbody></table>';
    $('records').querySelectorAll('button').forEach(b=>b.onclick=async()=>{
      const f=list[+b.dataset.row];
      if(f.issuedAt.slice(0,10)!=='2012-06-19'||![...$('time').options].some(o=>o.value===hours(f.issuedAt))||!graph){
        message('Prévision hors de la plage affichée. ');
        const link=document.createElement('a');link.href='/api/predictions/'+f.predictionId;link.textContent='Ouvrir la prévision (JSON)';$('message').append(link);return
      }
      tab(false);
      $('sensor').value=f.points[0].sensorId;$('time').value=hours(f.issuedAt);$('model').value=f.model;
      const steps=f.points.at(-1).stepAhead;
      if(![...$('horizon').options].some(o=>o.value==steps))$('horizon').add(new Option(steps*5+' min',steps));
      $('horizon').value=steps;
      await predict(f);
    });
  }catch(e){showError(e);$('records').textContent='Historique indisponible.'}
};
async function start(){
  try{
    graph=await api('network/graphs/1');
    let offline=false;
    try{models=await api('models')}catch{models=Object.keys(names).map(model=>({model}));offline=true}
    for(const s of graph.sensors)$('sensor').add(new Option('#'+s.ordinal+' · PeMS '+s.stationId,s.sensorId));
    for(let t=55;t<=1375;t+=5){const at=String(Math.floor(t/60)).padStart(2,'0')+':'+String(t%60).padStart(2,'0');$('time').add(new Option(at,at))}
    for(const m of models)$('model').add(new Option(names[m.model],m.model));
    $('sensor').value=126;$('time').value='07:30';$('model').value='gcn_lstm';
    if(offline){
      displayGraph();$('launch').disabled=false;showError(new Error('Service IA indisponible. Les prévisions archivées restent consultables dans l’historique.'));return
    }
    await predict();
  }catch(e){showError(e);$('launch').disabled=false;$('launch').onclick=()=>location.reload()}
}
start();
