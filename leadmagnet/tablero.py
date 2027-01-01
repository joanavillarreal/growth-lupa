#!/usr/bin/env python3
"""
Tablero del lead magnet "Calculadora de fiado" (campaña JY | Lead Magnet Calculadora Fiado (AGENTE META)).

Uso:
    python3 leadmagnet/tablero.py [--hasta AAAA-MM-DD]

Mide y arma el panel:
  - Meta: suma `anuncio-diario.json` de todas las guardias (meta/datos/meta-ads/guardia/<fecha>/mcp/),
    por anuncio y por día, desde el inicio de la campaña. Si un día aparece en varias guardias
    gana la más nueva (Meta corrige atribución). No vuelve a pedir nada a Meta.
  - Bitrix (por BITRIX_WEBHOOK_URL, solo lectura): prospectos con origen Lead Magnet (UC_CT8131)
    desde el 25/11/2026, su etapa, los comentarios "[Lead magnet]" de la secuencia de WhatsApp
    y las actividades "Llamar: ..." de Yamila.

Escribe:
  leadmagnet/datos/<hoy>.json    agregados, sin datos personales (se commitea)
  leadmagnet/crudos/<hoy>.json   respuestas de Bitrix tal cual (nombres y empresas: NO se commitea)
  leadmagnet/panel/index.html    el panel (trae nombres: NO se commitea; vive en el artefacto)
"""
import argparse, datetime as dt, glob, html, json, os, re, sys, urllib.parse, urllib.request

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AQUI = os.path.dirname(os.path.abspath(__file__))
CAMPANA_ID = "120255364860950427"
CAMPANA = "JY | Lead Magnet Calculadora Fiado (AGENTE META)"
ORIGEN = "UC_CT8131"
DESDE = "2026-11-25"
OBJETIVO = 50
CAMPO_TIPO = "UF_CRM_1772648753515"
ART = dt.timezone(dt.timedelta(hours=-3))

REPUESTOS = {"942", "944", "946", "948", "950", "1258"}
TALLER = {"954"}

PASOS = [  # (clave, etiqueta, patrón sobre el texto del comentario "[Lead magnet] ...")
    ("cliente", "Dijo que ya es cliente", r"ya es cliente"),
    ("demo", "Quiere ver la demo", r"ver la demo"),
    ("ahora_no", "Ahora no", r"ahora no"),
    ("sin_resp", "Sin respuesta a los 3", r"no respondi|sin respuesta"),
    ("m3", "Mensaje 3", r"mensaje 3"),
    ("m2", "Mensaje 2", r"mensaje 2"),
    ("m1", "Mensaje 1", r"mensaje 1"),
]


def bitrix(metodo, params):
    base = os.environ["BITRIX_WEBHOOK_URL"].rstrip("/")
    q = urllib.parse.urlencode(params, doseq=True)
    with urllib.request.urlopen(f"{base}/{metodo}.json?{q}", timeout=40) as r:
        d = json.load(r)
    if "error" in d:
        raise RuntimeError(f"{metodo}: {d.get('error')} {d.get('error_description', '')}")
    return d


def bitrix_todo(metodo, params):
    out, start = [], 0
    while True:
        d = bitrix(metodo, {**params, "start": start})
        out += d.get("result", [])
        if "next" not in d:
            return out
        start = d["next"]


def a_art(s):
    return dt.datetime.fromisoformat(s).astimezone(ART)


def entidades(ruta):
    with open(ruta, encoding="utf-8") as f:
        d = json.load(f)
    r = d.get("ad_entities", d) if isinstance(d, dict) else d
    return json.loads(r) if isinstance(r, str) else (r or [])


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def resultados(r):
    v = (r.get("results") or {}).get("values")
    return int(num(v[0].get("value"))) if v else 0


