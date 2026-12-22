import {network,clock,outlook,journey,recommend,bands,parseReadings} from './planner.mjs';
import {destinations,driver} from './destinations.mjs';
import {createAtlas} from './atlas.js';

const $ = id => document.getElementById(id);
const modal = $('modal');
const cities={la:'Los Angeles',marrakech:'Marrakech'};
const escapeText=value=>String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const roadName=r=>{
  const lengths=new Map();
  for (const link of r.links) if (link.name!=='Voie sans nom')
    lengths.set(link.name,(lengths.get(link.name)||0)+link.km);
  const longest=[...lengths].sort((a,b)=>b[1]-a[1])[0];
  return longest ? 'Via '+longest[0] : 'En voiture';
};
const number = v => v.toLocaleString('fr-FR', {maximumFractionDigits:1});
const distance = r => r.distanceKm < .1 ? Math.round(1000*r.distanceKm)+' m' : number(r.distanceKm)+' km';
const duration = slot => slot?.duration ? slot.duration + ' min' : 'Indisponible';
const unit = v => number(v) + (city === 'la' ? ' mph' : ' km/h');
const tripName = route => route.from + ' → ' + route.to;
const dateLabel = day => new Date(day+'T12:00').toLocaleDateString('fr-FR',{day:'numeric',month:'long',year:'numeric'});
const weekday = day => new Date(day+'T12:00').getDay();
const icon = name => '<svg aria-hidden="true"' + (name === 'down' ? ' class="chevron"' : '') +
  '><use href="#' + name + '"/></svg>';
const times = Array.from({length:265}, (_, i) => clock(55 + i * 5));
for (const time of times) $('when').add(new Option(time,time));
let city, day, dates, atlas, roads, route, controller, timer, slots, best, frames, profile, imported;
let saved = [], storageKey, objective = 'drive';
const storage = () => 'urbanflow.'+city+'.trips.v1';

function openDialog(title, html) {
  pause();
  $('modal-title').textContent = title;
  $('body').innerHTML = html;
  if (!modal.open) modal.showModal();
  modal.scrollTop = 0;
}
$('close').onclick = () => modal.close();
modal.addEventListener('click', e => {
  const r = modal.getBoundingClientRect();
  if (e.target === modal && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) modal.close();
});
$('cities').onclick = () => {
  openDialog('Choisir une ville', Object.entries(cities).map(([id,name]) =>
    '<button class="choice" id="'+id+'" aria-pressed="'+(city === id)+'"><span>'+name+'<small>'+
    (id === 'la' ? '9 jours d’historique · 228 capteurs PeMS' : 'Expérimental · Vitesses simulées ou CSV local')+
    '</small></span>'+(city === id ? icon('check') : '')+'</button>').join(''));
  for (const id of Object.keys(cities)) $(id).onclick = () => {
    modal.close();
    if (id !== city) start(id);
  };
};
$('overview').onclick = () => atlas?.overview();

async function loadJSON(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}
function timeLabels() {
  $('ticks').replaceChildren(...slots.filter(s => s.step % 3 === 0).map(s => {
    const tick = document.createElement('span');
    tick.textContent = s.time;
    return tick;
  }));
}
function pause() {
  clearInterval(timer);
  timer = null;
  $('playback').setAttribute('aria-label', 'Lire la prévision');
  $('playback').innerHTML = icon('play');
}
function preview(step) {
  const slot = slots[step];
  $('step').value = step;
  $('step').style.setProperty('--pct', step / 12 * 100 + '%');
  $('mode').textContent = step ? 'Prévision à' : city === 'la' ? 'Mesure à' : imported ? 'Import à' : 'Simulation à';
  $('at').textContent = slot.time;
  $('step').setAttribute('aria-valuetext', $('mode').textContent + ' ' + slot.time);
  $('inspect').setAttribute('aria-label', $('mode').textContent + ' ' + slot.time + ', détail des vitesses');
  [...$('ticks').children].forEach((tick,i) => tick.classList.toggle('selected',i * 3 === step));
  atlas.setSlot(slot);
  $('route-layer').setAttribute('aria-label', tripName(route) + ', ' + slot.time + ' · Durée estimée ' + duration(slot));
}
$('step').oninput = () => { pause(); preview(+$('step').value); };
$('playback').onclick = () => {
  if (timer) return pause();
  preview(0);
  $('playback').setAttribute('aria-label', 'Suspendre la prévision');
  $('playback').innerHTML = icon('pause');
  timer = setInterval(() => {
    const next = +$('step').value + 1;
    preview(next);
    if (next === 12) pause();
  }, 1100);
};
document.addEventListener('visibilitychange', () => { if (document.hidden) pause(); });

