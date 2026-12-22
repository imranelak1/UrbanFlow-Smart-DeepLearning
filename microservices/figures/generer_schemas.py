"""Génère l'architecture et la séquence en SVG, PDF et PNG, en français et en anglais.

Les logos viennent de Simple Icons (CC0) et sont copiés dans icones.json.
Le PDF et le PNG sont produits par Google Chrome sans interface.
    python3 figures/generer_schemas.py
"""
from html import escape
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ICONS = json.loads((HERE / "icones.json").read_text())
CHROME = os.environ.get("CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

INK, SLATE, MUTED, LINE = "#102A35", "#3E5663", "#5F7682", "#B9C8CF"
REST, CALL, SQL, EVENT = "#0B3B4A", "#0E7C6B", "#5D4F96", "#D9541E"
REST_T, CALL_T, SQL_T, EVENT_T, WASH = "#E8F0F3", "#E4F3EF", "#F0EDF8", "#FDEDE4", "#F6F9FA"


class Svg:
    def __init__(self, width, height, lang):
        self.width, self.height, self.fr, self.parts = width, height, lang == "fr", []

    def t(self, english, french):
        return french if self.fr else english

    def add(self, markup):
        self.parts.append(markup)

    def rect(self, x, y, w, h, fill="#fff", stroke=LINE, width=1.5, radius=10, dash=None):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{width}"{extra}/>')

    def text(self, x, y, value, size=18, color=INK, weight=400, anchor="start", mono=False, halo=None):
        family = "Menlo, monospace" if mono else "Helvetica Neue, Helvetica, Arial, sans-serif"
        outline = f' stroke="{halo}" stroke-width="7" stroke-linejoin="round" paint-order="stroke"' if halo else ""
        self.add(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
                 f'fill="{color}" text-anchor="{anchor}"{outline}>{escape(value)}</text>')

    def lines(self, x, y, values, step=24, **options):
        for i, value in enumerate(values):
            self.text(x, y + i * step, value, **options)

    def icon(self, name, x, y, size, color=None):
        path, brand = ICONS[name]
        self.add(f'<path transform="translate({x} {y}) scale({size / 24})" fill="{color or brand}" d="{path}"/>')

    def path(self, points, color=REST, width=2.4, dash=None, start=False, end=True):
        marks = (f' marker-end="url(#m{color[1:]})"' if end else "") + (f' marker-start="url(#m{color[1:]})"' if start else "")
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<polyline points="{" ".join(f"{x},{y}" for x, y in points)}" fill="none" stroke="{color}" '
                 f'stroke-width="{width}" stroke-linejoin="round"{extra}{marks}/>')

    def envelope(self, x, y, w=34, h=23):
        self.add(f'<g transform="translate({x - w / 2} {y - h / 2})"><rect width="{w}" height="{h}" rx="3" fill="#fff" '
                 f'stroke="{EVENT}" stroke-width="2"/><path d="M1.5 3 L{w / 2} {h * .62} L{w - 1.5} 3" fill="none" '
                 f'stroke="{EVENT}" stroke-width="2" stroke-linejoin="round"/></g>')

    def cylinder(self, x, y, w, h, title, rows, logo=True):
        e = 11
        self.add(f'<path d="M{x} {y + e} V{y + h - e} A{w / 2} {e} 0 0 0 {x + w} {y + h - e} V{y + e}" fill="{SQL_T}" '
                 f'stroke="{SQL}" stroke-width="1.8"/><ellipse cx="{x + w / 2}" cy="{y + e}" rx="{w / 2}" ry="{e}" '
                 f'fill="#fff" stroke="{SQL}" stroke-width="1.8"/>')
        top = y + 2 * e + (50 if logo else 19)
        if logo: self.icon("postgresql", x + w / 2 - 13, y + 2 * e + 5, 26, SQL)
        self.text(x + w / 2, top, title, 17.5, SQL, 700, "middle", mono=True)
        for i, row in enumerate(rows):
            self.text(x + w / 2, top + (22 if logo else 19) + (20 if logo else 18) * i, row, 15.5, SLATE, anchor="middle")

    def render(self):
        heads = "".join(
            f'<marker id="m{c[1:]}" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.4" markerHeight="6.4" '
            f'orient="auto-start-reverse"><path d="M0 0.8 L10 5 L0 9.2 z" fill="{c}"/></marker>'
            for c in (REST, CALL, SQL, EVENT, SLATE))
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" '
                f'width="{self.width}" height="{self.height}"><defs>{heads}</defs>'
                f'<rect width="100%" height="100%" fill="#fff"/>{"".join(self.parts)}</svg>')


