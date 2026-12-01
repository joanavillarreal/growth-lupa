# Pendientes

Cosas decididas con Joana que todavía no se pueden hacer porque dependen de algo que no existe.
Se revisa al empezar cada corrida que las toca. Cuando se hacen, se mueven a "Hechos" con la fecha.

## Abiertos

### Rendimiento por pilar y por formato (redes · semana) — espera a Conti
Decidido con Joana el 08/10/2026.

- **Cuándo se activa:** cuando Conti esté funcionando y publique su **Planificación aprobada**
  como artefacto, con cada pieza y su pilar, formato y objetivo.
- **Qué hacer:** en el análisis de los lunes (`redes_semana`), cruzar cada post publicado
  (Metricool, `redes/data/<semana>/boxer-*.json`) con su pieza de la Planificación **por fecha y
  texto**, y mostrar cómo rinde cada pilar y cada formato (orgánico separado de pago, "sin dato" ≠ 0).
  Los posts que no crucen con ninguna pieza se informan aparte: nunca se les asigna un pilar a ojo.
- **De dónde se lee:** del **artefacto** de Conti (`Artifact` con `action: read`), **nunca de su repo**.
- **Mientras tanto:** el "tema" de cada pieza en el bloque `datos-redes` del Panel de redes es la
  primera línea del caption (Metricool no clasifica temas). Cuando el cruce exista, el tema pasa a
  ser el pilar de la Planificación y se sube `formato` del bloque.

## Hechos

(nada todavía)

## Tablero del lead magnet Calculadora de fiado (01/12/2026) — esperando a Joana

Pedido de Joana que llegó por Turbo (30/11 y 01/12). Primera versión publicada el 01/12:
https://claude.ai/artifact/779bS3z1LbyxgviD6Ug12K (script `leadmagnet/tablero.py`, plantilla
`leadmagnet/panel/plantilla.html`; datos agregados en `leadmagnet/datos/`, crudos y panel armado fuera
del repo porque traen nombres). **Todavía no está en `agenda.yaml` ni en `paneles.yaml`.** Falta:
1. Que Joana apruebe el diseño (modo claro, estética del Monitor).
2. Que confirme el origen `Lead Magnet` (UC_CT8131) desde el 25/11 en `meta/config/campanas.json`
   (hoy sigue `a_confirmar`).
3. Con eso: sumarlo como panel mío y que se actualice en la corrida diaria.
[FALTA] los leads que ya existían en el CRM (quedan en el contacto, no crean prospecto): no se cuentan todavía.
