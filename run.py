#!/usr/bin/env python3
"""CLI del agente de growth.

  python3 run.py ingest              # trae Bitrix -> data/snapshots/
  python3 run.py report [--mes AAAA-MM]
  python3 run.py alerts
  python3 run.py dashboard
  python3 run.py daily               # ingest + dashboard + alertas (rutina diaria)
  python3 run.py gasto-meta rango | cargar <carpeta>   # preparación gasto_meta, sin escribir montos a mano
  python3 run.py origenes [--aplicar] # orígenes sin canal (Visita Presencial entra sola)
  python3 run.py canales gasto <resp.json> | armar | diff <publicado> <carpeta>   # panel Canales de adquisición
  python3 run.py inversion rango     # qué días faltan cargar en el SPA de inversión
  python3 run.py inversion cargar --meta meta.json [--dry-run]
"""
from __future__ import annotations
import argparse
import json
import sys
from datetime import date

from growth import anomalies, experiments, health, ingest, metrics
from growth.config import Config


def _mes_completo(etiqueta: str) -> tuple[str, str]:
    y, m = (int(x) for x in etiqueta.split("-"))
    inicio = date(y, m, 1)
    fin = date(y + (m == 12), (m % 12) + 1, 1)
    return inicio.isoformat(), (fin.toordinal() - 1 and date.fromordinal(fin.toordinal() - 1)).isoformat()


def cmd_ingest(args, cfg):
    destino = ingest.correr(cfg)
    datos = json.loads(destino.read_text(encoding="utf-8"))
    print(f"Snapshot {destino.name}: {len(datos['prospectos'])} prospectos, "
          f"{len(datos['negociaciones'])} negociaciones, {len(datos['gastos'])} registros de gasto.")


def cmd_report(args, cfg):
    snap = ingest.cargar_ultimo()
    desde, hasta = _mes_completo(args.mes) if args.mes else (
        snap["ventana"]["desde"], snap["ventana"]["hasta"])
    r = metrics.calcular(snap, cfg, desde, hasta)
    print(f"\nFUNNEL {desde} -> {hasta}  (USD)\n")
    cols = ["Canal", "Gasto", "Prosp", "Deriv", "Presup", "Cierres", "CPL", "CAC", "%Der", "%Pres", "%Conv"]
    print("{:<24}{:>9}{:>7}{:>7}{:>8}{:>9}{:>9}{:>10}{:>8}{:>8}{:>8}".format(*cols))
    filas = [r["general"]] + [r["canales"][c] for c in cfg.canales_activos if c in r["canales"]]
    filas += [v for k, v in r["canales"].items() if k not in cfg.canales_activos and v["prospectos"]]
    for f in filas:
        print("{:<24}{:>9}{:>7}{:>7}{:>8}{:>9}{:>9}{:>10}{:>8}{:>8}{:>8}".format(
            f["nombre"][:23], f"${f['gasto_usd']:,.0f}", f["prospectos"], f["derivados"],
            f["presupuestados"], f["cierres"],
            f"${f['cpl_usd']:.2f}" if f["cpl_usd"] else "—",
            f"${f['cac_usd']:,.0f}" if f["cac_usd"] else "—",
            f"{f['pct_derivacion']}%" if f["pct_derivacion"] is not None else "—",
            f"{f['pct_presupuestado']}%" if f["pct_presupuestado"] is not None else "—",
            f"{f['pct_conversion']}%" if f["pct_conversion"] is not None else "—"))
    g = r["general"]
    print(f"\nMRR cerrado: ${g['mrr_cerrado_usd']:,.0f}  |  presupuestado: ${g['mrr_presupuestado_usd']:,.0f}"
          f"  |  ticket: ${g['ticket_promedio_usd'] or 0:,.0f}")
    print(f"Velocidad: {g['dias_a_derivar_mediana']} días a derivar, "
          f"{g['dias_a_cerrar_mediana']} días de derivado a cierre (medianas)")
    s = health.revisar(snap, cfg, desde, hasta)
    print(f"Confiabilidad del dato: {s['confiabilidad'].upper()} ({s['alertas']} alertas)")


def cmd_alerts(args, cfg):
    snap = ingest.cargar_ultimo()
    hallazgos = anomalies.detectar(snap, cfg)
    if not hallazgos:
        print("Sin anomalías por encima de umbral.")
        return
    for h in hallazgos:
        print(f"[{h['severidad'].upper():>5}] {h['titulo']} — {h['ambito']}: "
              f"{h['valor_previo']} → {h['valor_actual']} ({h['variacion']}) | {h['ventana']}")


def cmd_alarma(args, cfg):
    """La alarma diaria. Sin novedades no imprime mensaje: no se manda nada."""
    from growth import alerts, slack
    snap = ingest.cargar_ultimo()
    msj = slack.mensaje_diario(alerts.diarias(snap, cfg), snap["ventana"]["hasta"])
    print(msj if msj else "Sin novedades: la alarma diaria no manda mensaje.")


def cmd_semanal(args, cfg):
    """El informe semanal. Se manda siempre."""
    from growth import alerts, slack
    snap = ingest.cargar_ultimo()
    informe = alerts.informe_semanal(snap, cfg)
    print(slack.mensaje_semanal(informe, cfg, args.url or ""))