def service(s, x, y, w, h, icon, name, code, details):
    s.rect(x, y, w, h, stroke="#8FA6B0", width=1.8, radius=12)
    s.rect(x + 12, y + 12, 40, 40, WASH, "#DCE6EA", 1.2, 8)
    s.icon(icon, x + 19, y + 19, 26)
    s.text(x + 62, y + 39, name, 20.5, INK, 700)
    s.text(x + 14, y + 74, code, 15.5, MUTED, mono=True)
    s.lines(x + 14, y + 99, details, 23, size=17.5, color=SLATE)


def architecture(lang):
    s = Svg(1480, 934, lang)
    t = s.t
    # Clients
    s.rect(14, 16, 236, 850, "#fff", MUTED, 1.8, 6, "9 7")
    s.text(132, 48, t("Client apps", "Clients"), 20, INK, 700, "middle")
    clients = [
        ("openstreetmap", t("Route planner", "Trajets"), ["Los Angeles", "Marrakech"], 132),
        ("javascript", t("Analysis view", "Analyse"), [t("forecasts, errors", "prévisions, erreurs"), t("alert history", "historique des alertes")], 372),
        ("python", t("REST clients", "Clients REST"), [t("tests, load,", "tests, charge,"), t("evaluation", "évaluation")], 612)]
    for icon, name, rows, y in clients:
        s.rect(30, y, 204, 152, WASH, "#8FA6B0", 1.8, 12)
        s.icon(icon, 115, y + 16, 34, {"javascript": "#B8960C", "python": "#3776AB"}.get(icon, CALL))
        s.text(132, y + 78, name, 20, INK, 700, "middle")
        for i, row in enumerate(rows):
            s.text(132, y + 104 + 23 * i, row, 17.5, SLATE, anchor="middle")
        s.path([(234, y + 76), (304, y + 76)], REST, 2.8)

    # Docker host
    s.rect(272, 16, 1194, 850, "none", MUTED, 1.8, 6, "9 7")
    s.icon("docker", 290, 27, 30)
    s.text(330, 49, t("Docker host, private Compose network", "Hôte Docker, réseau Compose privé"), 20, INK, 700)

    # Gateway
    s.rect(306, 72, 160, 776, REST_T, REST, 2.2, 12)
    s.icon("springboot", 361, 262, 50)
    s.text(386, 348, t("API gateway", "Passerelle API"), 21, INK, 700, "middle")
    s.text(386, 374, "Spring Cloud", 17.5, SLATE, anchor="middle")
    s.text(386, 396, "Gateway MVC", 17.5, SLATE, anchor="middle")
    s.rect(332, 416, 108, 32, REST, REST, 1, 16)
    s.text(386, 438, "port 8080", 17, "#fff", 700, "middle")
    for i, row in enumerate(t(["serves the", "interface, routes", "/api/**, answers", "503 if a service", "is down"],
                              ["sert l'interface,", "route /api/**,", "répond 503 si", "un service est", "arrêté"])):
        s.text(386, 482 + 23 * i, row, 16.5, SLATE, anchor="middle")
    s.text(386, 618, t("only public port", "seul port publié"), 16.5, REST, 700, "middle")

    # Inference, reachable only from the forecast service
    s.rect(530, 72, 480, 126, stroke="#8FA6B0", width=1.8, radius=12)
    for i, icon in enumerate(("fastapi", "pytorch")):
        s.rect(544 + 50 * i, 86, 42, 42, WASH, "#DCE6EA", 1.2, 8)
        s.icon(icon, 551 + 50 * i, 93, 28)
    s.text(650, 105, t("AI inference", "Inférence IA"), 21, INK, 700)
    s.text(650, 126, "ai-inference :8000", 15.5, MUTED, mono=True)
    s.lines(546, 156, t(["LSTM, GCN-LSTM, gated GCN-LSTM", "no database, no public route"],
                        ["LSTM, GCN-LSTM, GCN-LSTM à porte", "sans base de données ni route publique"]), 25, size=18, color=SLATE)
    for i in range(3):
        s.add(f'<path d="M{930 - 7 * i} {94 + 7 * i} h40 l16 16 v42 h-56 z" fill="#fff" stroke="{CALL}" stroke-width="1.8"/>')
    s.text(944, 150, ".pt", 16.5, CALL, 700, "middle", mono=True)
    s.text(944, 186, t("5 weights", "5 poids"), 15.5, SLATE, anchor="middle")

    # Forecast
    s.rect(530, 254, 750, 148, "#fff", CALL, 2.6, 12)
    s.rect(544, 268, 42, 42, CALL_T, "#BFE0D8", 1.2, 8)
    s.icon("springboot", 551, 275, 28)
    s.text(600, 287, t("Traffic forecast", "Prévision du trafic"), 21, INK, 700)
    s.text(600, 308, "traffic-forecast-service :8083", 15.5, MUTED, mono=True)
    chips = t([("1  check", "order, gaps"), ("2  assemble", "graph + last hour"), ("3  infer", "12 horizons"), ("4  save", "forecast + event")],
              [("1  contrôler", "ordre, trous"), ("2  assembler", "graphe + historique"), ("3  prévoir", "12 échéances"), ("4  enregistrer", "prévision + événement")])
    for i, (head, sub) in enumerate(chips):
        x = 544 + 182 * i
        s.rect(x, 326, 174, 64, CALL_T, "#BFE0D8", 1.2, 9)
        s.text(x + 12, 352, head, 17.5, CALL, 700)
        s.text(x + 12, 376, sub, 16 if len(sub) < 21 else 14.8, SLATE)

    # Services with one schema each
    s.rect(516, 456, 778, 190, "#F3F6F7", LINE, 1.5, 12)
    service(s, 530, 470, 228, 162, "springboot", t("Road network", "Réseau routier"), "road-network-service",
            t(["port 8081", "26 sensors, 75 links"], ["port 8081", "26 capteurs, 75 liens"]))
    service(s, 782, 470, 228, 162, "springboot", t("Traffic data", "Données trafic"), "traffic-data-service",
            t(["port 8082", "speeds, CSV import"], ["port 8082", "vitesses, import CSV"]))
    service(s, 1052, 470, 228, 162, "springboot", t("Alerts", "Alertes"), "alert-service",
            t(["port 8084", "speed below 40 mph"], ["port 8084", "vitesse sous 40 mph"]))
    s.path([(466, 328), (528, 328)], REST, 2.8)
    s.path([(466, 551), (514, 551)], REST, 2.8)

    # Internal REST calls
    s.path([(770, 254), (770, 200)], CALL, 2.8)
    s.text(784, 233, "POST /predict", 17, CALL, 600)
    for x, label in ((644, t("graph", "graphe")), (896, t("last hour", "mesures"))):
        s.path([(x, 402), (x, 468)], CALL, 2.8)
        s.text(x + 13, 435, label, 17, CALL, 600)

    # Database
    s.rect(516, 694, 778, 156, SQL_T, SQL, 2.6, 12)
    for x, schema, tables in ((644, "network", ["sensor", "edge"]), (896, "traffic", ["observation", "import_job"]),
                              (1031, "forecast", ["prediction", "outbox"]), (1166, "alerts", ["event", "alert"])):
        s.cylinder(x - 62, 710, 124, 92, schema, tables, logo=False)
    for x, y in ((644, 632), (896, 632), (1031, 402), (1166, 632)):
        s.path([(x, y), (x, 708)], SQL, 2.8)
    s.text(1042, 435, "SQL", 17, SQL, 700)
    s.icon("postgresql", 530, 812, 32, SQL)
    s.text(918, 836, t("PostgreSQL 16 database: one schema and one account per service",
                       "Base de données PostgreSQL 16 : un schéma et un compte par service"), 20, SQL, 700, "middle")

    # Event bus
    s.add(f'<path d="M1352 272 V632 A49 15 0 0 0 1450 632 V272" fill="{EVENT_T}" stroke="{EVENT}" stroke-width="2.4"/>'
          f'<ellipse cx="1401" cy="272" rx="49" ry="15" fill="#fff" stroke="{EVENT}" stroke-width="2.4"/>')
    s.icon("rabbitmq", 1382, 298, 38)
    s.add('<g transform="translate(1394 620) rotate(-90)">')
    s.text(0, 0, t("Event bus, RabbitMQ", "Bus d'événements, RabbitMQ"), 21 if not s.fr else 18.5, INK, 700)
    s.text(0, 26, "urbanflow.events", 16.5, SLATE, mono=True)
    s.add("</g>")
    s.path([(1280, 328), (1350, 328)], EVENT, 2.8, "8 5")
    s.envelope(1312, 328, 30, 21)
    s.text(1316, 306, t("publish", "publie"), 16.5, EVENT, 700, "middle")
    s.path([(1352, 551), (1282, 551)], EVENT, 2.8, "8 5")
    s.envelope(1320, 551, 30, 21)
    s.text(1323, 529, t("read", "reçoit"), 16.5, EVENT, 700, "middle")

    # Legend
    y = 902
    for x, color, dash, label in ((30, REST, None, t("public REST route", "route REST publique")),
                                  (330, CALL, None, t("internal REST call", "appel REST interne")),
                                  (630, SQL, None, t("SQL access to its own schema", "accès SQL à son propre schéma")),
                                  (1030, EVENT, "8 5", t("asynchronous event", "événement asynchrone"))):
        s.path([(x, y), (x + 50, y)], color, 2.8, dash)
        s.text(x + 62, y + 6, label, 18, SLATE)
    return s


