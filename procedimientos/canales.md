# Análisis `canales` — panel "Canales de adquisición" (todos los días, después de `funnel` y `meta`)

Pedido de Joana, 28/12/2026: «que tomes este panel bajo tu poder, y que puedas mostrar las métricas
en general y también canal por canal». Link: https://claude.ai/artifact/P6vF98zsbo4g6XD8QRHkJG
(slug `b2fc94ff-ae8c-4a90-b629-30bbe171c415`). El panel es de otra cuenta: Joana y yo lo editamos.

**No se republica un HTML.** Es un panel hecho desde un tipo: la página y los datos viven en su
base. Cada día se escriben **solo los datos que cambiaron**; la página (`dashboard/canales.html`,
documento `files/index.html`) se toca solo si Joana pide un cambio. Nunca publicar archivos ahí,
ni escribir en `dash/settings` ni `dash/certification`.

- `config/canales_panel.yaml`: qué orígenes y qué pauta van a cada canal. Lo cambia Joana.
- `data/canales/registros/<canal>`: un documento por canal con todos sus meses desde abril de 2026.
- `data/canales/estado/<crm|meta|google|apper>`: hasta qué día llega cada fuente (se ve arriba del panel).
- `data/canales/catalogo`: nombre, link y si la inversión está `medida`, `parcial` o `sin_dato`.
- `data/canales/muestra`: los números de ejemplo que traía. La página ya no los usa; no se tocan.
- `dashboard/canales_original_2026-12-21.html`: la página como estaba antes de tomarla.

## Pasos

1. **Gasto de Meta por conjunto y mes.** Una llamada a `ads_get_ad_entities`:
   `ad_account_id: "725901852075382"`, `level: "adset"`, `time_increment: "monthly"`,
   `fields: ["id","name","campaign_id","campaign_name","amount_spent"]`,
   `filtering: [{"field":"amount_spent","operator":"GREATER_THAN","value":["0"]}]`, `limit: 1000`,
   `include_additional_context: false`, `time_range` = desde el **día 1 del mes anterior** hasta
   **ayer**. Guardar la respuesta EXACTA (regla 9) en `meta/datos/meta-ads/canales/<hoy>.json`.
2. `python3 run.py canales gasto meta/datos/meta-ads/canales/<hoy>.json` — corta con `NO CUADRA` si
   un mes no da el total de la cuenta (±1%) y no escribe nada.
   **Gasto de Agente Apper**, de su panel Apper Maps (slug `1e15bc9e-7234-4a17-a7e9-15020eb1dd28`,
   solo lectura): `db_list` con `as_file: true` y `limit: 1000` de `corridas`, `negocios`, `sdr` y
   `ventas` (si viene `nextCursor`, pedir lo que falta y juntar; una colección vacía no deja archivo
   y se omite), y `python3 run.py canales apper <corridas> <negocios> <sdr> [ventas]`. Guarda en
   `data/apper_gasto.json` solo totales por mes y zona: **esos archivos tienen teléfonos de negocios
   y nunca entran al repo**. Si no se puede leer, queda el último gasto con su fecha (se ve arriba
   del panel como "Apper dd/mm"), se anota en el parte y se avisa al DM de fallas.
3. `python3 run.py canales armar` — arma `data/canales.json` con la foto del CRM de hoy (la de
   `run.py ingest`). Corta con `NO CUADRA` si los canales no suman lo mismo que el funnel.
   En `otros` lista los orígenes sin canal: si aparece uno nuevo, queda en el parte para que decida Joana.
4. Leer lo publicado con `db_list` (`as_file: true`) de `data/canales/registros` y de
   `data/canales/estado`, y juntar los dos archivos en uno del scratchpad (`cat a b > pub.jsonl`).
   Las herramientas son las `db_*` de los artefactos (ToolSearch `db_write_files`); si la sesión no
   las trae, `ArtifactData` hace lo mismo. Si no está ninguna, el análisis es fallido.
5. `python3 run.py canales diff <scratchpad>/pub.jsonl .tmp_canales` — imprime la lista `files`. Si
   es `[]`, no hay nada que escribir. Si no, pasarla tal cual a `db_write_files`. Si rechaza por
   versión, alguien escribió en el medio: repetir desde el paso 4.
