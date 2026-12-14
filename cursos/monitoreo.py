#!/usr/bin/env python3
"""Monitoreo de cursos y webinars: qué eventos están abiertos y cómo vienen.

Lee cursos/eventos.yaml, la respuesta exacta del conector de Google Sheets (la planilla
de inscriptos), el resumen de Bitrix (cursos/scripts/bitrix.py --json) y la respuesta
exacta de Meta, y actualiza el dashboard.json del evento. No escribe en ningún lado
más que en el repo: ni Bitrix, ni la planilla, ni mensajes a inscriptos.

Uso:
  python3 cursos/monitoreo.py estado [--fecha AAAA-MM-DD] [--json]
      Estado de cada evento (por_abrir, inscripcion_abierta, realizado, cerrado).

  python3 cursos/monitoreo.py medir <slug> --planilla P.json --bitrix B.json
          [--meta M.json] [--fecha AAAA-MM-DD]
      Valida los crudos (regla 9), calcula stats, ritmo y alertas, actualiza
      cursos/eventos/<slug>/dashboard.json y deja el resumen sin datos personales en
      cursos/datos/<fecha>/<slug>.json. Imprime la tarjeta del evento.

  python3 cursos/monitoreo.py medir-workshop <slug> --agenda DIR [--meta M.json]
          [--meta-conjuntos C.json] [--fecha AAAA-MM-DD]
      Lo mismo para un workshop (tipo: workshop), que no tiene planilla: lee la «Agenda de
      workshops» (ArtifactData list con out_dir=DIR: DIR/workshops/*.json y
      DIR/personas/*.json). Mide por grupo (una fecha por grupo) y acumulado. Los clientes se
      cuentan aparte. Con `source_id`, pasar --bitrix (bitrix.py origen --json); sin él,
      derivaciones y cierres van null (PENDIENTE).

  python3 cursos/monitoreo.py resumen [--fecha AAAA-MM-DD]
      Junta los resúmenes del día: el JSON para `parte.py cursos --datos` y las
      líneas para el resumen de cierre de Slack.

Un número que no se pudo leer queda como estaba y se dice; nunca se estima.
"""
import argparse
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

RAIZ = Path(__file__).resolve().parent.parent
CURSOS = RAIZ / "cursos"
TZ = ZoneInfo("America/Argentina/Buenos_Aires")

COLUMNAS = ["Timestamp", "Nombre", "Apellido", "Teléfono", "Email", "Negocio",
            "Tipo de negocio", "¿Cliente Boxer?", "Fuente", "Estado", "Mensaje Enviado",
            "Estado CRM", "Tipo Bitrix", "ID Contacto", "ID Registro", "Asistió",
            "Observaciones"]
ESTADOS_CRM = {"Nuevo — creado en CRM", "Existente — reactivación", "Cliente Boxer",
               "Dice ser cliente — no está en el CRM", "No procesado"}
SI = {"si", "sí", "x", "true", "1", "presente"}
DIAS_RECIEN_PASADO = 15


# ------------------------------------------------------------------ eventos y estado

def hoy():
    return dt.datetime.now(TZ).date()


def cargar_eventos():
    return yaml.safe_load((CURSOS / "eventos.yaml").read_text(encoding="utf-8"))["eventos"]


def _fecha(v):
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v))


def estado(cfg, fecha):
    if cfg.get("cerrado"):
        return "cerrado"
    ultima = max(_fecha(f) for f in cfg["fechas"])
    apertura = _fecha(cfg["apertura"]) if cfg.get("apertura") else None
    if apertura and fecha < apertura:
        return "por_abrir"
    if fecha <= ultima:
        return "inscripcion_abierta"
    return "realizado"


def faltan_datos(cfg):
    """Lo que Vent todavía no pasó y sin lo cual el evento no se puede medir.

    Un workshop no tiene planilla: se mide desde la agenda (`registro`). Su origen en Bitrix
    puede faltar: se mide igual y derivaciones y cierres quedan PENDIENTE."""
    if cfg.get("tipo") == "workshop":
        return [] if (cfg.get("registro") or {}).get("url") else ["registro"]
    return [c for c in ("planilla", "source_id") if not cfg.get(c)]


def campanas_publicadas(cfg):
    """Campañas de Meta del evento que ya existen en vivo. Una marcada `borrador: true` todavía
    no se publicó: ads_get_ad_entities no la devuelve, no tiene gasto y no se pide."""
    return [c for c in (cfg.get("meta") or {}).get("campanas") or [] if not c.get("borrador")]


def sin_prueba(filas, cfg):
    """Saca las filas de prueba que Vent marcó en `filas_prueba` (nombre y apellido)."""
    prueba = {(f["nombre"].strip().lower(), f["apellido"].strip().lower())
              for f in cfg.get("filas_prueba") or []}
    quedan = [f for f in filas if (f["Nombre"].lower(), f["Apellido"].lower()) not in prueba]
    return quedan, len(filas) - len(quedan)


def eventos_abiertos(fecha=None):
    """Lo que usa que_toca_hoy.py: {slug: estado} de los que no están cerrados."""
    fecha = fecha or hoy()
    return {s: e for s, cfg in cargar_eventos().items()
            if (e := estado(cfg, fecha)) != "cerrado"}


# ------------------------------------------------------------------ lectura de crudos

