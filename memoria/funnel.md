# Memoria · funnel

Cosas que ya se revisaron con Joana y NO son anomalías. Leer antes de alertar.

## Leads reactivados que cuentan como derivados (08/10/2026)

El 08/10/2026 aparecieron en el CRM tres negociaciones viejas (creadas entre 2024 y 2025, sin
prospecto vinculado por `LEAD_ID`) que a las 9:00 no estaban y a las 14:40 sí, y sumaron
derivados al Q4 2026 (de 16 a 18):

| Negociación | Creada | Etapa al aparecer |
|---|---|---|
| 8512 | 2025-03-20 | C10:NEW |
| 19324 | 2025-09-26 | C10:NEW |
| 4102 | 2024-12-23 | C10:UC_BF4U05 |

**Son leads reactivados y está bien que cuenten como derivados del Q en que se derivan**
(confirmado por Joana). Una negociación vieja, sin prospecto, que entra al embudo con fecha de
derivación en el Q actual no es un error de carga: no marcarla como anomalía ni como dato a
revisar.

## 08/10/2026 — canal Viajes Comerciales y orígenes nuevos (decisión de Joana)

- Las visitas presenciales (UC_Q8YEOB, UC_B9QEB4, UC_EOUHYW, UC_AKD6XC, UC_XSJ4FH, UC_LV00VK y
  UC_287IFD Bariloche) salieron de Vendedores Viajantes a **Viajes Comerciales**. Vendedores
  Viajantes se queda con WEB, UC_QEVAWL, UC_BNRV5I y UC_P83Y0E.
- UC_V7TMQ9 (Webinar Ordenar Stock) y UC_T93XNH (Webinar - Decisiones usando IA) → Cursos y Webinars.
- UC_7VU31W (Form Black Friday) → orígenes sin atribuir: es viejo, no avisarlo como nuevo.
- **En ensayo, el Monitor oficial (rutina vieja) sigue con las definiciones viejas**: desde el
  09/10 la comparación va a dar diferencias en Vendedores Viajantes, Viajes Comerciales, Cursos y
  Webinars y Sin atribuir. Son esperadas y no son un error; el total general no cambia.

## 04/11/2026 — Objetivos del Q: derivados en vez de generados (Joana)
- La meta de 300 del trimestre es de **negocios derivados** (negociaciones con Fecha de
  derivación dentro del Q), no de leads generados. Clave `derivados_q` en `monitor.objetivos`.
- El 70% de casas de repuestos se mide sobre esos **negocios derivados del Q** (tipo de negocio
  de la negociación; si está vacío, el del prospecto), no sobre los generados.
- Al cambiar: el 04/11 pasó de 269 generados (en ritmo) a 96 derivados (debajo del ritmo,
  proyección 252), y casas de repuestos de 52,6% (fuera) a 93,3% (84 de 90 con tipo definido).

## 28/12/2026 — El embudo «Aliados Boxer» no cuenta (decisión de Joana)

Las negociaciones del embudo 18 (342 cargadas el 21/12/2026) no son ventas y no cuentan en ningún
número (`embudos_excluidos` en `config/definitions.yaml`). Tampoco se marcan como negociaciones sin
prospecto. Al excluirlas no cambió ningún número: ninguna tenía fecha de derivación, presupuesto ni cierre.