6. Repetir 4 y 5: el segundo `diff` tiene que dar `[]`. Esa es la verificación.
7. `python3 parte.py canales ok --resumen "..." --datos <json>` con `estado`, `otros` y cuántos
   documentos se escribieron. Commit de `data/canales.json`, `data/apper_gasto.json`, `data/meta_conjuntos_mes.json`,
   `meta/datos/meta-ads/canales/<hoy>.json` y `partes/`; push a `main`. Sin aviso en Slack.

## Lo que hay que saber al leerlo

- **Derivados: igual que el Monitor** (Joana, 28/12/2026): por fecha de derivación, y al lado cuántos
  son de leads generados en el período. Eso último se cuenta desde el prospecto (creado y convertido
  en el período), no por `LEAD_ID`: desde el 30/11/2026 las negociaciones de venta nuevas no
  guardan el vínculo (54 de 54 al 28/12; la última que lo trajo es del 26/11). Las 54 sí tienen su
  prospecto de 2026 convertido, con el mismo contacto: falta solo `LEAD_ID`. Aparte hay 342 en el
  embudo «Aliados Boxer» (21/12), que no son ventas y no llevan prospecto.
- **Win rate no coincide con el Monitor**: acá es cerrados / presupuestados (la definición que traía
  el panel); en el Monitor, cerrados / generados.
- **Cada tarjeta muestra abiertas dos listas** (Joana, 29/12/2026): de qué campañas de Meta sale la
  inversión y de qué orígenes de Bitrix vienen los generados (`origenes` de cada mes; `armar` falla
  si no suman los generados del canal).
- **Toda campaña de Awareness suma en Redes Sociales**, también las de Boxer Taller; "Provincias
  Visitadas" es Meta Ads (Joana, 29/12/2026). En el Monitor, Awareness Boxer Taller no cambió.
- **El gasto de Agente Apper sale de su panel** (Joana, 29/12/2026) con la misma cuenta: búsqueda en
  Maps e Instagram + WhatsApp que ya salieron a US$ 0,06 (estimado). El Monitor no lo tiene: el
  total de acá es el del Monitor más Apper. Si su panel cambia el precio o las esperas, actualizar
  `APPER_PRECIO_MSG` y `APPER_ESPERAS` en `growth/canales.py`.
- **Agente Apper es un canal aparte** y las tarjetas no llevan gráfico por mes (Joana, 29/12/2026).
- **Google Ads + SEO + GEO es un solo canal** (Joana, 28/12/2026): entran todos los orígenes GA más
  Web Boxer y Blog - Newsletter. No separar por UTM ni volver a proponerlo. Su CPL reparte la pauta
  de Google entre todos esos leads.
- "Visitas presenciales - Lu" y "- Santi" van a Viajes Comerciales (Joana, 28/12/2026).
- **Meta Ads da menos que en el Monitor**: acá la pauta de webinars, lead magnets, redes y viajes va
  a esos canales (regla de Joana: cada campaña es costo del canal al que le trae leads). El total es
  el mismo (más Apper) y cada tarjeta lista qué campañas suman. Una campaña nueva de un canal que no sea Meta Ads
  se reconoce por el texto de su nombre en `gasto_meta` de `config/canales_panel.yaml`: revisarlo.
- La inversión es **solo pauta**. Embajadores, ferias y viajantes dicen «Sin dato», nunca US$ 0.
- Google Ads sale del SPA 1052: si la carga de inversión está atrasada, el panel también.

## Para cambiar la página

**Siempre claro** (Joana, 29/12/2026): en `dash/look`, los colores de `dark` son los mismos que los
de `light`, para que no se vea negro si la computadora está en modo oscuro. Si se cambia un color,
cambiarlo en los dos.

Leer `files/index.html` con `db_get` (puede haberlo tocado otra persona), partir de esa versión y
escribirla con `ifVersion`. El texto fijo va en el HTML y los scripts solo escriben dentro de los
elementos con `data-draw`. Probarla antes con Playwright, a ~1240 y ~400 px. Guardar la copia en
`dashboard/canales.html`.