let engine, editor;
function suggest() {
  if (!route || !slots) return;
  pause();
  const covered=route.coveredKm>0;
  best = recommend(slots, +$('flex').value, objective);
  const start = slots[0];
  $('advice-title').textContent=covered?'Départ conseillé':'Durée indicative';
  $('best').textContent = covered ? (best?.time || '–') : duration(start);
  $('arrival').textContent = best ? (covered?duration(best)+' de route · ':'')+'Arrivée vers '+best.arrival : '';
  $('compare').hidden=!covered;
  let why = 'Vitesse nulle ou durée indéterminée. Essayez une autre heure.';
  if (!covered) why='Aucune prévision de trafic sur ce parcours. La durée dépend du type de voie.';
  else if (best && !start.duration) why = 'Impossible d’estimer la durée pour un départ à '+start.time+'.';
  else if (best?.step) {
    const gain = start.duration - best.duration;
    const delay = best.step*5 - gain;
    why = gain+' min de moins au volant, ' + (delay === 0 ? 'même heure d’arrivée' :
      'arrivée '+Math.abs(delay)+' min plus '+(delay>0?'tard':'tôt'))+' qu’en partant à '+start.time+'.';
  } else if (best) why = objective === 'arrival' ? 'C’est le départ qui vous fait arriver le plus tôt.' :
    'Attendre jusqu’à '+$('flex').value+' min ne raccourcit pas le trajet estimé.';
  $('why').textContent = why;
  $('advice').hidden=false;
  $('timeline').hidden=!covered;
  $('network-key').hidden=covered;
  preview(best?.step || 0);
}
$('flex').onchange = () => { updateSave(); suggest(); };
$('when').onchange = () => forecast();

const method='<p>Le tracé suit le réseau routier local en privilégiant les voies rapides, sans tenir compte du trafic dans le choix des rues. Les durées utilisent les vitesses au départ sur les portions couvertes et une vitesse indicative par type de voie ailleurs.</p>'+
  '<p>Les feux, certaines interdictions de tourner, les accès à pied et les changements de circulation en chemin ne sont pas pris en compte. Cette simulation ne fournit pas de guidage en direct.</p>';
$('explain').onclick = () => openDialog(route.coveredKm?'Pourquoi cette heure ?':'Durée indicative',
  (route.coveredKm?'<p>Un départ toutes les 5 minutes est comparé pendant les '+$('flex').value+' minutes d’attente possibles. '+
  (objective === 'drive' ? 'Le temps au volant le plus court est privilégié.' : 'L’heure d’arrivée la plus proche est privilégiée.')+
  ' À égalité à la minute près, le premier départ est retenu.</p>':'')+method+
  (city === 'la' ? '<p>Le GCN-LSTM utilise 12 relevés des 228 capteurs PeMS jusqu’à '+slots[0].time+' le '+dateLabel(day)+'. Les capteurs au même emplacement sont moyennés pour la carte.</p>' :
  '<p>Le LSTM partagé entraîné à Los Angeles utilise 12 vitesses '+(imported?'importées':'simulées')+' par point. Sa précision à Marrakech est inconnue.</p>'));