def leer_planilla(ruta):
    """Respuesta exacta de get_values: {"range": ..., "values": [[encabezados], filas...]}."""
    try:
        crudo = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"planilla: el crudo no abre como JSON ({e})")
    valores = crudo.get("values")
    if not valores:
        sys.exit("planilla: la respuesta no trae `values` (¿hoja vacía o rango mal pedido?)")
    encabezados = [h.strip() for h in valores[0]]
    avisos = []
    # n8n y la plantilla madre dependen de los encabezados: se comparan por posición.
    for i, esperado in enumerate(COLUMNAS):
        real = encabezados[i] if i < len(encabezados) else "(falta)"
        if real != esperado:
            avisos.append(f"la columna {chr(65 + i)} dice «{real}» y la plantilla madre "
                          f"dice «{esperado}»")
    filas = []
    for fila in valores[1:]:
        fila = list(fila) + [""] * (len(COLUMNAS) - len(fila))
        if not any(str(c).strip() for c in fila[:4]):
            continue                                  # fila vacía
        filas.append({c: str(fila[i]).strip() for i, c in enumerate(COLUMNAS)})
    if len(valores) - 1 >= 499:
        avisos.append("la planilla llegó al tope del rango pedido (A1:Q500): pedir más filas")
    return filas, avisos


def fecha_de(timestamp):
    """'3/11/2026, 03:47:44' -> 2026-11-03. La hora viene en 12 h sin AM/PM: solo se usa el día."""
    try:
        d, m, a = timestamp.split(",")[0].strip().split("/")
        return dt.date(int(a), int(m), int(d))
    except ValueError:
        return None


def leer_meta(ruta, campanas):
    """Respuesta exacta de ads_get_ad_entities; devuelve (gasto ARS, detalle)."""
    try:
        crudo = json.loads(Path(ruta).read_text(encoding="utf-8"))
        entidades = crudo["ad_entities"]
        if isinstance(entidades, str):
            entidades = json.loads(entidades)
    except (OSError, KeyError, json.JSONDecodeError) as e:
        sys.exit(f"meta: el crudo no abre o no trae ad_entities ({e})")
    por_id = {str(e["id"]): e for e in entidades}
    faltan = [c["id"] for c in campanas if str(c["id"]) not in por_id]
    if faltan:
        sys.exit(f"meta: la respuesta no trae las campañas {faltan}: volver a pedir")
    total, detalle = 0.0, []
    for c in campanas:
        gasto = por_id[str(c["id"])].get("amount_spent")
        if gasto is None:
            # Recién publicada: Meta no devuelve amount_spent hasta que gasta algo.
            detalle.append({"id": c["id"], "nombre": por_id[str(c["id"])].get("name"), "gasto": None})
            continue
        if gasto.get("unit") != "ARS":
            sys.exit(f"meta: la campaña {c['id']} viene en {gasto.get('unit')}, no en ARS")
        total += float(gasto["value"])
        detalle.append({"id": c["id"], "nombre": por_id[str(c["id"])].get("name"),
                        "gasto": float(gasto["value"])})
    if all(d["gasto"] is None for d in detalle):
        return None, detalle          # sin gasto todavía: la inversión queda null, no 0
    return round(total, 2), detalle


# ------------------------------------------------------------------ cálculo

def es_si(v):
    return v.strip().lower() in SI


