# Análisis `cursos` — monitoreo de cursos y webinars (todos los días, si hay eventos abiertos)

Lo hacía Vent hasta el 05/11/2026 (skill `boxer-evento-monitoreo`, copiada a
`.claude/skills/`). Desde ese día lo hace Lupa, en la misma corrida que el resto. **Solo
medición:** no se escribe en Bitrix, ni en la planilla, ni en n8n, ni en Hyperflow, y nunca se
manda un mensaje a un inscripto.

`que_toca_hoy.py` lo pone en `pendientes` solo si `cursos/eventos.yaml` tiene algún evento
**por abrir**, **con inscripción abierta** o **realizado sin cerrar** (la lista viene en
`eventos_abiertos` del JSON). Si no hay ninguno, va a `no_tocan` y Cursos en Vivo **no se
republica**.

Antes de alertar, leer `memoria/cursos.md`. Las definiciones (métricas, planilla, orígenes,
registro histórico) están en `cursos/datos.md`.

## Pasos

Para cada evento de `eventos_abiertos`, con `C=cursos/datos/crudos/<hoy>`:

Un evento dado de alta sin `planilla` o sin `source_id` (Vent todavía no los pasó) **no se
mide**: se saltean los pasos 1 a 4 para él, no es un error ni hace fallar el análisis, y el
`resumen` lo lista como "falta planilla, source_id (lo pasa Vent)". Su tarjeta en el panel queda
en cero. Si ya pasó la apertura y sigue sin planilla, anotarlo en el parte.

1. **Planilla** (conector de Google Sheets): `get_values` con `spreadsheetId` = `planilla` del
   evento y `range` = `Inscriptos!A1:Q500`. Guardar la respuesta **tal cual** (regla 9) en
   `$C/<slug>-planilla.json`. Ese archivo tiene nombres, teléfonos y emails: está en
   `.gitignore` y no se commitea nunca. Si el evento está por abrir y la planilla todavía no
   tiene filas, se mide igual (todo en cero).
2. **Bitrix** (webhook): `python3 cursos/scripts/bitrix.py origen <source_id> --json
   $C/<slug>-bitrix.json`. Nunca se imprime la URL del webhook.
3. **Meta**, si el evento tiene `meta.campanas` publicadas (las marcadas `borrador: true` no
   se piden: todavía no existen en vivo, no tienen gasto y la inversión queda `null`): una sola llamada a `ads_get_ad_entities` para
   todas las campañas de los eventos abiertos (`level: campaign`, `object_ids`, `fields: [id,
   name, amount_spent]`, `date_preset: maximum`, cuenta `725901852075382`). Guardarla tal cual en
   `$C/meta.json`. Solo campañas dedicadas al evento: nunca «JY | Cursos y Webinars» ni otras
   generales.
4. `python3 cursos/monitoreo.py medir <slug> --planilla $C/<slug>-planilla.json --bitrix
   $C/<slug>-bitrix.json [--meta $C/meta.json]`. Valida los crudos (si no abren o falta una
   campaña, corta con el error: se vuelve a pedir una vez y, si sigue, ese evento no se mide),
   saca las filas de prueba que Vent marcó en `filas_prueba` del evento (nombre y apellido),
   actualiza `cursos/eventos/<slug>/dashboard.json`, deja el resumen sin datos personales en
   `cursos/datos/<hoy>/<slug>.json` e imprime la tarjeta con ritmo y alertas.
5. Con todos medidos: `python3 cursos/monitoreo.py resumen` → `cursos/datos/<hoy>/parte.json`
   y las líneas 🎓, que quedan en el parte (no van a Slack).
