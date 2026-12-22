// Offline car routing. Each way is [name index, assumed km/h, one-way, node IDs, ref, highway].
const streetWords = {boulevard:'bd',blvd:'bd',avenue:'av',ave:'av',street:'st',road:'rd',
  drive:'dr',route:'rte',saint:'st',east:'e',west:'w',north:'n',south:'s',place:'pl',
  jamaa:'jemaa',djemaa:'jemaa',marrakesh:'marrakech',airport:'aeroport'};
const aliases = new Map([
  ['LAX',['Los Angeles International Airport','Los Angeles Airport','Aéroport de Los Angeles']],
  ['UCLA',['University of California Los Angeles','Université de Californie à Los Angeles']],
  ['USC',['University of Southern California']],
  ['Downtown LA',['Downtown Los Angeles','Los Angeles Downtown','Centre-ville de Los Angeles']],
  ['Aéroport Marrakech-Ménara',['RAK','Marrakech Menara Airport','Marrakech Airport','Aéroport de Marrakech']],
  ['Gare de Marrakech',['Marrakech Train Station','Marrakech Railway Station']],
  ['Place Jemaa el-Fna',['Jemaa el Fnaa','Jemaa lfna','Jemaa al Fna']]
]);
export function normalize(text) {
  return text.toLowerCase().normalize('NFD').replace(/\p{Mark}+/gu,'').replace(/[^\p{L}\p{N}]+/gu,' ')
    .trim().split(' ').map(word => streetWords[word] || word).join(' ');
}
const canStop = way => way[5] !== 'motorway' && !way[5].endsWith('_link');
const blend = (a,b,t) => [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
const clamp = t => Math.max(0,Math.min(1,t));
const key = (x,y) => (x+30000)*65536+y;

class Queue {
  heap = [];
  push(id,cost,priority) {
    const entry = {id,cost,priority};
    let i = this.heap.length;
    while (i > 0) {
      const parent = (i-1)>>1;
      if (this.heap[parent].priority <= priority) break;
      this.heap[i] = this.heap[parent];
      i = parent;
    }
    this.heap[i] = entry;
  }
  pop() {
    const head = this.heap[0], tail = this.heap.pop();
    const n = this.heap.length;
    if (n) {
      let i = 0;
      while (i*2+1 < n) {
        let child = i*2+1;
        if (child+1 < n && this.heap[child+1].priority < this.heap[child].priority) child++;
        if (this.heap[child].priority >= tail.priority) break;
        this.heap[i] = this.heap[child];
        i = child;
      }
      this.heap[i] = tail;
    }
    return head;
  }
}

// A spatial index over the *covered* directed polylines. Never extend a
// forecast to an intersecting road, the opposite lane, or an off-ramp.
export class Coverage {
  constructor(roads, project) {
    this.cells = new Map();
    for (const road of roads) {
      const path = road.path.map(project);
      const offsets = [0];
      for (let i=1;i<path.length;i++)
        offsets.push(offsets[i-1]+Math.hypot(path[i][0]-path[i-1][0],path[i][1]-path[i-1][1]));
      const stops = road.coords.map(p => offsets[road.path.indexOf(p)]);
      let k = 0;
      for (let i=1;i<path.length;i++) {
        const [x,y] = path[i-1], [a,b] = path[i];
        const len = offsets[i]-offsets[i-1];
        if (!len) continue;
        while (k+1 < stops.length-1 && offsets[i-1] >= stops[k+1]) k++;
        const segment = {x,y,dx:a-x,dy:b-y,len,road,k,first:i===1,last:i===path.length-1,
          mid:(stops[k]+stops[k+1])/2-offsets[i-1]};
        for (let u=Math.floor((Math.min(x,a)-32)/100);u<=Math.floor((Math.max(x,a)+32)/100);u++)
          for (let v=Math.floor((Math.min(y,b)-32)/100);v<=Math.floor((Math.max(y,b)+32)/100);v++) {
            const id = key(u,v);
            if (!this.cells.has(id)) this.cells.set(id,[]);
            this.cells.get(id).push(segment);
          }
      }
    }
  }
  match([x,y],[a,b],way) {
    if (way[5]==='service' || way[5].endsWith('_link')) return null;
    const mx=(x+a)/2, my=(y+b)/2;
    const near = this.cells.get(key(Math.floor(mx/100),Math.floor(my/100)));
    if (!near) return null;
    let score = Infinity, id = null;
    for (const s of near) {
      const fwy = s.road.freeway;
      if (fwy && (!['motorway','trunk'].includes(way[5]) ||
          (way[4] && !(way[4].match(/\d+/g)||[]).includes(String(fwy))))) continue;
      const cos = ((a-x)*s.dx+(b-y)*s.dy)/(s.len*Math.hypot(a-x,b-y));
      if (!(cos > .8)) continue;
      const projection=((mx-s.x)*s.dx+(my-s.y)*s.dy)/(s.len*s.len);
      if ((s.first && projection<0) || (s.last && projection>1)) continue;
      const t=clamp(projection);
      const distance = Math.hypot(mx-s.x-s.dx*t,my-s.y-s.dy*t);
      const candidate = distance + 30*(1-cos);
      if (distance <= (fwy ? 28 : 2) && candidate < score) {
        score = candidate;
        id = s.road.sensorIds[s.k+(t*s.len>s.mid ? 1 : 0)];
      }
    }
    return id;
  }
}

export class DriveGraph {
  constructor({nodes,ways,names,places=[]},roads=[]) {
    if (!nodes?.length || !ways?.length) throw new Error('Carte routière vide.');
    this.nodes=nodes; this.ways=ways; this.names=names;
    const [lon,lat] = nodes[0];
    const east = 111195*Math.cos(lat*Math.PI/180);
    this.project = ([x,y]) => [(x-lon)*east,(y-lat)*111195];
    this.coverage = new Coverage(roads,this.project);
    this.x=new Float64Array(nodes.length);
    this.y=new Float64Array(nodes.length);
    nodes.forEach((p,i)=>{[this.x[i],this.y[i]]=this.project(p);});
    const size=ways.reduce((total,w)=>total+(w[3].length-1)*(w[2]?1:2),0);
    this.head=new Int32Array(nodes.length).fill(-1);
    this.next=new Int32Array(size);
    this.target=new Int32Array(size);
    this.wayId=new Int32Array(size);
    this.cost=new Float64Array(size);
    this.fastest=0;
    let edge=0;
    const insert=(a,b,way,weight)=>{
      this.next[edge]=this.head[a];
      this.head[a]=edge;
      this.target[edge]=b;
      this.wayId[edge]=way;
      this.cost[edge++]=weight;
    };
    this.entries=[];
    for (const [name,x,y,kind] of places)
      this.entries.push({name,coords:[x,y],kind:kind || 'Lieu',text:normalize(name),type:normalize(kind||''),poi:true,
        aliases:(aliases.get(name)||[]).map(normalize),
        prominent:this.entries.length<20});
    this.streets=new Map();
    ways.forEach((way,index)=>{
      const [name,speed,directed,path]=way;
      this.fastest=Math.max(this.fastest,speed);
      for(let j=1;j<path.length;j++){
        const a=path[j-1], b=path[j];
        const time=this.metres(a,b)/speed;
        insert(a,b,index,time);
        if(!directed) insert(b,a,index,time);
      }
      if (name && canStop(way)) {
        if (!this.streets.has(name)) this.streets.set(name,[]);
        this.streets.get(name).push(index);
      }
    });
    // A street result represents a real point near its centre. Allow a second
    // street to disambiguate it by intersection, or use a precise map pin.
    for (const [id,segments] of this.streets) {
      let x=0,y=0,count=0;
      for (const index of segments) for(const v of ways[index][3]) {
        x+=this.x[v]; y+=this.y[v]; count++;
      }
      x/=count; y/=count;
      let dist=Infinity, closest;
      for (const index of segments) for(const v of ways[index][3]) {
        const d=(x-this.x[v])**2+(y-this.y[v])**2;
        if (d<dist) {dist=d; closest=v;}
      }
      const name=names[id];
      this.entries.push({name,coords:nodes[closest],kind:'Rue · point central',text:normalize(name),street:id});
    }
  }
  metres(a,b) {return Math.hypot(this.x[a]-this.x[b],this.y[a]-this.y[b]);}

  search(query) {
    const gps=query.trim().match(/^(-?\d+\.?\d*)\s*,\s*(-?\d+\.?\d*)$/);
    if (gps) return Math.abs(+gps[1])<=90 && Math.abs(+gps[2])<=180 ?
      [{name:query.trim(),coords:[+gps[2],+gps[1]],kind:'Coordonnées GPS'}] : [];
    const parts=query.split(/\s*[&/]\s*/).map(normalize);
    const [q,other]=parts;
    if (!q) return [];
    const tokens=q.split(' ');
    const matches=[];
    for (const entry of this.entries) {
      const text=entry.aliases?.find(a=>a===q) ||
        (!entry.text.includes(q) && entry.aliases?.find(a=>a.startsWith(q))) || entry.text;
      if (other && !entry.street) continue;
      if (!tokens.every(token=>text.includes(token) || entry.type?.includes(token))) continue;
      const rank=text===q || entry.type===q ? 0 : text.startsWith(q)?1 : text.includes(' '+q)?2 : text.includes(q)?3:4;
      matches.push({entry,score:rank*1000+text.length+(entry.prominent?-50:entry.poi?0:60)});
    }
    matches.sort((a,b)=>a.score-b.score);
    const results=[];
    if (other) {
      // Identify junctions by common OSM nodes, even if both one-way
      // streets end at the junction and neither has an outgoing edge.
      const crossing=new Map();
      for (const [id,ways] of this.streets) {
        if (!normalize(this.names[id]).includes(other)) continue;
        for (const index of ways) for (const v of this.ways[index][3]) {
          if (!crossing.has(v)) crossing.set(v,new Set());
          crossing.get(v).add(id);
        }
      }
      const hit=new Set();
      for (const {entry} of matches.slice(0,25)) {
        for (const way of this.streets.get(entry.street)) for (const v of this.ways[way][3]) {
          if (hit.has(v)) continue;
          for (const id of crossing.get(v)||[]) {
            const name=this.names[id];
            if (name!==entry.name) {
              hit.add(v);
              results.push({name:entry.name+' / '+name,coords:this.nodes[v],kind:'Carrefour'});
              if (results.length===7) return results;
              break;
            }
          }
        }
      }
      return results;
    }
    for(const {entry} of matches){
      if (results.some(r=>r.name===entry.name && Math.hypot(r.coords[0]-entry.coords[0],r.coords[1]-entry.coords[1])<.002)) continue;
      const {name,coords,kind}=entry;
      results.push({name,coords,kind});
      if (results.length===7) break;
    }
    return results;
  }

  snap(point) {
    const [x,y]=this.project(point.coords);
    let best=(point.kind && point.kind!=='Coordonnées GPS' ? 1200:450)**2;
    let hit;
    for (let index=0;index<this.ways.length;index++) {
      const way=this.ways[index];
      if (!canStop(way)) continue;
      const nodes=way[3];
      for (let i=1;i<nodes.length;i++) {
        const a=nodes[i-1],b=nodes[i], ax=this.x[a],ay=this.y[a];
        const dx=this.x[b]-ax,dy=this.y[b]-ay;
        const t=clamp(((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy));
        const d=(x-ax-dx*t)**2+(y-ay-dy*t)**2;
        if (d<best) {
          best=d;
          hit={a,b,index,t};
          if (best<.000001) break;
        }
      }
      if (best<.000001) break;
    }
    if (!hit) throw new Error('Aucune voie accessible à proximité. Choisissez un point plus proche d’une rue de la zone couverte.');
    const {a,b,t,index}=hit;
    const way=this.ways[index];
    const street=this.names[way[0]]||way[4]||'Point sur la carte';
    const coords=blend(this.nodes[a],this.nodes[b],t);
    return {...hit,coords,name:point.name||street,street,gap:Math.round(Math.sqrt(best)),requested:point.coords};
  }

  // A* with partial origin and destination edges. Endpoints may lie in the
  // middle of a one-way street, including on the same edge in reverse order.
  route(start,end) {
    const {nodes,ways}=this;
    const [x,y]=this.project(end.coords);
    const h=i=>Math.hypot(this.x[i]-x,this.y[i]-y)/this.fastest;
    if (Math.hypot(...this.project(start.coords).map((v,i)=>v-[x,y][i]))<8)
      throw new Error('Ces deux points sont trop proches. Choisissez une autre destination.');
    const queue=new Queue();
    const dist=new Float64Array(nodes.length).fill(Infinity);
    const parent=new Int32Array(nodes.length).fill(-1);
    const via=new Int32Array(nodes.length);
    function offer(v,cost,p,w) {
      if (cost>=dist[v]) return;
      dist[v]=cost; parent[v]=p; via[v]=w;
      queue.push(v,cost,cost+h(v));
    }
    const price=p=>this.metres(p.a,p.b)/ways[p.index][1];
    offer(start.b,(1-start.t)*price(start),-1,start.index);
    if(!ways[start.index][2] || start.t===0) offer(start.a,start.t*price(start),-1,start.index);
    const ends=new Map([[end.a,end.t*price(end)]]);
    if(!ways[end.index][2] || end.t===1) ends.set(end.b,(1-end.t)*price(end));
    let win=Infinity, finish=-1;
    if(start.index===end.index && start.a===end.a && start.b===end.b &&
       (!ways[start.index][2] || start.t<end.t)) win=price(start)*Math.abs(start.t-end.t);
    while (queue.heap.length) {
      const {id,cost,priority}=queue.pop();
      if (priority>=win) break;
      if (cost>dist[id]) continue;
      if(ends.has(id) && cost+ends.get(id)<win) {win=cost+ends.get(id);finish=id;}
      for(let e=this.head[id];e!==-1;e=this.next[e])
        offer(this.target[e],cost+this.cost[e],id,this.wayId[e]);
    }
    if (!Number.isFinite(win)) throw new Error('Aucune liaison routière entre ces points. Déplacez un repère.');
    const chain=[];
    for (let v=finish;v!==-1;v=parent[v]) chain.push([nodes[v],via[v]]);
    chain.reverse();
    chain.push([end.coords,end.index]);
    const path=[start.coords], links=[];
    let distanceKm=0,coveredKm=0;
    const sensors=new Set();
    for (const [to,index] of chain) {
      const way=ways[index];
      const p=this.project(path.at(-1)),q=this.project(to);
      const km=Math.hypot(p[0]-q[0],p[1]-q[1])/1000;
      if (km<.000001) continue;
      const id=this.coverage.match(p,q,way);
      distanceKm+=km;
      if (id!==null) {sensors.add(id);coveredKm+=km;}
      links.push({id,km,speed:way[1],name:this.names[way[0]]||way[4]||'Voie sans nom'});
      path.push(to);
    }
    return {custom:true,from:start.name,to:end.name,path,links,distanceKm,coveredKm,
      coords:[path[0],path.at(-1)],stops:[start.name,end.name],sensorIds:[...sensors]};
  }
}