def medir(slug, cfg, filas, avisos_planilla, bitrix, meta, fecha):
    st = estado(cfg, fecha)
    ultima = max(_fecha(f) for f in cfg["fechas"])
    primera = min(_fecha(f) for f in cfg["fechas"])

    total = len(filas)
    cliente = Counter(f["¿Cliente Boxer?"].strip().lower().replace("í", "i") for f in filas)
    clientes_si = cliente.get("si", 0)
    clientes_no = cliente.get("no", 0)
    estado_crm = Counter(f["Estado CRM"] for f in filas)
    tipo_bitrix = Counter(f["Tipo Bitrix"] for f in filas)
    # Leads de Meta cargados a mano por ClickUp cuando n8n no los tomó: se cuentan como Meta
    # (`fuente_meta_manual` del evento, por «ID Registro»; lo avisa Vent).
    manual = {str(i) for i in cfg.get("fuente_meta_manual") or []}
    fuente = Counter("Meta" if f.get("ID Registro", "").strip() in manual else f["Fuente"]
                     for f in filas)
    asistentes = sum(1 for f in filas if es_si(f["Asistió"]))

    por_dia = Counter()
    sin_fecha = 0
    for f in filas:
        d = fecha_de(f["Timestamp"])
        if d:
            por_dia[d] += 1
        else:
            sin_fecha += 1
    signups, acumulado = [], 0
    for d in sorted(por_dia):
        acumulado += por_dia[d]
        signups.append({"fecha": d.isoformat(), "nuevos": por_dia[d], "acumulado": acumulado})

    stats = {
        "total": total, "clientes_si": clientes_si, "clientes_no": clientes_no,
        "asistentes": asistentes, "meta_leads": fuente.get("Meta", 0),
        "derivaciones": bitrix["derivaciones"], "cierres": bitrix["cierres"],
        "leads_prospecto": tipo_bitrix.get("Prospecto", 0),
        "leads_negociacion": tipo_bitrix.get("Negociación", 0),
        "prospectos_abiertos": bitrix["prospectos_abiertos"],
    }
    inversion = meta[0] if meta else None

    # ---- ritmo
    obj = (cfg.get("objetivos") or {}).get("inscriptos_min")
    ritmo = None
    if obj and st in ("por_abrir", "inscripcion_abierta"):
        apertura = _fecha(cfg["apertura"]) if cfg.get("apertura") else (min(por_dia) if por_dia else fecha)
        dias_corridos = max((fecha - apertura).days + 1, 1)
        faltan_dias = (primera - fecha).days
        por_dia_hoy = total / dias_corridos
        faltan = max(obj + 1 - total, 0)           # "más de 40" = 41
        ritmo = {"objetivo": f"más de {obj}", "dias_corridos": dias_corridos,
                 "faltan_dias": faltan_dias, "por_dia": round(por_dia_hoy, 1),
                 "faltan_inscriptos": faltan,
                 "necesario_por_dia": round(faltan / faltan_dias, 1) if faltan_dias > 0 else None}

    # ---- alertas (solo las que se pueden afirmar con lo leído)
    alertas = []
    inval = [f for f in filas if f["Estado"] == "Teléfono inválido"]
    if inval:
        alertas.append(f"{len(inval)} teléfono(s) inválido(s): no recibieron la confirmación "
                       "ni entraron al CRM (corregir a mano)")
    no_env = [f for f in filas if f["Mensaje Enviado"] == "No enviado"]
    if no_env:
        alertas.append(f"{len(no_env)} con «Mensaje Enviado» = No enviado (mirar el historial de n8n)")
    sin_crm = [f for f in filas if not f["Estado CRM"] and f["Estado"] != "Teléfono inválido"]
    if sin_crm:
        alertas.append(f"{len(sin_crm)} sin «Estado CRM»: el flujo se cortó después de la confirmación")
    raros = {k: v for k, v in estado_crm.items() if k and k not in ESTADOS_CRM}
    if raros:
        alertas.append("valores de «Estado CRM» fuera de la lista (quedan sin mensaje de cosecha): "
                       + ", ".join(f"«{k}» ({v})" for k, v in raros.items()))
    dice = estado_crm.get("Dice ser cliente — no está en el CRM", 0)
    if dice and st == "realizado":
        alertas.append(f"{dice} «Dice ser cliente — no está en el CRM»: revisar a mano antes de la cosecha")
    otros = cliente.keys() - {"si", "no"}
    if otros:
        alertas.append(f"{sum(cliente[k] for k in otros)} sin «¿Cliente Boxer?» Si/No")
    if sin_fecha:
        alertas.append(f"{sin_fecha} fila(s) con Timestamp que no se pudo leer (no entran en la curva)")
    if st == "realizado" and total and asistentes == 0:
        alertas.append("el evento pasó y «Asistió» está vacía: sin eso no hay show rate ni cosecha")
    if ritmo and ritmo["faltan_dias"] <= 3 and total < obj / 2:
        alertas.append(f"ritmo de inscripción bajo: {total} inscriptos a {ritmo['faltan_dias']} días "
                       f"(menos de la mitad del objetivo de más de {obj})")
    if total >= 10 and clientes_si / total > 0.6:
        alertas.append(f"{clientes_si} de {total} son clientes Boxer ({clientes_si / total:.0%}): "
                       "el evento no está trayendo datos nuevos")
    ids_planilla = {f["ID Registro"] for f in filas if f["Tipo Bitrix"] == "Prospecto" and f["ID Registro"]}
    fuera = [i for i in bitrix.get("ids_prospectos", []) if i not in ids_planilla]
    if fuera:
        alertas.append(f"{len(fuera)} prospecto(s) con el origen del evento en Bitrix que no están "
                       f"en la planilla (IDs {', '.join(fuera)}): entraron por otro lado; avisar, no tocar")
    if st == "realizado" and (fecha - ultima).days > DIAS_RECIEN_PASADO:
        alertas.append(f"pasó hace {(fecha - ultima).days} días y sigue sin cerrar: falta que Vent lo cierre")
    if meta is None and campanas_publicadas(cfg):
        alertas.append("no se pudo leer la inversión en Meta: queda la del último monitoreo")
    alertas += [f"planilla: {a}" for a in avisos_planilla]

    return {
        "slug": slug, "nombre": cfg["nombre"], "estado": st, "fecha": fecha.isoformat(),
        "evento": [f.isoformat() if isinstance(f, dt.date) else str(f) for f in cfg["fechas"]],
        "stats": stats, "inversion_total": inversion,
        "inversion_detalle": meta[1] if meta else None,
        "signups_por_dia": signups, "etapas_crm": bitrix["etapas_crm"],
        "composicion": {"estado_crm": dict(estado_crm), "tipo_bitrix": dict(tipo_bitrix),
                        "fuente": dict(fuente),
                        "asistentes_por_estado_crm": dict(Counter(
                            f["Estado CRM"] for f in filas if es_si(f["Asistió"])))},
        "bitrix": {k: bitrix[k] for k in ("prospectos", "negociaciones", "derivaciones",
                                          "prospectos_abiertos", "cierres")},
        "ritmo": ritmo, "alertas": alertas,
    }


