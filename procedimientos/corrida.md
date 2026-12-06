# La corrida de Lupa, de punta a punta

Esto es lo que hace la rutina diaria (7:50, hora de Argentina). La rutina solo dice "leé
`procedimientos/corrida.md` y hacelo": todo lo demás vive en el repo.

## 0. Arranque

- El hook de arranque ya verificó Python y las variables de entorno, y dejó el repo idéntico a
  `origin/main` (`git checkout -B main origin/main`). Si había cambios sin guardar no tocó nada;
  si `main` local tenía commits sin subir (con historia común), los pusheó antes y, si el push
  no entró, no tocó nada. Un `main` sin historia común con origin se reemplaza.
  Leer lo que imprimió: si dice ERROR o AVISO, o si la línea `ARRANQUE:` (también en
  `.git/lupa-arranque`) no dice `= origin/main`, eso es una falla y va al DM de fallas (paso 4).
- Si no existe `/home/user/growth-lupa/que_toca_hoy.py`, la rutina no tiene el repo como fuente:
  mandar una sola línea al DM D0BRVS7A4A3 diciéndolo y terminar. No intentar clonarlo.
- Leer `paneles.yaml` → `modo`. En `oficial` (desde el 09/10/2026), a Slack van solo dos cosas
  (Joana, 06/12/2026): la tabla de la inversión a #adqui-notificaciones-canales (`C0C2XKTLT9N`)
  y las fallas al DM `slack_fallas` (D0BRVS7A4A3), sin "[ensayo]". Nada más: ni la alarma del
  funnel, ni redes, ni limpieza, ni Meta, ni resumen de cierre. En `ensayo`, lo que se mande va
  al DM D0BRVS7A4A3 con "[ensayo]" adelante.

## 1. Qué toca

`python3 que_toca_hoy.py --json`. Hacer exactamente lo que devuelve, en este orden:
`preparaciones`, después `pendientes` en el orden de la lista. Lo que esté en `ya_hechos` no se
repite; lo que esté en `agotados` o `preparaciones_agotadas` no se intenta y va al DM de fallas (paso 4).

## 2. Verificar herramientas (regla 2)

Antes de cada preparación o análisis, por cada sufijo de `herramientas` (y una vez por corrida,
`herramientas_siempre`): ToolSearch con el sufijo y verificar que aparezca una herramienta cuyo
nombre termine en `__<sufijo>`. Si falta: esperar unos minutos y volver a buscar, hasta 3 veces.
Anotar los nombres completos que cargaron: van al parte con `--herramientas`.
Si después de 3 búsquedas falta alguna: el análisis se registra fallido con el error real ("no
apareció ninguna herramienta que termine en __getBrandSettings después de 3 búsquedas; cargaron:
..."), y se sigue con el siguiente.
Las variables de `entorno` se verifican con `[ -n "$VAR" ]`, nunca mostrando su valor.

## 3. Cada análisis

Seguir su `procedimiento` (en `agenda.yaml`). Al terminar cada uno, sin esperar al final:
1. `python3 parte.py <analisis> ok|fallido ...` (con `--herramientas` y `--datos`).
2. `git add` de lo que generó + `partes/` y `git commit` (`Lupa <AAAA-MM-DD>: <analisis>`),
   `git push origin HEAD:main`. Si se rechaza porque `main` avanzó: `git pull --no-rebase origin
   main`, resolver conservando los datos de los dos lados, y volver a pushear.
3. El único aviso propio que se manda es la **tabla de la inversión**, tal cual la imprime su
   script, a #adqui-notificaciones-canales (o al DM con "[ensayo]" en ensayo). Todos los demás
   análisis tienen `slack: null` (Joana, 06/12/2026):
   - `funnel`: `python3 run.py alarma` se corre igual y lo que imprime va al parte, en
     `--datos` → `alarma` (el texto tal cual, o `null` si dijo "Sin novedades"). **No se envía.**
   - `meta`: el bloque de la guardia **no se envía** (Joana, 05/11/2026).
   - `redes_general`, `redes_semana`, `cursos`, `lead_magnet`, `limpieza`: sus números y alertas
     quedan en el panel y en el parte; no se mandan.

En **oficial**, el Monitor, el Panel Meta Ads y Cursos en Vivo se publican en su link (leyéndolo antes, regla
7) y la inversión se carga de verdad (sin `--dry-run`). En **ensayo**, en cambio, la comparación de "Cómo se compara en ensayo" (CLAUDE.md) para el funnel,
meta e inversión, con el resultado en `--datos` → `comparacion`.

## 4. Al final: solo si algo falló (regla 5)

**No hay resumen de cierre** (Joana, 06/12/2026). Si la corrida salió bien, o no tocaba nada, no
se manda nada a Slack. Al final, commit y push del parte si quedó algo sin pushear.

Si algo mío falló al ejecutarse, un solo mensaje al DM `slack_fallas` (D0BRVS7A4A3) al final de
la corrida (el "[ensayo]" va solo en modo ensayo). Cuenta como falla: una herramienta que no
cargó, un dato que no se pudo leer (incluida la preparación `gasto_meta`), un panel que no se
pudo republicar, la carga de inversión que no salió, un push rechazado, un análisis o una
preparación en `agotados`, un ERROR o AVISO del arranque, o un `Arranque` que no dice
`= origin/main`. Formato:

```
[ensayo] Lupa · <día> <dd/mm> · falla
❌ <análisis> — <qué falló, con el error real> (intento n de 3)
⏸ <análisis> — agotado: no se reintenta hasta mañana
<si aplica: Gasto de Meta sin actualizar desde dd/mm>
<si aplica: Panel <nombre> sin republicar: <por qué>>
<si aplica: push rechazado: <error>>
Parte: partes/<AAAA-MM-DD>.json
Arranque: <contenido de .git/lupa-arranque>
```

Solo las fallas: nada de lo que salió bien. Lo que antes iba en el resumen (orígenes nuevos sin
canal, líneas 🎓 de cursos, 🧮 del lead magnet, la línea de Meta) queda en el parte y en los
paneles.

## Simular un día

`LUPA_SIMULACION=1` hace que `que_toca_hoy.py` y `parte.py` usen `partes/simulacion/`, para que
una simulación nunca deje un parte que la corrida real lea como "ya hecho". Con `--fecha` se
elige el día. Los datos que se traen son los reales del momento.
