# Análisis `lead_magnet` — tablero de la Calculadora de fiado (todos los días, después de `meta`)

Pedido de Joana (llegó por Turbo el 30/11 y el 01/12/2026). Diseño aprobado y origen confirmado
el 03/12/2026. **Solo medición:** Bitrix por webhook, solo lectura; no se escribe nada en ningún
lado. Campaña eventual con origen propio: **no entra en el CPL del núcleo de Gestión**.

- Campaña: `JY | Lead Magnet Calculadora Fiado (AGENTE META)` (id 120255364860950427), 4 anuncios
  `CalcFiado-*`. Objetivo de la roca: **50 leads del formulario de Meta** (no prospectos).
- CRM: prospectos con origen `Lead Magnet` (`UC_CT8131`) **creados desde el 25/11/2026** (los 2
  anteriores, de mayo y agosto, son de otro lead magnet).
- Secuencia de WhatsApp: el paso de cada prospecto sale de su **último comentario `[Lead magnet]`**
  (los escribe n8n). «Ya es cliente» también se toma de la marca en el título del prospecto.
- **Los clientes no cuentan** (Joana, 21/12/2026, vía Turbo): el avance hacia los 50 es sobre
  **leads válidos** = leads de Meta − clientes, y el panel muestra aparte «N clientes descargaron
  la calculadora». Cliente = prospecto con «[Dice que ya es cliente]» en el título, «¿Ya es
  cliente de Boxer?: si» en COMMENTS o el paso «ya es cliente» de la secuencia, más los clientes
  que no se cargaron en Bitrix (`leadmagnet/ajustes.json`, `clientes_sin_prospecto`). La tabla de
  prospectos y el embudo muestran solo válidos.
- Válidos que ya estaban en el CRM no crean prospecto nuevo: se suman a mano en
  `leadmagnet/ajustes.json` (`validos_en_contacto`: contacto, prospecto viejo y fecha). Su
  secuencia se lee en el contacto y la etapa en el prospecto viejo. Esos ajustes llegan por Turbo.
- Si «leads válidos» (Meta) es mayor que «válidos en el CRM», faltan prospectos en Bitrix (por
  ejemplo, n8n caído desde el 16/12/2026): el panel lo dice en el título.
- Panel (Joana, 21/12/2026): solo grilla, costos y lista; sin embudo. La lista tiene el select
  «Estado SDR» (Derivado · Llamada 1 · Llamada 2 · Llamada 3 · Inactivo), guardado en la base
  compartida del artefacto.
- Llamados: actividades «Llamar: …» (secuencia) y «Volver a intentar por llamado» (a mano)
  completadas.

## Pasos

1. Correr **después de `meta`**: el script no llama a Meta, suma `anuncio-diario.json` de todas
   las guardias (`meta/datos/meta-ads/guardia/*/mcp/`), y la de hoy trae hasta ayer. Si `meta`
   falló hoy, el tablero se arma igual con la última guardia y el pie dice hasta qué día llega Meta.
2. `python3 leadmagnet/tablero.py`. Valida que la suma diaria cuadre con `campana-total.json` de
   la última guardia (mientras la campaña tenga ≤14 días); si no cuadra corta con «NO CUADRA» y
   el análisis es fallido (regla 9). Escribe `leadmagnet/datos/<hoy>.json` (sin datos
   personales), `leadmagnet/crudos/<hoy>.json` y `leadmagnet/panel/index.html` (estos dos traen
   nombres: están en `.gitignore`).
3. Leer el panel (`Artifact` read de https://claude.ai/artifact/779bS3z1LbyxgviD6Ug12K, regla 7) y
   republicar `leadmagnet/panel/index.html` en ese mismo link.
   **Al republicar NO pasar `capabilities` ni `contract`:** el panel declara `db` (contrato
   0.2.111) y omitirlos conserva lo guardado. La colección `estado_sdr` de la base del artefacto
   (un documento por fila, id `p-<prospecto>` o `c-<contacto>`, campo `estado`) es el «Estado SDR»
   que eligen Yamila y Joana (Joana, 21/12/2026): no la leo para medir, no la escribo y no se pierde
   al republicar. No va a Bitrix.
4. `python3 parte.py lead_magnet ok --resumen "..." --datos leadmagnet/datos/<hoy>.json`.
   Commit de `leadmagnet/datos/` y `partes/`; push a `main`.
5. **Sin aviso en Slack** (Joana, 06/12/2026: ya no hay resumen de cierre). Solo si algo falla
   va al DM de fallas (`procedimientos/corrida.md`, paso 4).

Si aparece un comentario `[Lead magnet]` que el script no reconoce, el prospecto sale con el paso
«Otro»: revisar el texto y sumar el patrón en `PASOS` de `leadmagnet/tablero.py`.

[FALTA] Los leads que ya estaban en el CRM no crean prospecto (sus pasos quedan en el contacto):
todavía no se cuentan.