def aplicar(slug, r):
    """Actualiza el dashboard.json con lo medido y devuelve los cambios (antes → después)."""
    ruta = CURSOS / "eventos" / slug / "dashboard.json"
    d = json.loads(ruta.read_text(encoding="utf-8"))
    cambios = []
    for k, v in r["stats"].items():
        if d["stats"].get(k) != v:
            cambios.append(f"{k}: {d['stats'].get(k)} → {v}")
        d["stats"][k] = v
    if r["inversion_total"] is not None:
        if d.get("inversion_total") != r["inversion_total"]:
            cambios.append(f"inversion_total: {d.get('inversion_total')} → {r['inversion_total']}")
        d["inversion_total"] = r["inversion_total"]
    for k in ("signups_por_dia", "etapas_crm"):
        if d.get(k) != r[k]:
            cambios.append(f"{k}: actualizado")
        d[k] = r[k]
    ruta.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cambios


def plata(n):
    return "$ " + f"{n:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def tarjeta(r, cfg):
    s = r["stats"]
    primera = min(_fecha(f) for f in cfg["fechas"])
    dias = (primera - _fecha(r["fecha"])).days
    cuando = (f"faltan {dias} días" if dias > 0 else "es hoy" if dias == 0
              else f"pasó hace {-dias} días")
    l = [f"{r['nombre']} · {cfg['tipo']} · {primera.strftime('%d/%m/%Y')} — {cuando} ({r['estado']})"]
    t = s["total"]
    pct = lambda n: f"{n / t:.0%}" if t else "—"
    rit = r["ritmo"]
    linea = f"Inscriptos    {t}"
    if rit:
        linea += f" · objetivo {rit['objetivo']} · {str(rit['por_dia']).replace('.', ',')} por día"
        if rit["necesario_por_dia"] is not None and rit["faltan_inscriptos"]:
            linea += (f" · hacen falta {str(rit['necesario_por_dia']).replace('.', ',')} por día "
                      f"en los {rit['faltan_dias']} que quedan")
    l.append(linea)
    l.append(f"Clientes      {s['clientes_si']} ({pct(s['clientes_si'])}) · no clientes {s['clientes_no']} ({pct(s['clientes_no'])})")
    if r["estado"] == "realizado":
        l.append(f"Asistieron    {s['asistentes']} ({pct(s['asistentes'])})")
    obj_d = (cfg.get("objetivos") or {}).get("derivacion_pct_min")
    l.append(f"Derivaciones  {s['derivaciones']} ({pct(s['derivaciones'])} de los inscriptos"
             + (f"; objetivo más del {obj_d}%" if obj_d else "") + f") · cierres {s['cierres']}"
             + f" · prospectos abiertos {s['prospectos_abiertos']}")
    if r["inversion_total"] is not None:
        cpl = (f" · {plata(r['inversion_total'] / s['meta_leads'])} por inscripto de Meta ({s['meta_leads']})"
               if s["meta_leads"] else "")
        l.append(f"Pauta Meta    {plata(r['inversion_total'])}{cpl}")
    l.append("Alertas       " + ("sin alertas" if not r["alertas"] else ""))
    l += [f"  · {a}" for a in r["alertas"]]
    return "\n".join(l)


# ------------------------------------------------------------------ comandos

def cmd_estado(args):
    fecha = args.fecha or hoy()
    res = {s: estado(c, fecha) for s, c in cargar_eventos().items()}
    if args.json:
        print(json.dumps({"fecha": fecha.isoformat(), "eventos": res,
                          "abiertos": [s for s, e in res.items() if e != "cerrado"]},
                         ensure_ascii=False, indent=2))
        return
    for s, e in res.items():
        print(f"  {e:20} {s}")