def cmd_contexto_experimento(args, cfg):
    """Números reales del canal para cargar un experimento nuevo."""
    snap = ingest.cargar_ultimo()
    c = experiments.contexto(snap, cfg, args.canal, args.dias)
    nombres = {"generados": "Leads generados", "gasto": "Gasto USD", "cpl": "CPL USD",
               "pct_derivacion": "% derivación (camada)", "costo_por_derivado": "Costo por derivado USD",
               "pct_no_calificacion": "% no calificación", "presupuestados": "Presupuestados (camada)"}
    print(f"Canal {args.canal} · últimos {args.dias} días {c['tramo'][0]} a {c['tramo'][1]} "
          f"(contra {c['tramo_previo'][0]} a {c['tramo_previo'][1]})")
    for k, nombre in nombres.items():
        print(f"  {nombre:<28}{str(c['actual'].get(k)):>10}{str(c['previo'].get(k)):>10}")
    print(f"Ritmo: {c['leads_por_semana']} leads por semana")
    print(f"Experimentos corriendo en el canal: {', '.join(c['corriendo_en_el_canal']) or 'ninguno'}")
    print(f"Próximo id: {c['siguiente_id']}")


def cmd_dashboard(args, cfg):
    from growth.dashboard import construir
    salida = construir(cfg)
    print(f"Dashboard generado: {salida}")


def cmd_gasto_meta(args, cfg):
    """Preparación gasto_meta: de respuestas de Meta guardadas tal cual a meta_spend/meta_adsets."""
    import sys
    from growth import gasto_meta
    if args.accion == "rango":
        print(json.dumps(gasto_meta.rango(), ensure_ascii=False, indent=1))
        return
    try:
        print(gasto_meta.cargar(args.carpeta))
    except gasto_meta.NoCuadra as e:
        print(f"NO CUADRA — no se escribió nada: {e}")
        sys.exit(1)


def cmd_origenes(args, cfg):
    """Orígenes sin canal: los de prefijo automático se suman solos; el resto, a Joana."""
    from growth import origenes_nuevos
    r = origenes_nuevos.detectar(ingest.cargar_ultimo(), cfg)
    for a in r["automaticos"]:
        print(f"AUTOMATICO: {a['nombre']} ({a['id']}) -> {a['canal']}"
              + ("" if args.aplicar else " [sin --aplicar: no se escribió]"))
    if r["automaticos"] and args.aplicar:
        origenes_nuevos.aplicar(r["automaticos"])
    for a in r["a_decidir"]:
        print(f"A DECIDIR: {a['nombre']} ({a['id']}), {a['prospectos']} prospectos")
    if not (r["automaticos"] or r["a_decidir"]):
        print("Todos los orígenes de Bitrix tienen canal.")
    print(json.dumps(r, ensure_ascii=False))


def cmd_inversion(args, cfg):
    """Carga del gasto de Meta y Google al SPA 1052 (rutina de lunes y jueves)."""
    from growth import inversion
    if args.accion == "rango":
        print(json.dumps(inversion.rango(cfg), ensure_ascii=False, indent=1))
    else:
        print(inversion.cargar(cfg, args.meta, args.desde, args.hasta, args.dry_run))


def cmd_daily(args, cfg):
    cmd_ingest(args, cfg)
    cmd_dashboard(args, cfg)
    print()
    cmd_alerts(args, cfg)


def cmd_canales(args, cfg):
    """Panel "Canales de adquisición" (procedimientos/canales.md)."""
    from growth import canales
    try:
        if args.accion == "gasto":
            print(canales.cargar_gasto(args.archivo))
        elif args.accion == "apper":
            print(canales.cargar_apper(args.archivo, args.carpeta, *args.mas))
        elif args.accion == "armar":
            r = canales.armar(cfg)
            print(json.dumps({"estado": r["estado"], "otros": r["otros"], "filas": len(r["filas"])},
                             ensure_ascii=False, indent=1))
        else:
            print(json.dumps(canales.diff(args.archivo, args.carpeta), ensure_ascii=False))
    except canales.NoCuadra as e:
        sys.exit(f"NO CUADRA: {e}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ingest")
    r = sub.add_parser("report"); r.add_argument("--mes", help="AAAA-MM")
    sub.add_parser("alerts")
    sub.add_parser("alarma")
    w = sub.add_parser("semanal"); w.add_argument("--url", help="link al dashboard")
    sub.add_parser("dashboard")
    x = sub.add_parser("contexto-experimento")
    x.add_argument("--canal", required=True, help="clave de canal: meta, google, redes_sociales, general...")
    x.add_argument("--dias", type=int, default=28)
    sub.add_parser("daily")
    gm = sub.add_parser("gasto-meta"); gm.add_argument("accion", choices=["rango", "cargar"])
    gm.add_argument("carpeta", nargs="?")
    o = sub.add_parser("origenes"); o.add_argument("--aplicar", action="store_true")
    i = sub.add_parser("inversion"); i.add_argument("accion", choices=["rango", "cargar"])
    i.add_argument("--meta", help="JSON con la respuesta de ads_get_ad_entities")
    i.add_argument("--desde"); i.add_argument("--hasta"); i.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("canales"); c.add_argument("accion", choices=["gasto", "apper", "armar", "diff"])
    c.add_argument("archivo", nargs="?"); c.add_argument("carpeta", nargs="?")
    c.add_argument("mas", nargs="*", help="apper: sdr y ventas")
    args = ap.parse_args()
    cfg = Config()
    {"ingest": cmd_ingest, "report": cmd_report, "alerts": cmd_alerts,
     "dashboard": cmd_dashboard, "daily": cmd_daily,
     "alarma": cmd_alarma, "semanal": cmd_semanal,
     "contexto-experimento": cmd_contexto_experimento,
     "inversion": cmd_inversion, "origenes": cmd_origenes, "canales": cmd_canales, "gasto-meta": cmd_gasto_meta}[args.cmd](args, cfg)


if __name__ == "__main__":
    main()
