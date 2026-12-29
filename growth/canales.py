"""Panel "Canales de adquisición": una fila por canal y mes, desde la foto del CRM.

    python3 run.py canales gasto <respuesta.json>   # valida y guarda el gasto de Meta por conjunto y mes
    python3 run.py canales apper <corridas> <negocios> <sdr> [ventas]   # gasto de Agente Apper
    python3 run.py canales armar                    # data/canales.json (todas las filas)
    python3 run.py canales diff <lo-publicado.jsonl> <carpeta>   # solo lo que cambió, listo para escribir

Definiciones (las del propio panel, "Cómo se calcula cada número"):
  generados       prospectos creados en el mes
  noCalifican     de esos, los que están en Prospecto no útil
  derivados       negociaciones con Fecha de derivación en el mes, igual que el Monitor (Joana,
                  28/12/2026)
  derivadosAlta   prospectos convertidos en el mes, por el mes en que se crearon: dice cuántos
                  derivados son de leads generados dentro del período elegido. Se cuenta desde el
                  prospecto y no por LEAD_ID, porque muchas negociaciones no lo traen (diciembre
                  de 2026: 51 creadas sin prospecto vinculado).
  presupuestados  negociaciones con Fecha de Presupuestado en el mes
  cerrados, mrr   negociaciones con Fecha de cierre en el mes
  inversion       Meta por conjunto (config/canales_panel.yaml) + Google Ads del SPA
                  + Apper (búsqueda y WhatsApp, del panel Apper Maps; no está en el Monitor)
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from . import ingest, metrics
from .config import RAIZ, Config

CONF = RAIZ / "config" / "canales_panel.yaml"
GASTO = RAIZ / "data" / "meta_conjuntos_mes.json"
SALIDA = RAIZ / "data" / "canales.json"
APPER = RAIZ / "data" / "apper_gasto.json"
ART = timezone(timedelta(hours=-3))
# Los mismos supuestos del panel Apper Maps: precio por mensaje y días entre los 3 de la serie
APPER_PRECIO_MSG, APPER_ESPERAS = 0.06, (3, 5)
# Los meses cerrados de data/meta_spend.json quedaron con el gasto de cada día al momento de leerlo y
# Meta lo corrigió después (septiembre de 2026: 5.849 ARS). Hasta 1% es corrección; más, está mal.
TOLERANCIA = 0.01
CAMPOS = ("inversion", "generados", "noCalifican", "derivados", "presupuestados", "cerrados", "mrr")


class NoCuadra(Exception):
    pass


def _conf() -> dict:
    return yaml.safe_load(CONF.read_text(encoding="utf-8"))


def _spend_mes() -> dict[str, float]:
    tot = defaultdict(float)
    for d, v in json.loads((RAIZ / "data" / "meta_spend.json").read_text(encoding="utf-8"))["dias"].items():
        tot[d[:7]] += v.get("total_ars", 0.0)
    return tot


# ---------------------------------------------------------------- gasto de Meta
def cargar_gasto(ruta: Path) -> str:
    """Reemplaza los meses que trae la respuesta. No escribe nada si un mes no cuadra con el
    total de la cuenta (data/meta_spend.json, que ya viene validado)."""
    d = json.loads(Path(ruta).read_text(encoding="utf-8"))
    filas = d["ad_entities"]
    filas = json.loads(filas) if isinstance(filas, str) else filas
    if (d.get("pagination") or {}).get("next_cursor"):
        raise NoCuadra("la respuesta vino cortada (trae next_cursor): pedir la página que falta")
    meses = defaultdict(list)
    for f in filas:
        mes = f["date_start"][:7]
        if f["date_stop"][:7] != mes or not f["date_start"].endswith("-01"):
            raise NoCuadra(f"una fila no es de un mes desde el día 1: {f['date_start']} a {f['date_stop']}")
        meses[mes].append({"id": f["id"], "conjunto": f["name"], "campana_id": f["campaign_id"],
                           "campana": f["campaign_name"], "ars": float(f["amount_spent"]["value"])})
    cuenta = _spend_mes()
    for mes, fs in sorted(meses.items()):
        s = sum(f["ars"] for f in fs)
        if abs(s - cuenta.get(mes, 0.0)) > max(2.0, TOLERANCIA * s):
            raise NoCuadra(f"{mes}: los conjuntos suman {s:,.2f} ARS y la cuenta {cuenta.get(mes, 0.0):,.2f} ARS")
    doc = json.loads(GASTO.read_text(encoding="utf-8")) if GASTO.exists() else {"meses": {}}
    doc["meses"].update(meses)
    doc["meses"] = dict(sorted(doc["meses"].items()))
    GASTO.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return "OK: " + ", ".join(f"{m} {sum(f['ars'] for f in fs):,.0f} ARS ({sum(f['ars'] for f in fs) - cuenta.get(m, 0):+,.0f} vs. cuenta)" for m, fs in sorted(meses.items()))


def canal_de_gasto(fila: dict, reglas: dict) -> str:
    if fila["campana_id"] in reglas["redes_ids"]:
        return "redes"
    for texto, canal in reglas["conjuntos"].items():
        if fila["conjunto"].startswith(texto):
            return canal
    for texto, canal in reglas["campanas"].items():
        if texto in fila["campana"]:
            return canal
    return "meta"


# ---------------------------------------------------------------- gasto de Apper
def cargar_apper(corridas: Path, negocios: Path, sdr: Path, ventas: Path | None = None) -> str:
    """Gasto de Agente Apper por mes y zona, con la misma cuenta que su panel: búsqueda (costo_usd de
    la corrida) + mensajes de WhatsApp que ya salieron. Lee los JSONL de db_list y guarda SOLO los
    totales: los negocios tienen teléfonos y nunca entran al repo."""
    def leer(p):
        if not p:
            return {}
        filas = [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.startswith("{")]
        return {f["id"]: f["data"] for f in filas if "id" in f}

    def fecha(s):
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=ART)

    cs, ns, es, vs = leer(corridas), leer(negocios), leer(sdr), leer(ventas)
    if not cs or not ns:
        raise NoCuadra("Apper: no llegaron corridas o negocios")
    ahora, meses, busqueda, wa = datetime.now(ART), {}, 0.0, 0

    def sumar(dia, corrida, usd):
        m = meses.setdefault(dia[:7], {})
        c = cs[corrida]
        nombre = f"Semana {c.get('semana_num')} · {c.get('zona')}"
        m[nombre] = m.get(nombre, 0.0) + usd

    for i, c in cs.items():
        busqueda += float(c.get("costo_usd") or 0)
        sumar(c["fecha_inicio"], i, float(c.get("costo_usd") or 0))
    for i, n in ns.items():
        if n.get("wa_estado") != "enviado" or not n.get("wa_fecha_1") or n.get("corrida") not in cs:
            continue
        f1 = fecha(n["wa_fecha_1"])
        f2 = f1 + timedelta(days=APPER_ESPERAS[0])
        envios = [f1, f2, f2 + timedelta(days=APPER_ESPERAS[1])]
        s = es.get(i, {})
        # la serie se corta si el negocio respondió o pidió que no lo contacten
        if s.get("crm_origen") == "whatsapp" or {s.get("estado"), vs.get(i, {}).get("estado")} & {"no_interesado", "baja"}:
            envios = envios[:1]
        for f in envios:
            if f <= ahora or f is f1:
                wa += 1
                sumar(f.astimezone(ART).date().isoformat(), n["corrida"], APPER_PRECIO_MSG)
    doc = {"leido": ahora.date().isoformat(), "meses": {m: {k: round(v, 2) for k, v in x.items()} for m, x in sorted(meses.items())}}
    APPER.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f"OK: búsqueda US$ {busqueda:.2f} + {wa} WhatsApp US$ {wa * APPER_PRECIO_MSG:.2f} = US$ {busqueda + wa * APPER_PRECIO_MSG:.2f}"


# ---------------------------------------------------------------- filas
def _mapa_origenes(cfg: Config, conf: dict):
    por_origen, por_funnel, resto = {}, {}, "otros"
    for canal, c in conf["canales"].items():
        for o in c.get("origenes", []):
            por_origen[o] = canal
        for f in c.get("canales_funnel", []):
            por_funnel[f] = canal
        if c.get("eventos"):
            for r in sorted((RAIZ / "cursos" / "eventos").glob("20*/dashboard.json")):
                o = json.loads(r.read_text(encoding="utf-8")).get("origen_source_id")
                if o:
                    por_origen.setdefault(o, canal)
        if c.get("resto"):
            resto = canal
    return lambda s: por_origen.get(str(s or "")) or por_funnel.get(cfg.canal_de_origen(s)) or resto


def armar(cfg: Config | None = None) -> dict:
    cfg, conf = cfg or Config(), _conf()
    snap = ingest.cargar_ultimo()
    hasta, f, g = snap["ventana"]["hasta"], cfg["funnel"], cfg["gasto"]
    canal_de = _mapa_origenes(cfg, conf)
    meses = [m for m, _, _ in metrics.meses(conf["inicio"] + "-01", hasta)]
    filas = {(c, m): {**dict.fromkeys(CAMPOS, 0), "derivadosAlta": {}, "campanas": {}, "origenes": {}} for c in conf["canales"] for m in meses}
    otros = defaultdict(int)

    def sumar(origen, fecha, campo, n=1):
        k = (canal_de(origen), metrics._dia(fecha)[:7])
        if k in filas and metrics._dia(fecha) <= hasta:
            filas[k][campo] += n

    for l in snap["prospectos"]:
        s, d = l.get("SOURCE_ID"), l.get("DATE_CREATE")
        sumar(s, d, "generados")
        k = (canal_de(s), metrics._dia(d)[:7])
        if k in filas and metrics._dia(d) <= hasta:     # de qué origen de Bitrix viene cada generado
            nombre = snap["catalogo_origenes"].get(str(s), str(s)) if s else "Sin origen"
            filas[k]["origenes"][nombre] = filas[k]["origenes"].get(nombre, 0) + 1
        if l.get("STATUS_ID") == "JUNK":
            sumar(s, d, "noCalifican")
        if l.get("STATUS_ID") == f["derivado"]["status_convertido"]:
            alta = metrics._dia(d)[:7]
            # la conversión puede figurar unas horas antes que el alta (husos distintos en Bitrix)
            conv = max(metrics._dia(l.get(f["derivado"]["campo_fecha_lead"]))[:7], alta)
            if (canal_de(s), conv) in filas:
                por_alta = filas[canal_de(s), conv]["derivadosAlta"]
                por_alta[alta] = por_alta.get(alta, 0) + 1
        if canal_de(s) == "otros":
            otros[snap["catalogo_origenes"].get(str(s), str(s))] += 1
    for x in snap["negociaciones"]:
        s = x.get("SOURCE_ID")
        sumar(s, x.get(f["derivado"]["campo_fecha_deal"]), "derivados")
        sumar(s, x.get(f["presupuestado"]["campo_fecha"]), "presupuestados")
        sumar(s, x.get(f["cierre"]["campo_fecha"]), "cerrados")
        sumar(s, x.get(f["cierre"]["campo_fecha"]), "mrr", metrics._mrr_usd(x, cfg))

    tc = g["meta_api"]["cotizacion_ars_usd"]
    gasto = json.loads(GASTO.read_text(encoding="utf-8"))["meses"]
    for m in meses:
        for x in gasto.get(m, []):
            canal, por_conjunto = canal_de_gasto(x, conf["gasto_meta"]), False
            if canal not in ("meta", "redes"):
                por_conjunto = any(x["conjunto"].startswith(t) for t in conf["gasto_meta"]["conjuntos"])
            fila, nombre = filas[canal, m], x["conjunto"] if por_conjunto else x["campana"]
            fila["inversion"] += x["ars"] / tc
            fila["campanas"][nombre] = fila["campanas"].get(nombre, 0) + x["ars"] / tc
    espejo = int(g["meta_api"]["tipo_gasto_espejo"])
    ult_google = ""
    for it in snap["gastos"]:
        tipo, dia = int(it.get(g["campo_tipo"]) or 0), metrics._dia(it.get(g["campo_fecha"]))
        if tipo == espejo or cfg.es_overhead(tipo) or dia[:7] not in meses:
            continue
        funnel = cfg.canal_de_tipo_gasto(tipo)
        if funnel == "google":
            filas["google", dia[:7]]["inversion"] += metrics._monto_usd(it.get(g["campo_monto"]), cfg)
            ult_google = max(ult_google, dia)
    ult_meta = max(json.loads((RAIZ / "data" / "meta_spend.json").read_text(encoding="utf-8"))["dias"])
    if meses[-1] not in gasto and ult_meta[:7] == meses[-1]:
        raise NoCuadra(f"falta el gasto de Meta por conjunto de {meses[-1]}: run.py canales gasto")

    apper = json.loads(APPER.read_text(encoding="utf-8"))
    for m, zonas in apper["meses"].items():
        if m in meses:
            filas["apper", m]["inversion"] += sum(zonas.values())
            filas["apper", m]["campanas"].update(zonas)

    docs = {}
    for (c, m), v in filas.items():
        v["inversion"], v["mrr"] = round(v["inversion"], 2), round(v["mrr"], 2)
        v["campanas"] = {k: round(n, 2) for k, n in v["campanas"].items()}
        docs[f"{c}_{m}"] = {"canal": c, "mes": m, **v}
        if sum(v["origenes"].values()) != v["generados"]:
            raise NoCuadra(f"{c} {m}: los orígenes no suman los generados")

    # El total del panel tiene que ser el del CRM y el de la cuenta de Meta, sin perder nada.
    base = metrics.calcular(snap, cfg, conf["inicio"] + "-01", hasta)["general"]
    for campo, ref in (("generados", "prospectos"), ("derivados", "derivados"),
                       ("noCalifican", "no_calificados"), ("presupuestados", "presupuestados"),
                       ("cerrados", "cierres"), ("mrr", "mrr_cerrado_usd"), ("inversion", "gasto_usd")):
        # el Monitor no tiene el gasto de Apper: se compara sin ese canal
        s = sum(d[campo] for d in docs.values() if campo != "inversion" or d["canal"] != "apper")
        if abs(s - base[ref]) > (TOLERANCIA * base[ref] if campo == "inversion" else 1 if campo == "mrr" else 0):
            raise NoCuadra(f"{campo}: el panel suma {s:,.2f} y el funnel {base[ref]:,.2f}")
    estado = {"crm": hasta, "meta": ult_meta, "google": ult_google, "apper": apper["leido"], "desde": conf["inicio"],
              "inversion": {c: v["inversion"] for c, v in conf["canales"].items()}}
    out = {"estado": estado, "otros": dict(sorted(otros.items(), key=lambda kv: -kv[1])), "filas": docs}
    SALIDA.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def diff(publicado: Path, carpeta: Path) -> list[dict]:
    """Compara con lo que hay en el panel (JSONL de db_list con as_file de data/canales/registros y
    data/canales/estado, uno atrás del otro: id, data, version) y deja en la carpeta un
    archivo por documento que cambió. Devuelve la lista `files` de db_write_files."""
    hay = {}
    for linea in Path(publicado).read_text(encoding="utf-8").splitlines():
        if linea.strip().startswith("{") and '"id"' in linea:
            d = json.loads(linea)
            # meta y google existen en las dos colecciones: las fechas se reconocen por "fuente"
            hay[("estado/" if "fuente" in d["data"] else "registros/") + d["id"]] = d
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ops = []
    salida = json.loads(SALIDA.read_text(encoding="utf-8"))
    docs = {}                       # un documento por canal, con sus meses adentro
    for d in salida["filas"].values():
        d = dict(d)
        docs.setdefault(f"registros/{d['canal']}", {"canal": d.pop("canal"), "meses": []})["meses"].append(d)
    for orden, (i, nombre) in enumerate((("crm", "CRM"), ("meta", "Meta"), ("google", "Google Ads"), ("apper", "Apper")), 1):
        docs[f"estado/{i}"] = {"fuente": i, "nombre": nombre, "hasta": salida["estado"][i], "orden": orden}
    for ruta, d in docs.items():
        if ruta in hay and hay[ruta]["data"] == d:
            continue
        r = carpeta / (ruta.replace("/", "_") + ".json")
        r.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        op = {"op": "set", "path": f"data/canales/{ruta}", "file_path": str(r.resolve())}
        if ruta in hay:
            op["ifVersion"] = hay[ruta]["version"]
        ops.append(op)
    return ops