def cmd_medir(args):
    fecha = args.fecha or hoy()
    eventos = cargar_eventos()
    if args.slug not in eventos:
        sys.exit(f"{args.slug} no está en cursos/eventos.yaml")
    cfg = eventos[args.slug]
    if cfg.get("tipo") == "workshop":
        sys.exit(f"{args.slug} es un workshop (sin planilla): usar `medir-workshop`")
    if faltan := faltan_datos(cfg):
        sys.exit(f"{args.slug}: falta {', '.join(faltan)} en cursos/eventos.yaml (lo pasa Vent); no se mide")
    filas, avisos = leer_planilla(args.planilla)
    filas, n_prueba = sin_prueba(filas, cfg)
    if n_prueba:
        print(f"(se excluyeron {n_prueba} fila(s) de prueba marcadas en filas_prueba)")
    try:
        bitrix = json.loads(Path(args.bitrix).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        sys.exit(f"bitrix: el resumen no abre ({e})")
    if bitrix.get("source_id") != cfg["source_id"]:
        sys.exit(f"bitrix: el resumen es de {bitrix.get('source_id')}, no de {cfg['source_id']}")
    meta = None
    if args.meta and campanas_publicadas(cfg):
        meta = leer_meta(args.meta, campanas_publicadas(cfg))
    r = medir(args.slug, cfg, filas, avisos, bitrix, meta, fecha)
    r["filas_prueba_excluidas"] = n_prueba
    r["cambios"] = aplicar(args.slug, r)
    salida = CURSOS / "datos" / fecha.isoformat() / f"{args.slug}.json"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(tarjeta(r, cfg))
    print("\nCambios en el dashboard.json: " + ("; ".join(r["cambios"]) or "ninguno"))
    print(f"Resumen: {salida.relative_to(RAIZ)}")


def cmd_resumen(args):
    fecha = args.fecha or hoy()
    carpeta = CURSOS / "datos" / fecha.isoformat()
    abiertos = eventos_abiertos(fecha)
    medidos = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(carpeta.glob("*.json"))
               if p.stem != "parte"} if carpeta.exists() else {}
    eventos = cargar_eventos()
    sin_datos = {s: faltan_datos(eventos[s]) for s in abiertos
                 if s not in medidos and faltan_datos(eventos[s])}
    sin_medir = [s for s in abiertos if s not in medidos and s not in sin_datos]
    datos = {
        "eventos": {s: {"estado": r["estado"], "inscriptos": r["stats"]["total"],
                        "asistentes": r["stats"].get("asistentes", r["stats"].get("asistieron")),
                        "derivaciones": r["stats"]["derivaciones"], "cierres": r["stats"]["cierres"],
                        "inversion_total": r["inversion_total"], "ritmo": r["ritmo"]}
                    for s, r in medidos.items()},
        "alertas": [f"{r['nombre']}: {a}" for r in medidos.values() for a in r["alertas"]],
        "sin_medir": sin_medir,
        "sin_datos": sin_datos,
    }
    (carpeta / "parte.json").parent.mkdir(parents=True, exist_ok=True)
    (carpeta / "parte.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
                                        encoding="utf-8")
    print(f"datos para parte.py: {(carpeta / 'parte.json').relative_to(RAIZ)}")
    print("--- líneas para el resumen de cierre ---")
    for s, r in medidos.items():
        st = r["stats"]
        rit = r["ritmo"]
        if r.get("linea"):
            print(f"🎓 {r['nombre']}: {r['linea']}")
            for a in r["alertas"]:
                print(f"   ⚠️ {a}")
            continue
        extra = (f", {str(rit['por_dia']).replace('.', ',')}/día, faltan {rit['faltan_dias']} días"
                 if rit else f", {st['asistentes']} asistieron, {st['derivaciones']} derivados, "
                             f"{st['cierres']} cierre(s)")
        print(f"🎓 {r['nombre']}: {st['total']} inscriptos{extra}")
        for a in r["alertas"]:
            print(f"   ⚠️ {a}")
    for s in sin_medir:
        print(f"🎓 {s}: no se midió hoy")
    for s, faltan in sin_datos.items():
        print(f"🎓 {eventos[s]['nombre']}: {abiertos[s]}, sin medir: falta {', '.join(faltan)} (lo pasa Vent)")


# ------------------------------------------------------------------ workshops (agenda)

ESTADOS_PERSONA = ["Anotado", "Confirmó", "En espera", "Se bajó", "Asistió", "No vino"]