function compare() {
  openDialog('Comparer les départs',
    '<p>'+escapeText(roadName(route))+' · '+escapeText(tripName(route))+'</p>'+
    '<div class="objectives"><button id="drive" aria-pressed="'+(objective==='drive')+'">Moins conduire</button>'+
    '<button id="arrival-first" aria-pressed="'+(objective==='arrival')+'">Arriver plus tôt</button></div>'+
    '<div class="compare-head"><span>Départ</span><span>Durée</span><span>Arrivée</span></div>'+
    slots.slice(0, 1 + $('flex').value / 5).map(s =>
      '<button class="choice compare-row" data-step="'+s.step+'" aria-pressed="'+(s === best)+'">'+
      '<span>'+s.time+'</span><span>'+(s.duration ? duration(s) : '–')+'</span><span>'+s.arrival+'</span>'+
      (s === best ? '<b class="tag">Conseillé</b>' : '')+'</button>').join('')+
    '<p class="explanation">Choisissez un départ pour voir le trafic correspondant sur la carte. Les durées sont des estimations.</p>');
  for (const id of ['drive','arrival-first']) $(id).onclick = () => {
    objective = id === 'drive' ? 'drive' : 'arrival';
    suggest();
    updateSave();
    compare();
    $(id).focus();
  };
  $('body').querySelectorAll('[data-step]').forEach(button => button.onclick = () => {
    preview(+button.dataset.step);
    modal.close();
    $('step').focus({preventScroll:true});
    $('timeline').scrollIntoView({block:'nearest'});
  });
}
$('compare').onclick = compare;

