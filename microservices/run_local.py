"""Start the five application processes on loopback only, with disposable H2 databases."""
from pathlib import Path
import argparse, os, socket, subprocess, sys, time, signal
from urllib.request import urlopen

root = Path(__file__).resolve().parent
os.chdir(root)
args = argparse.ArgumentParser(description=__doc__)
args.add_argument('--port', type=int, default=8080)
args.add_argument('--no-build', action='store_true')
args = args.parse_args()
services = [('network',8081), ('traffic',8082), ('forecast',8083), ('gateway',args.port)]
for port in [8000]+[p for _,p in services]:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',port))
if not args.no_build:
    for mod,_ in services:
        subprocess.run(['mvn','-q','-f',mod+'/pom.xml','package'],check=True)
children = []
def stop(*_):
    raise KeyboardInterrupt
signal.signal(signal.SIGTERM,stop)
try:
    children.append(subprocess.Popen([sys.executable,'-m','uvicorn','service:app','--app-dir','inference',
                                      '--host','127.0.0.1','--port','8000','--log-level','warning']))
    for name,port in services:
        env = {k:v for k,v in os.environ.items() if not k.startswith('SPRING_DATASOURCE_')}
        env.update(NETWORK_URL='http://127.0.0.1:8081',DATA_URL='http://127.0.0.1:8082',
                   FORECAST_URL='http://127.0.0.1:8083',AI_URL='http://127.0.0.1:8000')
        children.append(subprocess.Popen(['java','-Xmx240m','-jar',name+'/target/app.jar',
                                          '--server.address=127.0.0.1','--server.port='+str(port),
                                          '--logging.level.root=WARN','--spring.main.banner-mode=off'],env=env))
    for port in [8000]+[p for _,p in services]:
        for attempt in range(100):
            if any(c.poll() is not None for c in children):
                raise RuntimeError('Arrêt prématuré d’un service')
            try:
                with urlopen('http://127.0.0.1:%d/health'%port,timeout=2) as r:
                    if r.status == 200: break
            except OSError: pass
            time.sleep(.5)
        else: raise RuntimeError(f'Port {port} indisponible')
    print(f'UrbanFlow Smart   http://127.0.0.1:{args.port}   (Ctrl+C pour arrêter)',flush=True)
    while True:
        time.sleep(1)
        if any(p.poll() is not None for p in children):
            raise RuntimeError('Un service a quitté')
except KeyboardInterrupt:
    pass
finally:
    for p in children:
        if p.poll() is None: p.terminate()
    for p in children:
        try: p.wait(timeout=8)
        except subprocess.TimeoutExpired: p.kill()