def leer_agenda(carpeta):
    """Los JSON que deja ArtifactData list con out_dir: workshops/<id>.json y personas/<id>.json."""
    carpeta = Path(carpeta)
    out = {}
    for col in ("workshops", "personas"):
        docs = {}
        for f in sorted((carpeta / col).glob("*.json")):
            try:
                docs[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError as e:
                sys.exit(f"agenda: {col}/{f.name} no abre como JSON ({e})")
        if col == "workshops" and not docs:
            sys.exit(f"agenda: no hay documentos en {carpeta / col} (¿se leyó la colección?)")
        out[col] = docs
    return out["workshops"], out["personas"]


def _dia_art(iso):
    """'2026-12-01T04:44:18.000Z' -> fecha en hora de Argentina."""
    try:
        return dt.datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(TZ).date()
    except ValueError:
        return None


def _entidades(ruta):
    try:
        crudo = json.loads(Path(ruta).read_text(encoding="utf-8"))
        ent = crudo["ad_entities"]
        return json.loads(ent) if isinstance(ent, str) else ent
    except (OSError, KeyError, json.JSONDecodeError) as e:
        sys.exit(f"meta: el crudo {ruta} no abre o no trae ad_entities ({e})")


def medir_workshop(slug, cfg, workshops, personas, meta_campana, meta_conjuntos, fecha, bitrix=None):
    st = estado(cfg, fecha)
    meta_cfg = cfg.get("meta") or {}

    clientes = [p for p in personas.values() if p.get("cliente") is True]
    a_confirmar = [p for p in personas.values() if p.get("cliente") is not True and p.get("aConfirmar")]
    no_clientes = [p for p in personas.values() if p.get("cliente") is not True and not p.get("aConfirmar")]
    # Vent, 09/12: quien «Se bajó» no cuenta como anotado. Se cuenta aparte (`se_bajaron`).
    bajas = [p for p in no_clientes if p.get("estado") == "Se bajó"]
    inscriptos = [p for p in no_clientes if p.get("estado") != "Se bajó"]

    def cuenta(lista, bajas_de):
        est = Counter(p.get("estado") or "(vacío)" for p in lista)
        return {
            "anotados": len(lista),
            "confirmaron": est.get("Confirmó", 0), "en_espera": est.get("En espera", 0),
            "se_bajaron": len(bajas_de), "asistieron": est.get("Asistió", 0),
            "no_vinieron": est.get("No vino", 0), "sin_confirmar": est.get("Anotado", 0),
            "derivados_agenda": sum(1 for p in lista if p.get("derivado")),
            # `existente` (agenda, desde el 01/12): ya estaba en Bitrix = reactivación
            "reactivaciones": sum(1 for p in lista if p.get("existente") is True),
            "nuevos": sum(1 for p in lista if p.get("existente") is False),
            "sin_dato_existente": sum(1 for p in lista if "existente" not in p),
            "en_bitrix_agenda": sum(1 for p in lista if p.get("bitrix")),
        }

    grupos = []
    ids_ws = set(workshops)
    for wid, w in sorted(workshops.items(), key=lambda kv: (kv[1].get("fecha") or "", kv[1].get("hora") or "")):
        de = [p for p in inscriptos if p.get("workshopId") == wid]
        bajas_g = [p for p in bajas if p.get("workshopId") == wid]
        grupos.append({"id": wid, "fecha": w.get("fecha"), "hora": w.get("hora") or None,
                       "cupo": w.get("cupo"), "estado": w.get("estado"), **cuenta(de, bajas_g)})
    sin_grupo = [p for p in inscriptos if not p.get("workshopId")]
    grupo_raro = [p for p in inscriptos if p.get("workshopId") and p.get("workshopId") not in ids_ws]

    total = cuenta(inscriptos, bajas)
    por_dia = Counter(d for p in inscriptos if (d := _dia_art(p.get("creado"))))
    signups, acum = [], 0
    for d in sorted(por_dia):
        acum += por_dia[d]
        signups.append({"fecha": d.isoformat(), "nuevos": por_dia[d], "acumulado": acum})

    # ---- Meta
    inversion, detalle, meta_leads, conjuntos_fuera = None, None, None, []
    if meta_campana:
        ents = {str(e["id"]): e for e in _entidades(meta_campana)}
        faltan = [c["id"] for c in meta_cfg.get("campanas", []) if str(c["id"]) not in ents]
        if faltan:
            sys.exit(f"meta: la respuesta no trae las campañas {faltan}: volver a pedir")
        inversion, meta_leads = 0.0, 0
        for c in meta_cfg.get("campanas", []):
            e = ents[str(c["id"])]
            if e["amount_spent"].get("unit") != "ARS":
                sys.exit(f"meta: la campaña {c['id']} viene en {e['amount_spent'].get('unit')}, no en ARS")
            inversion += float(e["amount_spent"]["value"])
            meta_leads += int(e.get("lead") or 0)
        inversion = round(inversion, 2)
    if meta_conjuntos:
        declarados = {str(c["id"]): c for c in meta_cfg.get("conjuntos", [])}
        detalle = []
        for e in _entidades(meta_conjuntos):
            fila = {"id": str(e["id"]), "nombre": e.get("name"),
                    # Meta no trae amount_spent en un conjunto que todavía no gastó: es 0, no un error.
                    "gasto": float((e.get("amount_spent") or {}).get("value") or 0), "leads": int(e.get("lead") or 0),
                    "estado": e.get("effective_status"),
                    "canal": declarados.get(str(e["id"]), {}).get("canal")}
            detalle.append(fila)
            if str(e["id"]) not in declarados:
                conjuntos_fuera.append(fila)

    origenes = Counter(p.get("origen") or "(vacío)" for p in inscriptos)
    form_agenda = sum(1 for p in personas.values() if p.get("origen") == "Meta · formulario")

    stats = {
        "total": len(inscriptos), "clientes": len(clientes),
        "clientes_sin_avisar": sum(1 for p in clientes if not p.get("avisado")),
        "a_confirmar": len(a_confirmar), "sin_grupo": len(sin_grupo),
        **{k: v for k, v in total.items() if k != "anotados"},
        "meta_leads": meta_leads,          # leads del formulario según Meta (todos, clientes incluidos)
        "derivaciones": None, "cierres": None,   # PENDIENTE: sin origen en Bitrix no se miden
    }
    if bitrix is not None:
        # Por origen: solo los cargados con el origen del workshop. Los que ya estaban en Bitrix
        # no cambian de origen (se les comenta la negociación): no se cuentan acá.
        stats.update({"derivaciones": bitrix["derivaciones"], "cierres": bitrix["cierres"],
                      "prospectos_abiertos": bitrix["prospectos_abiertos"],
                      "leads_prospecto": bitrix["prospectos"],
                      "leads_negociacion": bitrix["negociaciones"]})

    # ---- alertas: solo lo que se puede afirmar con lo leído
    alertas = []
    solo_conf = cfg.get("grupo_solo_confirmados")
    if sin_grupo and not solo_conf:
        alertas.append(f"{len(sin_grupo)} anotado(s) sin fecha de workshop asignada en la agenda")
    if solo_conf:
        # Regla de Joana (03/12): en un grupo solo entran los que confirmaron con Yamila.
        sin_conf = [p for p in inscriptos if p.get("workshopId") and p.get("estado") == "Anotado"]
        if sin_conf:
            alertas.append(f"{len(sin_conf)} en un grupo con estado «Anotado»: sin confirmación registrada "
                           "en la agenda")
    if grupo_raro:
        alertas.append(f"{len(grupo_raro)} anotado(s) con un workshopId que no está en `workshops`")
    for g in grupos:
        ocupan = g["anotados"]
        if g["cupo"] and ocupan > g["cupo"]:
            alertas.append(f"grupo del {g['fecha']}: {ocupan} anotados activos para un cupo de {g['cupo']}")
        if not g["hora"] and g["fecha"] and _fecha(g["fecha"]) >= fecha:
            alertas.append(f"grupo del {g['fecha']}: sin hora en la agenda")
        if g["fecha"] and _fecha(g["fecha"]) < fecha and (g["sin_confirmar"] + g["confirmaron"]):
            alertas.append(f"grupo del {g['fecha']}: pasó y {g['sin_confirmar'] + g['confirmaron']} "
                           "siguen sin «Asistió» / «No vino»")
    fechas_cfg = {str(f) for f in cfg["fechas"]}
    fechas_ag = {g["fecha"] for g in grupos}
    if fechas_cfg != fechas_ag:
        alertas.append("las fechas de la agenda no coinciden con el alta: agenda "
                       + ", ".join(sorted(fechas_ag)) + " · alta " + ", ".join(sorted(fechas_cfg)))
    if stats["clientes_sin_avisar"]:
        alertas.append(f"{stats['clientes_sin_avisar']} cliente(s) sin avisar de las capacitaciones para clientes")
    if a_confirmar:
        alertas.append(f"{len(a_confirmar)} pendiente(s) de confirmar si es cliente (no se cuentan como inscriptos)")
    if meta_leads is not None and meta_leads != form_agenda and cfg.get("leads_fuente") != "agenda":
        alertas.append(f"Meta cuenta {meta_leads} lead(s) del formulario y la agenda tiene {form_agenda} "
                       "con origen «Meta · formulario» (clientes incluidos)")
    if stats["sin_dato_existente"]:
        alertas.append(f"{stats['sin_dato_existente']} inscripto(s) sin «existente» en la agenda: "
                       "no se sabe si son datos nuevos o reactivaciones")
    if bitrix is not None:
        # Cruce agenda ↔ Bitrix: el número de prospecto que la agenda anota (`bitrixLead`) contra
        # los prospectos con el origen del workshop.
        en_bitrix = {str(i) for i in bitrix.get("ids_prospectos", [])}
        en_agenda = {str(p.get("bitrixLead")) for p in personas.values() if p.get("bitrixLead")}
        if en_agenda - en_bitrix:
            alertas.append("la agenda anota prospecto(s) que no tienen el origen del workshop en Bitrix: "
                           + ", ".join(sorted(en_agenda - en_bitrix)))
        if en_bitrix - en_agenda:
            alertas.append("prospecto(s) con el origen del workshop en Bitrix que la agenda no anota: "
                           + ", ".join(sorted(en_bitrix - en_agenda)))
    for c in conjuntos_fuera:
        alertas.append(f"la campaña tiene un conjunto que no está en el alta: «{c['nombre']}» ({c['id']}, "
                       f"{c['estado']}), {plata(c['gasto'])}; su gasto entra en la inversión de la campaña")
    if meta_campana is None and meta_cfg.get("campanas"):
        alertas.append("no se pudo leer la inversión en Meta: queda la del último monitoreo")
    if st == "realizado" and (fecha - max(_fecha(f) for f in cfg["fechas"])).days > DIAS_RECIEN_PASADO:
        alertas.append("pasó el último grupo hace más de 15 días y sigue sin cerrar: falta que Vent lo cierre")

    pend = [n for n, v in (("objetivos", cfg.get("objetivos")), ("apertura", cfg.get("apertura")),
                           ("origen en Bitrix", cfg.get("source_id")),
                           ("quién carga los anotados en Bitrix", cfg.get("carga_bitrix")),
                           ("anuncio a WhatsApp", meta_cfg.get("whatsapp"))) if not v]
    pend += [f"hora del {g['fecha']}" for g in grupos if not g["hora"]]

    linea = (f"{len(inscriptos)} inscripto(s) no clientes ({len(sin_grupo)} sin grupo, a definir), "
             f"{len(clientes)} cliente(s) aparte"
             + (f", Meta {plata(inversion)} y {meta_leads} lead(s) del formulario" if inversion is not None else ""))
    return {
        "slug": slug, "nombre": cfg["nombre"], "tipo": "workshop", "estado": st, "fecha": fecha.isoformat(),
        "evento": [str(f) for f in cfg["fechas"]],
        "stats": stats, "grupos": grupos, "por_origen": dict(origenes),
        "inversion_total": inversion, "inversion_detalle": detalle,
        "signups_por_dia": signups, "pendientes": pend, "ritmo": None,
        "etapas_crm": bitrix["etapas_crm"] if bitrix else None,
        "alertas": alertas, "linea": linea,
        "origen_crm": cfg.get("origen_crm"), "origen_source_id": cfg.get("source_id"),
    }


def aplicar_workshop(slug, r):
    ruta = CURSOS / "eventos" / slug / "dashboard.json"
    d = json.loads(ruta.read_text(encoding="utf-8"))
    cambios = []
    for k, v in r["stats"].items():
        if d["stats"].get(k) != v:
            cambios.append(f"{k}: {d['stats'].get(k)} → {v}")
        d["stats"][k] = v
    if r["inversion_total"] is not None:
        if d.get("inversion_total") != r["inversion_total"]:
            cambios.append(f"inversion_total: {d.get('inversion_total')} → {r['inversion_total']}")
        d["inversion_total"] = r["inversion_total"]
        d["inversion_detalle"] = r["inversion_detalle"]
    d["origen_crm"] = r.get("origen_crm")
    d["origen_source_id"] = r.get("origen_source_id")
    for k in ("grupos", "por_origen", "signups_por_dia", "pendientes", "etapas_crm"):
        if d.get(k) != r[k]:
            cambios.append(f"{k}: actualizado")
        d[k] = r[k]
    ruta.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return cambios


def tarjeta_workshop(r):
    s = r["stats"]
    l = [f"{r['nombre']} · workshop · {len(r['grupos'])} grupos ({r['estado']})",
         f"Inscriptos     {s['total']} no clientes · confirmaron {s['confirmaron']} · en espera {s['en_espera']}"
         f" · se bajaron {s['se_bajaron']} · sin fecha {s['sin_grupo']}",
         f"Nuevos/react.  nuevos {s['nuevos']} · reactivaciones {s['reactivaciones']} · sin dato {s['sin_dato_existente']}",
         f"Clientes       {s['clientes']} aparte (sin avisar {s['clientes_sin_avisar']}) · a confirmar {s['a_confirmar']}"]
    for g in r["grupos"]:
        l.append(f"  {g['fecha']} {g['hora'] or '[hora PENDIENTE]'} · cupo {g['cupo']} · anotados {g['anotados']}"
                 f" · confirmaron {g['confirmaron']} · asistieron {g['asistieron']} · no vinieron {g['no_vinieron']}"
                 f" · derivados (agenda) {g['derivados_agenda']}")
    if s["derivaciones"] is None:
        l.append("Derivaciones   PENDIENTE (sin origen en Bitrix) · cierres PENDIENTE"
                 f" · derivados según la agenda {s['derivados_agenda']}")
    else:
        l.append(f"Bitrix         con el origen: prospectos {s['leads_prospecto']} · negociaciones "
                 f"{s['leads_negociacion']} · derivaciones {s['derivaciones']} · cierres {s['cierres']}"
                 f" · derivados según la agenda {s['derivados_agenda']}")
    if r["inversion_total"] is not None:
        l.append(f"Pauta Meta     {plata(r['inversion_total'])} · {s['meta_leads']} lead(s) del formulario")
        for c in r["inversion_detalle"] or []:
            l.append(f"  {c['nombre']}: {plata(c['gasto'])} · {c['leads']} lead(s)")
    l.append("Pendiente      " + (", ".join(r["pendientes"]) or "nada"))
    l.append("Alertas        " + ("sin alertas" if not r["alertas"] else ""))
    l += [f"  · {a}" for a in r["alertas"]]
    return "\n".join(l)


def cmd_medir_workshop(args):
    fecha = args.fecha or hoy()
    eventos = cargar_eventos()
    if args.slug not in eventos:
        sys.exit(f"{args.slug} no está en cursos/eventos.yaml")
    cfg = eventos[args.slug]
    if cfg.get("tipo") != "workshop":
        sys.exit(f"{args.slug} no es un workshop: usar `medir`")
    workshops, personas = leer_agenda(args.agenda)
    bitrix = None
    if cfg.get("source_id"):
        if not args.bitrix:
            sys.exit(f"{args.slug} tiene origen en Bitrix ({cfg['source_id']}): pasar --bitrix")
        try:
            bitrix = json.loads(Path(args.bitrix).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            sys.exit(f"bitrix: el resumen no abre ({e})")
        if bitrix.get("source_id") != cfg["source_id"]:
            sys.exit(f"bitrix: el resumen es de {bitrix.get('source_id')}, no de {cfg['source_id']}")
    r = medir_workshop(args.slug, cfg, workshops, personas, args.meta, args.meta_conjuntos, fecha, bitrix)
    r["cambios"] = aplicar_workshop(args.slug, r)
    salida = CURSOS / "datos" / fecha.isoformat() / f"{args.slug}.json"
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps(r, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(tarjeta_workshop(r))
    print("\nCambios en el dashboard.json: " + ("; ".join(r["cambios"]) or "ninguno"))
    print(f"Resumen: {salida.relative_to(RAIZ)}")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("estado")
    e.add_argument("--fecha", type=dt.date.fromisoformat)
    e.add_argument("--json", action="store_true")
    m = sub.add_parser("medir")
    m.add_argument("slug")
    m.add_argument("--planilla", required=True, type=Path)
    m.add_argument("--bitrix", required=True, type=Path)
    m.add_argument("--meta", type=Path)
    m.add_argument("--fecha", type=dt.date.fromisoformat)
    w = sub.add_parser("medir-workshop")
    w.add_argument("slug")
    w.add_argument("--agenda", required=True, type=Path)
    w.add_argument("--meta", type=Path)
    w.add_argument("--meta-conjuntos", type=Path)
    w.add_argument("--bitrix", type=Path)
    w.add_argument("--fecha", type=dt.date.fromisoformat)
    r = sub.add_parser("resumen")
    r.add_argument("--fecha", type=dt.date.fromisoformat)
    a = p.parse_args()
    {"estado": cmd_estado, "medir": cmd_medir, "medir-workshop": cmd_medir_workshop,
     "resumen": cmd_resumen}[a.cmd](a)


if __name__ == "__main__":
    main()