function trafficLegend(){
  const [low,free]=bands[city];
  return '<p>Fluide dès '+unit(free)+', dense de '+low+' à moins de '+unit(free)+', très lent sous '+unit(low)+'. Le bleu indique une portion du trajet sans prévision.</p>'+
   (city==='la'?'<p>Historique PeMS de Los Angeles. Seules les autoroutes équipées sont couvertes.</p>':'<p>Points virtuels à Marrakech. '+(imported?'Mesures importées.':'Vitesses simulées.')+' Le transfert du modèle reste expérimental.</p>');
}
function detail() {
  if(!route || !slots) return;
  const slot=slots[+$('step').value];
  const sections=[];
  route.links.forEach((link,i)=>{
    const last=sections.at(-1);
    if(last && last.name===link.name && last.id===link.id) last.distanceKm+=link.km;
    else sections.push({name:link.name,id:link.id,distanceKm:link.km,color:slot.routeColors[i]});
  });
  const access=editor.points.filter(p=>p.gap>=50).map(p=>
    '<p>'+escapeText(p.name)+' · accès routier à environ '+p.gap+' m du point demandé.</p>').join('');
  openDialog('Itinéraire à '+slot.time,
    '<p>'+escapeText(tripName(route))+' · '+distance(route)+' · '+duration(slot)+'</p>'+access+
    '<p>Les vitesses sont celles de '+slot.time+'. Les portions bleues utilisent une estimation par type de voie.</p>'+
    sections.map(s=>'<div class="location-row"><span>'+escapeText(s.name)+'<small>'+distance(s)+'</small></span>'+
      '<i class="dot" style="background:'+(s.color||'#2273C5')+'"></i><b>'+(s.id===null?'Hors prévision':unit(slot.allSpeeds[s.id]))+'</b></div>').join('')+
    '<hr>'+trafficLegend()+method);
}
$('summary').onclick=$('inspect').onclick=detail;
$('network-key').onclick=()=>openDialog('Trafic à '+$('when').value,trafficLegend());
function inspectRoad(road,leg) {
  if (!route || !slots || imported) return;
  const slot=slots[+$('step').value];
  const label=road.name || ([60,91].includes(road.freeway)?'CA-':'I-')+road.freeway;
  const direction={W:'Ouest',E:'Est',N:'Nord',S:'Sud'}[road.direction];
  openDialog(escapeText(label)+' '+direction+' · '+slot.time,[leg,leg+1].map(i=>{
    const id=road.sensorIds[i];
    return '<div class="location-row"><span>'+escapeText(road.stops[i])+'</span>'+
      '<i class="dot" style="background:'+slot.allColors[id]+'"></i><b>'+unit(slot.allSpeeds[id])+'</b></div>';
  }).join('')+'<hr>'+trafficLegend());
}
function showError(message,retry) {
  $('pending').hidden = true;
  $('error').querySelector('p').textContent = message;
  $('error').hidden = false;
  $('retry').onclick = retry;
}
function clearForecast() {
  pause();
  watching?.abort();
  notices.clear();
  $('notice').hidden = true;
  $('favorites').setAttribute('aria-label','Favoris');
  frames = slots = best = null;
  atlas?.setSlot(null);
  $('advice').hidden = $('timeline').hidden = $('error').hidden = true;
  $('pending').hidden = false;
}
function viewRoute(value) {
  pause();
  route=value;
  slots=best=null;
  $('save').hidden=!route || !!imported;
  $('summary').hidden=$('coverage').hidden=!route;
  $('advice').hidden=$('timeline').hidden=true;
  $('network-key').hidden=!frames;
  $('flex').disabled=!!route && !route.coveredKm;
  $('plan-title').textContent=route?'Votre itinéraire':'Où allez-vous ?';
  $('saved-status').textContent='';
  $('step').value=0;
  if(!route){
    atlas.setSlot(frames?.[0]||null);
    $('route-layer').setAttribute('aria-label','Carte de '+cities[city]+'. Choisissez deux points ou utilisez les champs de recherche.');
    return;
  }
  $('road-name').textContent=roadName(route)+' · '+distance(route);
  const partial=route.coveredKm<route.distanceKm;
  const percent=Math.min(partial?99:100,Math.round(100*route.coveredKm/route.distanceKm));
  const off=editor.points.some(p=>p.gap>=50);
  $('coverage').classList.toggle('full',!partial);
  $('coverage').textContent=(route.coveredKm ? 'Trafic modélisé sur '+(percent || '< 1')+' % du trajet.' : 'Estimation sans données de trafic.')+
    (partial?' En bleu, vitesse indicative.':'')+(off?' Accès routier décalé, voir détails.':'');
  atlas.setRoute(route);
  updateSave();
  if(frames){
    slots=journey(route,frames);
    timeLabels();
    suggest();
  }
}
async function forecast() {
  clearForecast();
  controller?.abort();
  controller = new AbortController();
  const {signal} = controller;
  const time = $('when').value;
  const selected = imported ? [{sensorGroups:route.sensorIds.map(id=>[id])}] : roads;
  const path = '/api/commute/'+city;
  $('network-key').hidden=true;
  $('pending').textContent = 'Chargement du trafic…';
  $('day').textContent = day === 'simulation' ? 'Expérimental' : dateLabel(day);
  $('replay-type').textContent = city === 'la' ? 'Historique' : imported ? 'CSV' : 'Simulation';
  $('source').innerHTML = (imported ? 'CSV local' : 'Vitesses simulées')+' · Expérimental'+icon('info');
  $('when').disabled = $('save').disabled = !!imported;
  $('save').hidden = !route || !!imported;
  $('favorites').disabled = !!imported;
  editor.lock(!!imported);
  atlas.setNetwork(imported?[]:roads,inspectRoad);
  try {
    const data = await (imported ? loadJSON(path,{signal,method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(imported.payload)}) :
      loadJSON(path+'?'+new URLSearchParams({day,time}),{signal}));
    if (signal.aborted) return;
    if (data.city !== city || data.day !== day || data.time !== time) throw new Error('Unexpected replay');
    profile = data.profile;
    frames = outlook(selected,data);
    $('pending').hidden = true;
    $('summary').disabled=false;
    if(route) viewRoute(route);
    else {
      atlas.setSlot(frames[0]);
      $('network-key').hidden=false;
    }
    checkTrips();
  } catch (error) {
    if (!signal.aborted) showError('Prévision indisponible. Réessayez dans un instant.',forecast);
  }
}
function stationLabel(id) {
  const road=roads.find(r=>r.sensorIds.includes(id));
  return road.name+' · '+road.stops[road.sensorIds.indexOf(id)];
}
$('replay').onclick = () => {
  if (city === 'marrakech') return sources();
  openDialog('Jour de simulation',
    '<p>Neuf jours de test PeMS, en heure locale de Los Angeles. Choisissez une date pour rejouer votre trajet.</p>'+
    dates.map(d => '<button class="choice" data-day="'+d+'" aria-pressed="'+(d===day)+'">'+
      ['','Lundi','Mardi','Mercredi','Jeudi','Vendredi'][weekday(d)]+' '+dateLabel(d)+(d===day?icon('check'):'')+'</button>').join(''));
  for (const b of $('body').querySelectorAll('[data-day]')) b.onclick = () => {
    modal.close();
    day = b.dataset.day;
    forecast();
  };
};
function sources() {
  const periods = {morning:'Matin',midday:'Midi',afternoon:'Après-midi'};
  const stats = (profile?.periods || []).map(p => '<div class="location-row"><span>'+periods[p.period]+' · '+p.count+' trajets</span><b>'+unit(p.mean)+'</b></div>').join('');
  openDialog('Marrakech · Expérimental',
    '<p>Les 51 points de la carte sont virtuels. Le LSTM entraîné à Los Angeles n’a pas été validé à Marrakech.</p>'+
    (imported ? '<p>Ce trajet utilise uniquement vos vitesses du '+dateLabel(day)+' jusqu’à '+imported.payload.time+'. Les autres axes sont masqués.</p><button id="reset" class="primary">Revenir à la simulation</button>' :
    '<p>Le simulateur répartit des vitesses issues de 26 trajets d’un même scooter sur les axes. Les horaires et le trafic de chaque rue sont fictifs.</p>')+
    '<div class="summary">'+stats+'</div>'+
    '<p>Moyennes par période, issues du <a href="https://data.mendeley.com/datasets/ydxdfm547d/1" target="_blank" rel="noopener">jeu de données de Goucheg, Tajer et Boulghasoul</a> (2026, CC BY 4.0). Ces valeurs servent aussi à normaliser les entrées du modèle.</p>'+
    (route?.sensorIds.length ? '<button id="upload" class="primary">Utiliser mes vitesses locales</button>' :
      '<p>Pour importer des vitesses locales, tracez un itinéraire passant par une portion colorée.</p>'));
  if (imported) $('reset').onclick = () => {
    modal.close();
    imported = null;
    day = 'simulation';
    forecast();
  };
  if ($('upload')) $('upload').onclick = upload;
}
$('source').onclick = sources;
function upload() {
  const ids = route.sensorIds;
  openDialog('Importer un CSV',
    '<p>'+escapeText(roadName(route))+' · '+escapeText(tripName(route))+'</p>'+
    '<p>Complétez les 12 lignes du modèle en km/h avec un relevé toutes les 5 minutes. Adaptez la date et les heures locales du même jour. Dernier relevé entre 00:55 et 22:55.</p>'+
    '<details><summary>Colonnes du trajet</summary>'+ids.map((id,i) => '<div class="location-row"><b>'+id+'</b><span>'+escapeText(stationLabel(id))+'</span></div>').join('')+'</details>'+
    '<button class="text-btn" id="download">Télécharger le modèle CSV</button>'+
    '<label>Relevés de ce trajet<input type="file" accept=".csv,text/csv" id="csv"></label>'+
    '<p class="explanation">Les vitesses passent par les services locaux pour cette prévision uniquement. Elles ne sont pas archivées.</p>'+
    '<p id="warning" role="alert"></p><button id="use-csv" class="primary" disabled>Calculer la prévision</button>');
  $('download').onclick = () => {
    const [hh,mm] = $('when').value.split(':').map(Number);
    const date = imported?.payload.day || new Date().toLocaleDateString('sv-SE',{timeZone:'Africa/Casablanca'});
    const rows = Array.from({length:12},(_,i) => date+'T'+clock(hh*60+mm-55+i*5)+','.repeat(ids.length));
    const url = URL.createObjectURL(new Blob([['timestamp,'+ids.join(','),...rows].join('\n')+'\n'],{type:'text/csv'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = 'urbanflow-marrakech.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url),1000);
  };
  const input = $('csv');
  input.onchange = () => { $('use-csv').disabled = !input.files.length; $('warning').textContent = ''; };
  $('use-csv').onclick = async () => {
    const file = input.files[0];
    try {
      if (!file || file.size > 65536) throw new Error('Sélectionnez un fichier CSV de moins de 64 Ko.');
      const payload = parseReadings(await file.text(),ids);
      if (!modal.open || input !== $('csv')) return;
      imported = {road:route,payload};
      day = payload.day;
      $('when').value = payload.time;
      modal.close();
      forecast();
    } catch (e) {
      if (input === $('csv')) $('warning').textContent = e.message;
    }
  };
}

function readFavorite(t) {
  if (!t || !times.includes(t.time) || ![15,30,45,60].includes(t.flex)) return;
  // Resolve older favorites once, keeping the user's streets and schedule.
  const points=t.points || [t.from,t.to].map(id=>{
    const road=roads.find(r=>r.sensorGroups.some(ids=>ids.includes(id)));
    if (!road) return;
    const i=road.sensorGroups.findIndex(ids=>ids.includes(id));
    return {coords:road.coords[i],name:road.stops[i]};
  });
  if (!Array.isArray(points) || points.length!==2 || points.some(p=>typeof p?.name!=='string' ||
      !Array.isArray(p.coords) || p.coords.length!==2 || !p.coords.every(Number.isFinite))) return;
  return {points,time:t.time,flex:t.flex,objective:t.objective==='arrival'?'arrival':'drive',
    days:Array.isArray(t.days)?t.days.filter(i=>Number.isInteger(i)&&i>=1&&i<=5):[]};
}
const savedName=t=>t.points.map(p=>escapeText(p.name)).join(' → ');
function currentTrip() {
  const points=editor.points.map(p=>({coords:p.requested,name:p.name,kind:'Favori'}));
  return {points,time:$('when').value,flex:+$('flex').value,objective,days:[]};
}
function savedIndex(){
  if(!route) return -1;
  const now=currentTrip();
  return saved.findIndex(t=>t.time===now.time && t.flex===now.flex && t.objective===objective &&
    t.points.every((p,i)=>p.coords.every((v,j)=>v===now.points[i].coords[j])));
}
async function savedRoute(t){
  const {call}=engine;
  const points=await Promise.all(t.points.map(p=>call('snap',p)));
  return call('route',...points);
}
function updateSave() {
  if (!route) return;
  const active = savedIndex() >= 0;
  $('save').setAttribute('aria-pressed',String(active));
  $('save').innerHTML = icon(active ? 'check' : 'bookmark') +
    (active ? 'Retirer des favoris' : 'Ajouter aux favoris');
  $('saved-status').textContent = '';
}
function persist(next) {
  try {
    localStorage.setItem(storageKey,JSON.stringify(next));
    saved = next;
    updateSave();
    checkTrips();
    return true;
  } catch {
    $('saved-status').textContent = 'Stockage indisponible dans ce navigateur. Vos trajets restent inchangés.';
    return false;
  }
}
$('save').onclick = () => {
  const index = savedIndex();
  if (persist(index < 0 ? [currentTrip(), ...saved] : saved.filter((_,i) => i !== index)) && index < 0)
    $('saved-status').textContent = city === 'la' ? 'Enregistré. Réglez les jours de suivi dans les favoris.' : 'Enregistré dans ce navigateur.';
};

let watching, notices = new Map();
const weekdays = ['','Lun','Mar','Mer','Jeu','Ven'];
function schedule(item) {
  const selected = new Set(item.days);
  openDialog('Suivre ce trajet','<p>'+savedName(item)+' · '+item.time+'</p>'+
    '<p>Pour les jours cochés, le compteur des favoris vous avertit si une vitesse au départ passe sous 40 mph. Le suivi fonctionne dans la page, lors de la relecture de l’historique.</p>'+
    '<div class="days">'+weekdays.slice(1).map((label,i) => '<button aria-pressed="'+selected.has(i+1)+'">'+label+'</button>').join('')+'</div>'+
    '<p class="explanation">Décochez tous les jours pour arrêter le suivi.</p><button class="primary" id="done">Valider</button>');
  $('body').querySelectorAll('.days button').forEach((b,i) => b.onclick = () => {
    if (selected.has(i+1)) selected.delete(i+1); else selected.add(i+1);
    b.setAttribute('aria-pressed',String(selected.has(i+1)));
  });
  $('done').onclick = () => {
    const next = saved.map(t => t===item ? {...t,days:[...selected].sort()} : t);
    modal.close();
    if (persist(next)) $('favorites').click();
  };
}
function checkTrips() {
  watching?.abort();
  notices.clear();
  $('notice').hidden = true;
  $('favorites').setAttribute('aria-label','Favoris');
  if (city !== 'la' || !frames) return;
  watching = new AbortController();
  const {signal} = watching;
  const active = saved.filter(t => t.days.includes(weekday(day)));
  // Share the forecast across commutes at the same time. Only replay dates
  // participate. There are no notifications outside the open application.
  for (const time of new Set(active.map(t => t.time))) {
    const prediction = time === frames[0].time ? Promise.resolve(frames) :
      loadJSON('/api/commute/la?'+new URLSearchParams({day,time}),{signal}).then(data => outlook(roads,data));
    prediction.then(async values => {
      if (signal.aborted) return;
      for (const t of active.filter(t => t.time === time)) {
        const mapped=await savedRoute(t);
        if (signal.aborted) return;
        if (!mapped.coveredKm) {
          notices.set(t,{text:'Aucune prévision sur ce trajet'});
          continue;
        }
        const options = journey(mapped,values);
        const option = recommend(options,t.flex,t.objective);
        const slow = options[0].speeds.some(v => v < bands.la[1]);
        notices.set(t,{slow,text:(slow?'Ralentissement':'Fluide')+(option?' · Départ conseillé à '+option.time:'')});
      }
    }).catch(() => {
      if (!signal.aborted) for (const t of active.filter(t => t.time === time)) notices.set(t,{text:'Suivi indisponible'});
    }).finally(() => {
      if (signal.aborted) return;
      const count = [...notices.values()].filter(n => n.slow).length;
      $('notice').textContent = String(count);
      $('notice').hidden = !count;
      $('favorites').setAttribute('aria-label',count?'Favoris, '+count+' avec ralentissement':'Favoris');
      if ($('saved-list')) showNotices();
    });
  }
}
function showNotices() {
  $('body').querySelectorAll('.trip-notice').forEach((el,i) => {
    const note = notices.get(saved[i]);
    el.classList.toggle('alert-line',!!note?.slow);
    el.textContent = note?.text || '';
  });
}
$('favorites').onclick=()=>{
  if (!saved.length) {
    openDialog('Favoris','<p>Choisissez un départ et une destination à '+cities[city]+'. Vous pourrez enregistrer cet itinéraire dans ce navigateur.</p>');
    return;
  }
  openDialog('Favoris','<p>'+cities[city]+' · '+(city==='la'?dateLabel(day):'Simulation expérimentale')+'</p><div id="saved-list">'+saved.map(item=>
    '<div class="saved-row"><button class="saved-route">'+savedName(item)+'<small>'+item.time+' · '+item.flex+' min max. · '+(item.objective==='drive'?'Moins conduire':'Arriver plus tôt')+'</small>'+
    '<small class="trip-notice"></small></button>'+
    (city==='la'?'<button class="calendar" title="Jours de suivi" aria-label="Jours de suivi pour '+savedName(item)+'">'+icon('clock')+'</button>':'')+
    '<button class="remove" aria-label="Retirer '+savedName(item)+'">'+icon('trash')+'</button></div>'+
    (item.days.length?'<p class="explanation">Suivi · '+item.days.map(i=>weekdays[i]).join(', ')+'</p>':'')
  ).join('')+'</div>'+(city==='la'?'<p class="explanation">Utilisez l’horloge pour programmer le suivi des jours rejoués.</p>':''));
  showNotices();
  $('body').querySelectorAll('.saved-row').forEach((row,i)=>{
    const item=saved[i];
    row.querySelector('.saved-route').onclick=()=>{
      modal.close();
      $('when').value=item.time;
      $('flex').value=item.flex;
      objective=item.objective;
      if(frames?.[0].time!==item.time) forecast();
      editor.load(item.points);
    };
    if(city==='la') row.querySelector('.calendar').onclick=()=>schedule(item);
    row.querySelector('.remove').onclick=()=>{
      modal.close();
      if(persist(saved.filter((_,j)=>i!==j))) $('favorites').click();
    };
  });
};

async function start(id) {
  controller?.abort();
  controller=new AbortController();
  const {signal}=controller;
  clearForecast();
  editor?.destroy();
  engine?.close();
  atlas?.destroy();
  atlas=route=profile=imported=editor=null;
  city=id;
  saved=[];
  const la=city==='la';
  storageKey=storage();
  const controls=['when','flex','favorites','replay','overview'];
  for(const key of [...controls,'save','origin','destination','gps','pin-pick','reverse']) $(key).disabled=true;
  for(const key of ['save','clear','notice','source','pin-hint','summary','coverage','network-key','route-error','hint']) $(key).hidden=true;
  $('picker-actions').hidden=false;
  $('plan-title').textContent='Où allez-vous ?';
  $('favorites').setAttribute('aria-label','Favoris');
  $('city-name').textContent=cities[city];
  $('origin').value=$('destination').value=$('saved-status').textContent=$('day').textContent='';
  $('pending').textContent='Chargement des rues de '+cities[city]+'…';
  $('replay-type').textContent=la?'Historique':'Simulation';
  document.querySelector('.atlas').setAttribute('aria-label','Trafic à '+cities[city]);
  document.body.classList.toggle('experimental',!la);
  $('census').hidden=!la;
  const zone=la?'America/Los_Angeles':'Africa/Casablanca';
  const [hour,min]=new Date().toLocaleTimeString('fr-FR',{timeZone:zone,hour:'2-digit',minute:'2-digit'}).split(':').map(Number);
  $('when').value=clock(Math.max(55,Math.min(1375,60*hour+5*Math.floor(min/5))));
  try {
    engine=driver();
    const data=loadJSON('map/'+city+'-roads.json',{signal});
    const directory=data.then(raw=>{
      if(signal.aborted) throw new Error('Ville modifiée');
      return engine.call('init',city,raw);
    });
    const base=Promise.all([data,loadJSON('map/'+city+'.json',{signal}),
      la?loadJSON('map/la-days.json',{signal}):['simulation']]).then(([raw,geometry,calendar])=>{
      if(signal.aborted) return;
      roads=network(raw);
      dates=calendar;
      day=dates[0];
      atlas=createAtlas(geometry,{city});
      atlas.setNetwork(roads);
      atlas.setRoute(null);
    });
    const [places]=await Promise.all([directory,base]);
    if(signal.aborted) return;
    atlas.setPlaces(places);
    editor=destinations(atlas,engine.call,viewRoute);
    try {
      const local=JSON.parse(localStorage.getItem(storageKey));
      if(Array.isArray(local)) saved=local.map(readFavorite).filter(Boolean);
    }catch{saved=[];}
    for(const key of controls) $(key).disabled=false;
    $('source').hidden=la;
    const next=new URL(location.href);
    if(la) next.searchParams.delete('city'); else next.searchParams.set('city',city);
    history.replaceState(null,'',next);
    forecast();
  }catch(e){
    if(!signal.aborted) showError('Impossible de charger les rues de '+cities[city]+'.',()=>start(id));
  }
}
start(new URLSearchParams(location.search).get('city')==='marrakech'?'marrakech':'la');