6. `python3 cursos/panel/build.py`. Leer Cursos en Vivo (`Artifact` read de
   https://claude.ai/artifact/7Vh4FWB6jmE8asFYec5w6A, regla 7) y republicar
   `cursos/panel/dist/index.html` en ese mismo link. Antes, comparar lo publicado con lo que se
   va a publicar (el bloque `const DATA = [...]`): si un número publicado no coincide con el
   dashboard.json de ayer, alguien más publicó; decirlo en el parte.
7. `python3 parte.py cursos ok --resumen "..." --herramientas ... --datos
   cursos/datos/<hoy>/parte.json`. Commit de `cursos/eventos/`, `cursos/datos/<hoy>/` (sin
   los crudos de planilla), `cursos/panel/dist/` y `partes/`; push a `main`.
8. **Sin aviso en Slack** (Joana, 06/12/2026: ya no hay resumen de cierre). Las líneas 🎓
   (inscriptos, ritmo y alertas de cada evento) quedan en el parte y en Cursos en Vivo. Solo si
   algo falla va al DM de fallas (`procedimientos/corrida.md`, paso 4).

## Workshops (tipo `workshop`, desde el 01/12/2026)

Un workshop **no tiene planilla ni n8n**: el registro es la «Agenda de workshops», un artefacto
con base de datos compartida (`registro.url` en `cursos/eventos.yaml`) que cargan a mano Joana,
Yamila y Vent. **Solo lectura**: nunca se escribe en ella. Reemplaza los pasos 1, 2 y 4:

1. `ArtifactData` `action: list` de `workshops` y de `personas` (url del registro,
   `query.limit: 1000`, `out_dir: $C/agenda-<slug>`). Los archivos tienen nombres y WhatsApp:
   quedan en `cursos/datos/crudos/` (en `.gitignore`).
2. Meta: la campaña (`level: campaign`, `fields: [id, name, amount_spent, effective_status,
   start_time, lead]`) en `$C/meta-<slug>-campana.json` y sus conjuntos (`level: adset`,
   filtro `campaign.id`, `fields: [id, name, campaign_id, amount_spent, effective_status, lead]`)
   en `$C/meta-<slug>-conjuntos.json`, tal cual (regla 9).
3. Si tiene `source_id`: `python3 cursos/scripts/bitrix.py origen <source_id> --json
   $C/<slug>-bitrix.json`, como en los webinars.
4. `python3 cursos/monitoreo.py medir-workshop <slug> --agenda $C/agenda-<slug> --meta
   $C/meta-<slug>-campana.json --meta-conjuntos $C/meta-<slug>-conjuntos.json
   [--bitrix $C/<slug>-bitrix.json]`.

Se mide por grupo (cada documento de `workshops` es una fecha) y acumulado. Inscriptos = no
clientes (`cliente` distinto de true y sin `aConfirmar`); los clientes y los «a confirmar» se
cuentan aparte. Mientras no exista el origen en Bitrix (`source_id: null`), **derivaciones y
cierres van `null` (PENDIENTE)**: no se estiman. Con origen, se cuentan por origen; como no hay
n8n, los anotados se cargan a mano y el origen puede dar 0 aunque haya anotados (no es «no hubo
anotados»). Los que ya estaban en Bitrix no cambian de origen (se comenta su negociación) y no
entran en ese conteo. Desde el 04/12 los datos nuevos no clientes los carga Vent en Bitrix cuando
Joana lo pide, y la agenda anota el número en `bitrixLead`. El script cruza esos números con los
prospectos del origen y avisa si alguno está de un lado y no del otro. Desde el 09/12 (Vent) quien está en
«Se bajó» no cuenta como inscripto ni como anotado de su grupo: va en `se_bajaron`. «Derivados» de la agenda se muestra aparte,
aclarado como marcado a mano. Los que llegan por el anuncio a WhatsApp no figuran en los leads
del formulario de Meta: solo en la agenda (origen «Meta · WhatsApp»). Si falta `ArtifactData`
o la lectura falla, el workshop no se mide y queda como estaba (como una planilla que no abre).

## Conectores que necesita la rutina

Google Sheets (para `get_values`) y Meta Ads (`ads_get_ad_entities`), más Slack que ya usa toda
corrida. Al 05/11/2026 la rutina "Lupa · corrida diaria" (`trig_01McumqJBeuquCkoSywDC1YB`) tenía
Metricool, Meta y Slack; Joana le agregó Google Sheets ese mismo día (verificado en la rutina).
Si algún día falta, `cursos` sale fallido por regla 2 y el panel no se republica.
Bitrix no necesita conector: va por `BITRIX_WEBHOOK_URL`, que el entorno ya tiene.

La rutina vieja de Vent ("Boxer — Monitoreo de cursos y webinars (diario)",
`trig_01DWNjf8w2AT4kAjhcw7TqSS`, 9:20) publicaba en el mismo link: el 05/11/2026 ya estaba
desactivada. Si alguien la vuelve a prender, se pisan el panel: avisarlo en el resumen.

## Si algo falla

- **Una fuente no se pudo leer** para un evento (Sheets, Bitrix o Meta): ese evento no se mide
  y su dashboard.json queda como estaba. Si es Meta, se puede medir con `--meta` omitido: la
  inversión queda la del último monitoreo y el script lo pone como alerta. Si ningún evento se
  pudo medir: `parte.py cursos fallido --error "<error real>"` y **no se republica**.
- **Falta `get_values` o `ads_get_ad_entities`** después de 3 búsquedas (regla 2): fallido,
  con los nombres que sí cargaron.
- Nunca se completan números a mano ni se usan los de ayer como si fueran de hoy.

## Qué alerta el script (y nada más)

Del circuito: teléfonos inválidos, «Mensaje Enviado» = No enviado, filas sin «Estado CRM»,
valores de «Estado CRM» fuera de la lista, «Dice ser cliente — no está en el CRM» (una vez
realizado), filas sin «¿Cliente Boxer?», prospectos con el origen en Bitrix que no están en la
planilla, encabezados distintos a la plantilla madre.
Del resultado: ritmo bajo (menos de la mitad del objetivo faltando 3 días o menos), más del 60%
de clientes, asistencia sin cargar después del evento, evento realizado hace más de 15 días sin
cerrar, inversión de Meta que no se pudo leer.

El ritmo se informa siempre en un evento abierto: "van 9, a 2,2 por día; hacen falta 2,3 por
día en los 14 que quedan". La inscripción se acelera fuerte sobre la fecha (en el Curso IA el
día de la primera clase entraron 16 de 91): un evento por la mitad a tres días no está perdido.