def medir_meta(hasta):
    dias = {}  # (ad_id, fecha) -> fila, gana la guardia más nueva
    carpetas = sorted(glob.glob(os.path.join(RAIZ, "meta/datos/meta-ads/guardia/20[0-9][0-9]-*/mcp/anuncio-diario.json")))
    for ruta in carpetas:
        for r in entidades(ruta):
            if r.get("campaign_name") != CAMPANA or r["date_start"] < DESDE or r["date_start"] > hasta:
                continue
            dias[(r["id"], r["date_start"])] = r
    anuncios, diario = {}, {}
    for (aid, fecha), r in sorted(dias.items()):
        nombre = r["name"]
        a = anuncios.setdefault(nombre, {"anuncio": nombre, "corto": nombre.split(" |")[0], "id": aid,
                                         "gasto": 0.0, "impresiones": 0, "clics": 0, "leads_meta": 0})
        g, c, l = num(r["amount_spent"]["value"]), int(num(r.get("link_click"))), resultados(r)
        a["gasto"] += g; a["impresiones"] += int(num(r.get("impressions"))); a["clics"] += c; a["leads_meta"] += l
        d = diario.setdefault(fecha, {"fecha": fecha, "gasto": 0.0, "clics": 0, "leads_meta": 0})
        d["gasto"] += g; d["clics"] += c; d["leads_meta"] += l
    ultima = os.path.basename(os.path.dirname(os.path.dirname(carpetas[-1]))) if carpetas else None
    # Control: el total de la campaña en la última guardia tiene que cuadrar con la suma (si cubre todo).
    control = None
    if ultima:
        tot = [x for x in entidades(os.path.join(RAIZ, f"meta/datos/meta-ads/guardia/{ultima}/mcp/campana-total.json"))
               if x.get("id") == CAMPANA_ID]
        if tot:
            control = {"guardia": ultima, "gasto": num(tot[0]["amount_spent"]["value"]),
                       "leads_meta": resultados(tot[0]), "clics": int(num(tot[0].get("link_click")))}
    return sorted(anuncios.values(), key=lambda a: -a["gasto"]), [diario[k] for k in sorted(diario)], ultima, control


def paso_de(texto):
    t = texto.lower()
    for clave, _, pat in PASOS:
        if re.search(pat, t):
            return clave
    return "otro"


def es_cliente(texto_titulo, texto_comentarios, pasos):
    """«Ya es cliente»: comentario de la secuencia, marca del título o respuesta del formulario."""
    return ("cliente" in pasos or "ya es cliente" in (texto_titulo or "").lower()
            or re.search(r"cliente de boxer\?:\s*s[ií]", (texto_comentarios or "").lower()) is not None)


def medir_bitrix(ajustes):
    campos = bitrix("crm.lead.fields", {})["result"]
    tipos = {i["ID"]: i["VALUE"] for i in campos[CAMPO_TIPO].get("items", [])}
    etapas = {s["STATUS_ID"]: s["NAME"] for s in bitrix("crm.status.list", {"filter[ENTITY_ID]": "STATUS"})["result"]}
    leads = bitrix_todo("crm.lead.list", {
        "filter[SOURCE_ID]": ORIGEN, "filter[>=DATE_CREATE]": DESDE, "order[ID]": "ASC",
        "select[]": ["ID", "TITLE", "NAME", "LAST_NAME", "COMPANY_TITLE", "DATE_CREATE", "STATUS_ID",
                     "UTM_CONTENT", "UTM_TERM", "COMMENTS", CAMPO_TIPO, "ASSIGNED_BY_ID", "CONTACT_ID"]})
    crudo = {"leads": leads, "comentarios": {}, "actividades": {}, "contactos": {}}

    def seguimiento(tipo_ent, owner_type, ent_id, clave):
        com = bitrix_todo("crm.timeline.comment.list", {"filter[ENTITY_ID]": ent_id, "filter[ENTITY_TYPE]": tipo_ent,
                                                        "select[]": ["ID", "CREATED", "COMMENT"]})
        act = bitrix_todo("crm.activity.list", {"filter[OWNER_TYPE_ID]": owner_type, "filter[OWNER_ID]": ent_id,
                                                "select[]": ["ID", "SUBJECT", "CREATED", "COMPLETED", "PROVIDER_ID"]})
        crudo["comentarios"][clave], crudo["actividades"][clave] = com, act
        secuencia = sorted([c for c in com if c.get("COMMENT", "").lstrip().startswith("[Lead magnet]")],
                           key=lambda c: c["CREATED"])
        # Llamadas: las «Llamar: …» de la secuencia y las «Volver a intentar por llamado» que Yamila
        # cargó a mano a los primeros 4 (antes de la secuencia).
        llamar = [a for a in act if re.match(r"llamar|.*por llamado", (a.get("SUBJECT") or "").lower())]
        return [paso_de(c["COMMENT"]) for c in secuencia], llamar

    def fila(l, pasos, llamar, fecha, extra):
        t = l.get(CAMPO_TIPO) or ""
        nombre = " ".join(x for x in [l.get("NAME"), l.get("LAST_NAME")] if x) or l.get("TITLE") or ""
        return {
            "id": l["ID"], "fecha": fecha,
            "nombre": nombre, "negocio": l.get("COMPANY_TITLE") or l.get("TITLE") or "",
            "tipo": tipos.get(t, "Sin dato"),
            "grupo": "Casas de repuestos" if t in REPUESTOS else "Talleres" if t in TALLER else "Otros",
            "anuncio": (l.get("UTM_CONTENT") or "").split(" |")[0] or "Sin anuncio",
            "conjunto": l.get("UTM_TERM") or "",
            "etapa_id": l["STATUS_ID"], "etapa": etapas.get(l["STATUS_ID"], l["STATUS_ID"]),
            "pasos": pasos, "paso_actual": pasos[-1] if pasos else None,
            "ya_cliente": es_cliente(l.get("TITLE"), l.get("COMMENTS"), pasos),
            "llamar_creadas": len(llamar), "llamar_hechas": sum(a.get("COMPLETED") == "Y" for a in llamar),
            **extra,
        }

    prospectos = []
    for l in leads:
        pasos, llamar = seguimiento("lead", 1, l["ID"], l["ID"])
        prospectos.append(fila(l, pasos, llamar, a_art(l["DATE_CREATE"]).strftime("%Y-%m-%d %H:%M"), {"en_contacto": False}))
    # Válidos que ya estaban en el CRM: la fila sale del prospecto viejo (etapa, tipo de negocio) y la
    # secuencia, del contacto. La fecha es la del formulario nuevo (ajustes.json).
    for v in ajustes.get("validos_en_contacto", []):
        viejo = bitrix("crm.lead.get", {"id": v["prospecto_viejo"]})["result"]
        crudo["contactos"][v["contacto"]] = viejo
        pasos, llamar = seguimiento("contact", 3, v["contacto"], "contacto-" + v["contacto"])
        prospectos.append(fila(viejo, pasos, llamar, v["fecha"] + " 00:00", {"en_contacto": True, "contacto": v["contacto"]}))
    return prospectos, crudo


