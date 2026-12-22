// Graph decompression, location search and routing stay off the UI thread.
// Each city owns a worker. Changing city invalidates all pending requests.
export function driver() {
  const worker=new Worker(new URL('./drive-worker.mjs',import.meta.url),{type:'module'});
  const requests=new Map();
  let seq=0, closed=false;
  const close=()=>{
    closed=true;
    worker.terminate();
    for (const req of requests.values()) req.reject(new Error('Carte indisponible.'));
    requests.clear();
  };
  worker.onerror=close;
  worker.onmessage=({data:{id,result,error}})=>{
    const req=requests.get(id);
    requests.delete(id);
    if (error) req?.reject(new Error(error));
    else req?.resolve(result);
  };
  const call=(op,...args)=>new Promise((resolve,reject)=>{
    if (closed) return reject(new Error('Carte indisponible.'));
    const id=++seq;
    requests.set(id,{resolve,reject});
    worker.postMessage({id,op,args});
  });
  return {call,close};
}

const $ = id => document.getElementById(id);
export function destinations(atlas, call, changed) {
  const controller=new AbortController();
  const {signal}=controller;
  const inputs=[$('origin'),$('destination')];
  const versions=[0,0];
  const pending=[false,false];
  let active=0, points=[null,null], matches=[], focused=-1, queryVersion=0, revision=0, locked=false;
  const listen=(element,event,fn)=>element.addEventListener(event,fn,{signal});
  function alert(text='') {
    $('route-error').textContent=text;
    $('route-error').hidden=!text;
  }
  function closeList(){
    queryVersion++;
    matches=[];
    focused=-1;
    for(const input of inputs) {
      input.removeAttribute('aria-activedescendant');
      input.setAttribute('aria-expanded','false');
    }
    $('suggestions').hidden=true;
    $('matches').replaceChildren();
  }
  function mark(){
    inputs.forEach((input,i)=>input.closest('.place').classList.toggle('choosing',active===i && !locked));
    $('pin-hint').hidden=true;
    $('reverse').disabled=locked || !points.some(Boolean);
    $('clear').hidden=locked || !(points.some(Boolean) || inputs.some(el=>el.value));
    $('picker-actions').hidden=locked || active===null;
    $('gps').disabled=$('pin-pick').disabled=locked;
    $('hint').hidden=active===null || locked;
    $('hint').textContent=points.some(Boolean) ?
      'Choisissez '+(active===0?'le départ':'l’arrivée')+' pour calculer l’itinéraire.' :
      'Recherchez un lieu ou touchez la carte pour placer vos deux points.';
    atlas.setPicker(locked || active===null ? null : coords=>choose({coords},active,false));
  }
  function draw(fit=false) {
    const pins=points.flatMap((p,i)=>p?[{coords:p.coords,name:p.name,kind:i?'end':'start'}]:[]);
    if (!pins.length && fit) atlas.setRoute(null);
    else atlas.setPins(pins,fit);
  }
  async function calculate(fit) {
    const request=++revision;
    alert();
    closeList();
    inputs.forEach((el,i)=>{el.value=points[i]?.name||'';});
    active=points[0]?(points[1]?null:1):0;
    mark();
    changed(null);
    draw(fit && active!==null);
    if (active!==null) return;
    $('hint').hidden=false;
    $('hint').textContent='Calcul de l’itinéraire…';
    try {
      const route=await call('route',...points);
      if (request!==revision || signal.aborted) return;
      $('hint').hidden=true;
      changed(route);
    } catch(e) {
      if (request!==revision || signal.aborted) return;
      active=1;
      mark();
      alert(e.message);
    }
  }
  async function choose(place,index,fit=true) {
    if (index===null || locked) return;
    // Snapping on a large street graph can take longer than the user needs
    // to start editing the other field. Track the two requests independently.
    const request=++versions[index];
    revision++;
    pending[index]=true;
    closeList();
    inputs[index].blur();
    if(place.name) inputs[index].value=place.name;
    const other=1-index;
    if(!points[other]) active=other;
    mark();
    alert();
    try {
      const snap=await call('snap',place);
      if (request!==versions[index] || signal.aborted) return;
      pending[index]=false;
      points[index]=snap;
      inputs[index].value=snap.name;
      if (pending[other] || (!points[other] && inputs[other].value.trim())) {
        mark();
        draw(false);
        return;
      }
      await calculate(fit);
    } catch (e) {
      if (!signal.aborted && request===versions[index]) {
        pending[index]=false;
        active=index;
        inputs[index].value=points[index]?.name||'';
        mark();
        alert(e.message);
      }
    }
  }
  function cancelPending() {
    versions[0]++;
    versions[1]++;
    pending.fill(false);
  }
  function reset(){
    cancelPending();
    points=[null,null];
    calculate(true);
  }
  function highlight(index) {
    if (!matches.length) return;
    focused=(index+matches.length)%matches.length;
    const el=$('matches').children[focused];
    for(const b of $('matches').children)b.setAttribute('aria-selected',String(b===el));
    inputs[active].setAttribute('aria-activedescendant',el.id);
    el.scrollIntoView({block:'nearest'});
  }
  async function search(index) {
    const text=inputs[index].value.trim();
    closeList();
    if(!text) return;
    const request=queryVersion;
    try {
      const options=await call('search',text);
      if(signal.aborted || request!==queryVersion || active!==index) return;
      matches=options;
      $('suggestions').hidden=false;
      inputs[index].setAttribute('aria-expanded','true');
      $('search-hint').textContent=options.length?'':'Aucun résultat. Essayez une rue, un carrefour (rue A / rue B) ou la carte.';
      $('matches').replaceChildren(...options.map((p,i)=>{
        const b=document.createElement('button');
        b.type='button'; b.id='result-'+i; b.setAttribute('role','option'); b.tabIndex=-1;
        const name=document.createElement('strong'),type=document.createElement('small');
        name.textContent=p.name;
        type.textContent=p.kind;
        b.append(name,type);
        b.onmousedown=e=>e.preventDefault();
        b.onclick=()=>choose(p,index);
        return b;
      }));
    } catch(e) { if(!signal.aborted) alert(e.message); }
  }
  function restore() {
    closeList();
    inputs.forEach((el,i)=>el.value=points[i]?.name||'');
    active=points[0]?(points[1]?null:1):0;
    mark();
  }
  inputs.forEach((input,i)=>{
    listen(input,'focus',()=>{
      active=i;
      alert();
      closeList();
      mark();
      input.select();
    });
    listen(input,'input',()=>{
      revision++;
      versions[i]++;
      pending[i]=false;
      if(points[i]){
        points[i]=null;
        changed(null);
        draw();
      }
      active=i;
      mark();
      search(i);
    });
    listen(input,'keydown',e=>{
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){
        e.preventDefault();
        highlight(focused<0?(e.key==='ArrowDown'?0:matches.length-1):focused+(e.key==='ArrowDown'?1:-1));
      }else if(e.key==='Enter') {
        e.preventDefault();
        if(matches.length) choose(matches[Math.max(0,focused)],i);
        else {
          const query=input.value.trim();
          const version=queryVersion;
          call('search',query).then(results=>{
            if(!signal.aborted && version===queryVersion && results.length) choose(results[0],i);
          }).catch(()=>{});
        }
      }else if(e.key==='Escape'){
        restore();
        input.blur();
      }else if(e.key==='Tab') closeList();
    });
  });
  listen(document,'pointerdown',e=>{
    if (!e.target.closest('#trip,#suggestions,#picker-actions')) closeList();
  });
  listen($('clear'),'click',reset);
  listen($('reverse'),'click',()=>{
    cancelPending();
    points.reverse();
    calculate(true);
  });
  listen($('pin-pick'),'click',()=>{
    closeList();
    $('pin-hint').textContent=active ? 'Touchez la carte pour placer l’arrivée' : 'Touchez la carte pour placer le départ';
    $('pin-hint').hidden=false;
    $('map-area').scrollIntoView({block:'nearest'});
  });
  listen($('gps'),'click',()=>{
    closeList();
    const request=++revision;
    const index=active;
    if (!navigator.geolocation) return alert('Localisation indisponible. Choisissez un point sur la carte.');
    $('gps').disabled=true;
    navigator.geolocation.getCurrentPosition(({coords})=>{
      if (signal.aborted) return;
      $('gps').disabled=false;
      if (revision===request) choose({name:'Ma position',coords:[coords.longitude,coords.latitude]},index);
    },()=>{
      if (signal.aborted) return;
      $('gps').disabled=false;
      if (revision===request) alert('Position indisponible. Choisissez un point sur la carte.');
    },{timeout:9000,maximumAge:60000});
  });
  inputs.forEach(el=>{el.disabled=false;el.value='';});
  mark();
  return {
    destroy(){controller.abort();closeList();},
    get points(){return points;},
    async load(saved) {
      cancelPending();
      const request=++revision;
      try {
        const next=await Promise.all(saved.map(p=>call('snap',p)));
        if (signal.aborted || revision!==request) return;
        points=next;
        calculate(true);
      }catch(e){if(!signal.aborted && revision===request) alert(e.message);}
    },
    lock(value){
      locked=value;
      for(const input of inputs) input.disabled=locked;
      if (locked) closeList();
      mark();
    }
  };
}