def sequence(lang):
    s = Svg(1480, 900, lang)
    t = s.t
    lanes = {"web": (84, t("Browser", "Navigateur"), "javascript"), "gate": (296, t("Gateway", "Passerelle"), "springboot"),
             "fore": (522, t("Forecast", "Prévision"), "springboot"), "net": (724, t("Network", "Réseau"), "springboot"),
             "data": (892, t("Traffic data", "Données"), "springboot"), "ai": (1064, t("Inference", "Inférence"), "pytorch"),
             "bus": (1232, "RabbitMQ", "rabbitmq"), "alert": (1392, t("Alerts", "Alertes"), "springboot")}
    s.rect(10, 92, 1460, 506, CALL_T, "#BFE0D8", 1.4, 10)
    s.rect(10, 612, 1460, 274, EVENT_T, "#F3CBB5", 1.4, 10)
    for x, name, icon in lanes.values():
        s.path([(x, 74), (x, 880)], LINE, 1.8, "5 6", end=False)
        s.rect(x - 76, 14, 152, 58, "#fff", "#8FA6B0", 1.8, 10)
        s.icon(icon, x - 64, 29, 27, {"javascript": "#B8960C"}.get(icon))
        s.text(x - 30, 50, name, 17.5, INK, 700)

    s.text(1456, 120, t("Synchronous: the client waits", "Synchrone : le client attend"), 18, CALL, 700, "end", halo=CALL_T)
    s.text(1456, 640, t("Asynchronous: the client already has its answer", "Asynchrone : le client a déjà sa réponse"), 18, EVENT, 700, "end", halo=EVENT_T)

    def call(number, a, b, y, label, color=REST, dash=None, back=None):
        xa, xb = lanes[a][0], lanes[b][0]
        sign = 1 if xb > xa else -1
        s.path([(xa + 3 * sign, y), (xb - 3 * sign, y)], color, 2.5, dash)
        halo = CALL_T if y < 600 else EVENT_T
        middle = (xa + xb) / 2 + (8 * sign if number else 0)
        s.text(middle, y - 9, label, 17, INK, 500, "middle", halo=halo)
        if back: s.text((xa + xb) / 2, y + 22, back, 16, MUTED, anchor="middle", halo=halo)
        if number:
            s.add(f'<circle cx="{xa}" cy="{y}" r="13" fill="{color}"/>')
            s.text(xa, y + 5.5, str(number), 15, "#fff", 700, "middle")

    def work(lane, y, h, rows, color=CALL, w=258):
        x = lanes[lane][0]
        s.rect(x - w / 2, y, w, h, "#fff", color, 1.8, 8)
        for i, row in enumerate(rows):
            s.text(x, y + 24 + 22 * i, row, 16.5, INK, 700 if i == 0 else 400, "middle")

    call(1, "web", "gate", 150, "POST /api/predictions")
    call(None, "gate", "fore", 150, t("route", "route"))
    call(2, "fore", "ai", 196, "GET /models", CALL, back=t("version, sensor order", "version, ordre des capteurs"))
    call(3, "fore", "net", 252, t("graph", "graphe"), CALL, back="26 × 26")
    call(4, "fore", "data", 300, t("last hour", "dernière heure"), CALL, back="12 × 26")
    work("fore", 336, 58, [t("Check order and gaps", "Contrôler ordre et trous"), t("mismatch: HTTP 409", "incohérence : HTTP 409")])
    call(5, "fore", "ai", 428, "POST /predict", CALL, back=t("12 speeds per sensor", "12 vitesses par capteur"))
    work("fore", 466, 58, [t("Save in PostgreSQL", "Enregistrer dans PostgreSQL"), t("forecast + event, 1 transaction", "prévision et événement")])
    call(6, "fore", "web", 566, t("201 Created: forecast ID, speeds, alerts", "201 Created : identifiant, vitesses, alertes"), REST, "7 5")
    call(7, "fore", "bus", 672, t("outbox relay: forecast.created", "relais : forecast.created"), EVENT, "8 5",
         back=t("confirmed once a queue holds it", "confirmé quand la file l'a reçu"))
    s.envelope(1180, 672)
    call(8, "bus", "alert", 730, t("deliver", "livre"), EVENT, "8 5")
    work("alert", 748, 58, ["PostgreSQL", t("once per event", "sans doublon")], EVENT, 162)
    call(9, "web", "gate", 846, "GET /api/alerts")
    call(None, "gate", "alert", 846, t("stored alerts, also readable while the forecast service or RabbitMQ is down",
                                       "alertes stockées, lisibles même sans service de prévision ni RabbitMQ"))
    return s


def export(svg, name):
    target = HERE / name
    target.with_suffix(".svg").write_text(svg.render(), encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "page.html"
        w, h = svg.width, svg.height
        page.write_text(f'<!doctype html><meta charset="utf-8"><style>@page{{size:{w}px {h}px;margin:0}}'
                        f'html,body{{margin:0;width:{w}px;height:{h}px;overflow:hidden}}svg{{display:block}}</style>{svg.render()}', encoding="utf-8")
        common = [CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={folder}/profile", "--hide-scrollbars"]
        subprocess.run([*common, "--no-pdf-header-footer", f"--print-to-pdf={target}.pdf", page.as_uri()], check=True, capture_output=True)
        subprocess.run([*common, f"--window-size={w},{h}", "--force-device-scale-factor=1.5", f"--screenshot={target}.png", page.as_uri()],
                       check=True, capture_output=True)
    print(name)


if __name__ == "__main__":
    if not (Path(CHROME).exists() or shutil.which(CHROME)):
        raise SystemExit("Google Chrome est nécessaire. Indiquez son chemin avec la variable CHROME.")
    for lang, suffix in (("fr", ""), ("en", "-en")):
        export(architecture(lang), "architecture" + suffix)
        export(sequence(lang), "sequence" + suffix)