def resumir(anuncios, diario, prospectos, ajustes, hoy, ultima, control):
    gasto = sum(a["gasto"] for a in anuncios)
    leads_meta = sum(a["leads_meta"] for a in anuncios)
    clics = sum(a["clics"] for a in anuncios)
    # Regla de Joana (21/12/2026): los clientes no cuentan para los 50; se informan aparte.
    clientes_crm = [p for p in prospectos if p["ya_cliente"]]
    clientes_ajuste = ajustes.get("clientes_sin_prospecto", [])
    clientes = len(clientes_crm) + len(clientes_ajuste)
    validos = [p for p in prospectos if not p["ya_cliente"]]
    n = len(validos)
    leads_validos = leads_meta - clientes
    tiene = lambda k: sum(k in p["pasos"] for p in validos)
    derivados = sum(p["etapa_id"] == "CONVERTED" for p in validos)
    demo = tiene("demo")
    llamados = sum(p["llamar_hechas"] > 0 for p in validos)
    div = lambda a, b: round(a / b, 2) if b else None
    for a in anuncios:
        a["prospectos"] = sum(p["anuncio"] == a["corto"] for p in validos)
        a["clientes"] = sum(p["anuncio"] == a["corto"] for p in clientes_crm) + sum(c["anuncio"] == a["corto"] for c in clientes_ajuste)
        a["cpl_meta"] = div(a["gasto"], a["leads_meta"])
        a["ctr_form"] = div(100 * a["leads_meta"], a["clics"])
        a["gasto"] = round(a["gasto"], 2)
    grupos = {}
    for p in validos:
        g = grupos.setdefault(p["grupo"], {"grupo": p["grupo"], "prospectos": 0, "demo": 0, "derivados": 0, "tipos": {}})
        g["prospectos"] += 1; g["demo"] += "demo" in p["pasos"]; g["derivados"] += p["etapa_id"] == "CONVERTED"
        g["tipos"][p["tipo"]] = g["tipos"].get(p["tipo"], 0) + 1
    return {
        "fecha": hoy, "meta_hasta": diario[-1]["fecha"] if diario else None, "guardia": ultima, "control_meta": control,
        "objetivo": OBJETIVO, "gasto": round(gasto, 2), "leads_meta": leads_meta, "clics": clics,
        "clientes": clientes, "clientes_en_crm": len(clientes_crm), "clientes_ajuste": len(clientes_ajuste),
        "leads_validos": leads_validos, "validos_crm": n, "validos_en_contacto": sum(p["en_contacto"] for p in validos),
        "ctr_form": div(100 * leads_meta, clics), "prospectos": n,
        "cpl_meta": div(gasto, leads_meta), "cpl_valido": div(gasto, leads_validos), "cpl_real": div(gasto, n),
        "embudo": {"leads_meta": leads_meta, "clientes": clientes, "leads_validos": leads_validos, "prospectos": n,
                   "m1": tiene("m1"), "m2": tiene("m2"), "m3": tiene("m3"),
                   "demo": demo, "ahora_no": tiene("ahora_no"), "sin_resp": tiene("sin_resp"),
                   "llamados": llamados, "derivados": derivados},
        "en_secuencia": sum(bool(p["pasos"]) for p in validos),
        "costo_demo": div(gasto, demo), "costo_derivado": div(gasto, derivados),
        "etapas": {e: sum(p["etapa"] == e for p in validos) for e in sorted({p["etapa"] for p in validos})},
        "anuncios": anuncios, "diario": [{**d, "gasto": round(d["gasto"], 2)} for d in diario],
        "grupos": sorted(grupos.values(), key=lambda g: -g["prospectos"]),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    ap.add_argument("--hasta", help="último día de Meta (por defecto, ayer)")
    a = ap.parse_args()
    hoy = dt.datetime.now(ART).date()
    hasta = a.hasta or (hoy - dt.timedelta(days=1)).isoformat()

    anuncios, diario, ultima, control = medir_meta(hasta)
    with open(os.path.join(AQUI, "ajustes.json"), encoding="utf-8") as f:
        ajustes = json.load(f)
    prospectos, crudo = medir_bitrix(ajustes)
    datos = resumir(anuncios, diario, prospectos, ajustes, hoy.isoformat(), ultima, control)

    if control and control["guardia"] and diario and diario[0]["fecha"] >= (dt.date.fromisoformat(control["guardia"]) - dt.timedelta(days=14)).isoformat():
        if abs(control["gasto"] - datos["gasto"]) > 1 or control["leads_meta"] != datos["leads_meta"]:
            sys.exit(f"NO CUADRA: suma diaria {datos['gasto']} ARS / {datos['leads_meta']} leads contra "
                     f"campana-total {control['gasto']} / {control['leads_meta']} (guardia {control['guardia']})")

    for sub in ("datos", "crudos", "panel"):
        os.makedirs(os.path.join(AQUI, sub), exist_ok=True)
    with open(os.path.join(AQUI, "datos", f"{hoy}.json"), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False, indent=1)
    with open(os.path.join(AQUI, "crudos", f"{hoy}.json"), "w", encoding="utf-8") as f:
        json.dump(crudo, f, ensure_ascii=False, indent=1)

    plantilla = open(os.path.join(AQUI, "panel", "plantilla.html"), encoding="utf-8").read()
    bloque = json.dumps({"datos": datos, "prospectos": [p for p in prospectos if not p["ya_cliente"]],
                         "pasos": {k: e for k, e, _ in PASOS}}, ensure_ascii=False).replace("</", "<\\/")
    with open(os.path.join(AQUI, "panel", "index.html"), "w", encoding="utf-8") as f:
        f.write(plantilla.replace("/*DATOS*/null", bloque))

    print(f"Meta {DESDE} a {datos['meta_hasta']}: {datos['gasto']:.0f} ARS, {datos['leads_meta']} leads, {datos['clics']} clics"
          f" (control campana-total {control})")
    print(f"Válidos: {datos['leads_validos']} de {datos['leads_meta']} leads de Meta; clientes {datos['clientes']} "
          f"({datos['clientes_en_crm']} en el CRM + {datos['clientes_ajuste']} a mano)")
    print(f"Bitrix: {datos['validos_crm']} válidos en el CRM ({datos['validos_en_contacto']} en contacto), "
          f"en secuencia {datos['en_secuencia']}, etapas {datos['etapas']}")
    print(f"Embudo: {datos['embudo']}")


if __name__ == "__main__":
    main()
