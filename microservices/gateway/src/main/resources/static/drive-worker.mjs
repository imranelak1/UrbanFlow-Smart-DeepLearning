import {DriveGraph} from './routing.mjs';
import {network} from './planner.mjs';

let graph;
async function init(city, roads) {
  const response = await fetch('map/'+city+'-drive.json.gz');
  if (!response.ok) throw new Error('Réseau routier indisponible.');
  const bytes = new Uint8Array(await response.arrayBuffer());
  const body = bytes[0] === 31 && bytes[1] === 139 ?
    new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip')) : bytes;
  const data = await new Response(body).json();
  graph = new DriveGraph(data,network(roads));
  return data.places;
}

self.onmessage = async ({data:{id,op,args}}) => {
  try {
    let result;
    switch(op) {
      case 'init': result=await init(...args); break;
      case 'search': result=graph.search(...args); break;
      case 'snap': result=graph.snap(...args); break;
      case 'route': result=graph.route(...args); break;
      default: throw new Error('Commande inconnue');
    }
    self.postMessage({id,result});
  } catch (e) { self.postMessage({id,error:e.message}); }
};
