# Importador histórico de REP → Payment Entry (`cfdi_historico_rep`)

Importa CFDI de pago (REP 2.0, tipo `P`) históricos como **Payment Entry nativos** + un
**Complemento Pago MX** por CFDI (representación fiscal), **sin llamar al PAC**.

## Workflow normal (existente, saliente) vs histórico

- **Normal (saliente):** Payment Entry (Receive) → `crear_complemento_pago_desde_pe()` construye el
  Complemento desde el PE + Sales Invoice → `timbrar_complemento_pago()` → FacturAPI/PAC → UUID.
  El `on_submit` del PE **no** genera el complemento automáticamente (creación manual/whitelisted).
- **Histórico (este módulo):** parte del XML del REP ya timbrado; reconstruye el/los Payment Entry y
  registra el Complemento como evidencia fiscal. **Sin PAC.**

## Direcciones

- **EMITIDO** (`emisor == Company`): contraparte = **Customer** (receptor) → Payment Entry **Receive**
  → referencias a **Sales Invoice** (por `fm_folio_fiscal` / FFM `fm_uuid`).
- **RECIBIDO** (`receptor == Company`): contraparte = **Supplier** (emisor) → Payment Entry **Pay** →
  referencias a **Purchase Invoice** (por `fm_cfdi_uuid`).

## Construcción del Payment Entry y el Complemento

Dos rutas según la forma del REP (se elige en `_process_file`):

### Ruta de reutilización — EMITIDO con **un solo** nodo Pago (caso mayoritario)

Reutiliza el flujo **productivo**, sin reimplementar asignación ni lógica fiscal:

1. **Payment Entry nativo** (`_crear_pe_nativo`): `erpnext…payment_entry.get_payment_entry()` siembra el
   PE (party, CxC, tasas); se reconstruyen las **references** desde el REP (factura + `ImpPagado`), se
   fija `paid_to` del manifest, `posting_date`/hora y `reference_no` del XML, y `mode_of_payment` derivado
   de `FormaDePagoP` (`_mop_por_forma_pago`, nombre `NN …`, insumo del generador). El `submit()` dispara
   los **hooks fiscales existentes** (p. ej. `cargar_impuestos_en_payment_entry`, reclasificación IVA PPD):
   el importador **no** calcula impuestos.
2. **Complemento por el generador productivo** (`crear_complemento_pago_desde_pe`): produce
   `documentos_relacionados` y `detalles_impuestos` con la lógica fiscal ya existente.
3. **Capa histórica** (`_generar_y_finalizar_historico`): fija la identidad del CFDI externo
   (`folio_fiscal`/`uuid_sat`/`id_documento` = UUID, `fecha_timbrado`, `no_certificado_sat`,
   `status=Timbrado`, `estatus_sat=Vigente`, `fm_creation_source` vacío), **conserva fecha y hora
   originales del XML**, y aplica el **XML como fuente de verdad**: concilia `num_parcialidad`/saldos por
   `DoctoRelacionado` y el **total de traslados** contra el REP; adjunta el XML original y hace `submit()`
   **sin PAC**.

### Ruta manual — RECIBIDO o **multi-Pago**

`_crear_payment_entry` + `_crear_complemento` (modelo canónico N Pagos descrito abajo). Es la ruta
histórica original, intacta.

> **Normalización de fechas:** las fechas del XML (ISO con `T`) se convierten con `get_datetime()` antes
> de asignarse a los campos Datetime del Complemento (evita el `TypeError` en `validate_fecha_pago` y
> conserva fecha **y** hora originales).

## Modelo canónico multi-Pago

Un CFDI REP =
- **un solo `Complemento Pago MX`** (un solo `folio_fiscal`/UUID),
- **N filas en la tabla `pagos`** (child `Complemento Pago Detalle Pago MX`) — una por nodo
  `pago20:Pago`, con su fecha, forma, moneda, tipo de cambio, monto, cuentas de cadena de pago y su
  **`payment_entry`**,
- **N Payment Entry** (uno por Pago, creados en orden `FechaPago`),
- documentos relacionados e impuestos **agrupados por `pago_idx`**.

No se colapsan Pagos ni se parte el UUID en varios Complementos.

### Compatibilidad legacy (sin data patch)

- Registros **sin** filas `pagos` (legacy) → los campos escalares del padre se interpretan como un
  **Pago único implícito**.
- Registros **nuevos** → `pagos` es la **fuente de verdad**; los escalares del padre son **espejo del
  primer Pago** (compatibilidad/UI), no la representación canónica.
- `validate_documentos_relacionados` valida el cuadre **por nodo Pago** (agrupando por `pago_idx`)
  cuando hay `pagos`; si no, por escalares.

## Idempotencia

A nivel CFDI, por **`Complemento Pago MX.folio_fiscal`** (`unique`) == UUID real del REP. Si ya existe
→ `EXISTING`, no se recrea.

## Reconciliación fuerte (por `DoctoRelacionado`)

- factura **única** por UUID (0 → `ERROR_DOC_NOT_FOUND`, >1 → ambiguo);
- **contraparte** de la factura coincide con Customer/Supplier del REP;
- `MonedaDR == moneda de la factura`;
- **`ImpSaldoAnt == outstanding real previo`** — si difiere, `ERROR_SALDO_ANT` (falta una parcialidad
  previa; no se esconden pagos faltantes);
- `ImpSaldoInsoluto == ImpSaldoAnt − ImpPagado`;
- `ImpPagado ≤ ImpSaldoAnt`;
- cuadre del pago con **Decimal**: `Monto ≈ Σ(ImpPagado / EquivalenciaDR)`.

### Orden cronológico y parcialidades

Los nodos Pago se procesan por **`FechaPago`** ascendente. Un `outstanding_map` simula la secuencia de
saldos, de modo que la parcialidad N solo pasa si 1..N−1 ya se aplicaron. **No** se exige que todas las
parcialidades estén en el mismo lote: basta que el outstanding real coincida con `ImpSaldoAnt`.

## Monedas — EquivalenciaDR y TipoCambioP

- **`EquivalenciaDR`** (SAT) = unidades de **MonedaDR por 1 de MonedaP** ⇒ `importe_MonedaP =
  ImpPagado / EquivalenciaDR`. Si `MonedaDR == MonedaP` ⇒ 1.
- **`TipoCambioP`** = tipo de cambio de **MonedaP respecto a MXN** (depende solo de MonedaP; `None`
  si MonedaP == MXN). En el flujo saliente Receive = `PE.target_exchange_rate`.
- Soporta MXN/MXN, USD/USD y **MonedaP ≠ MonedaDR** (cruzada) con tasas **derivadas de datos reales**:
  `MonedaP→MXN = EquivalenciaDR × conversion_rate` de la factura (no se inventan tasas). Se exige tasa
  `MonedaP→MXN` uniforme por Pago; si no → `ERROR_MULTIMONEDA_CRUZADA`.
- Distintos nodos Pago del mismo REP pueden tener **monedas/tasas diferentes**; cada uno se procesa
  independiente con su propia cuenta.

## Cuentas explícitas por moneda (fail-closed)

- **Receive** exige `paid_to` explícito; **Pay** exige `paid_from`. Nunca se autoselecciona caja/banco.
- La cuenta debe estar en **MonedaP**. Manifest: cuenta única (`paid_to_account`/`paid_from_account`)
  o **mapa por moneda** (`paid_to_accounts`/`paid_from_accounts`, p. ej. `{"USD": "...", "MXN": "..."}`).
- Si no hay cuenta inequívoca para la MonedaP del Pago → `ERROR_CUENTA`.

## REP vigente vs cancelado

- **Vigente:** N Payment Entry `submit()` (reconstruyen GL + Payment Ledger + outstanding; la
  reclasificación fiscal PPD existente opera normal) + Complemento (`estatus_sat=Vigente`).
- **Cancelado** (señal **explícita** del lote — `cancelled_marker` en el nombre, **no** se infiere del
  XML): Complemento histórico `estatus_sat=Cancelado` que conserva **todos** los Pagos + documentos +
  impuestos, **SIN** Payment Entry (no aplica un pago cancelado).

**Rollback TOTAL** del REP si falla cualquier Pago (no hay importación parcial). Si ERPNext no puede
representar un pago (p. ej. multimoneda que no cuadra), el savepoint revierte → fail-closed.

## Sin PAC / UI

`fm_creation_source` se deja **vacío** (no "Timbrado directo"): la UI (gobernada por `fiscal_state`) no
ofrece cancelación PAC ni descarga/timbrado para un REP no timbrado por el ERP. El botón "Ver Payment
Entry" (payment_entry legacy) solo aparece con ≤1 Pago; con multi-Pago cada PE se ve en la tabla `pagos`.

## Estados

`CREADA_VIGENTE` · `REGISTRADO_CANCELADO` · `EXISTING` · `SKIP_NO_APLICABLE` · `ERROR_PARSE` ·
`ERROR_COMPANY_RFC` · `ERROR_AMBIGUO` · `ERROR_CONTRAPARTE` · `ERROR_DOC_NOT_FOUND` · `ERROR_MONEDA` ·
`ERROR_MULTIMONEDA_CRUZADA` · `ERROR_SALDO_ANT` · `ERROR_SALDO_INSOLUTO` · `ERROR_IMPPAGADO` ·
`ERROR_MONTO` · `ERROR_CATALOGO` · `ERROR_CUENTA` · `ERROR_OTHER`.

## Ejecución

```bash
bench --site <site> execute facturacion_mexico.cfdi_historico_rep.importer.run \
  --kwargs "{'source_dir': '<ruta>', 'manifest': '<manifest.json>', 'dry_run': 1}"
```

## Reclasificación de IVA — característica de redondeo (conocida)

En la ruta de reutilización, la reclasificación IVA PPD (209→208) la calcula el **hook productivo**
(`cargar_impuestos_en_payment_entry`) con filas `On Paid Amount` cuyo `rate` se redondea a 6 decimales.
En pagos grandes multi-factura, o cuando el propio CFDI redondeó distinto al proporcional de ERPNext, el
importe reclasificado en el **GL** puede diferir **≤ un par de centavos** del `TrasladosP` del XML. El
**complemento fiscal** (`detalles_impuestos`) sí refleja el importe del XML; el desfase vive solo en el
*split* interno 208/209 del GL y es idéntico a cualquier cobro desde la UI (no lo introduce el importador).
No se corrige en el importador para **no** alterar el mecanismo productivo de reclasificación; las
diferencias se documentan para tratamiento de Finanzas.

## Estado de validación

Cubierto por **tests unitarios** (parser REP 2.0, reconciliación fuerte, EMITIDO/RECIBIDO, multi-Pago
→ N PE + 1 Complemento, monedas cruzadas, rollback total, cancelado multi-Pago, idempotencia, dispatch de
la ruta de reutilización, `_mop_por_forma_pago`, normalización de fecha) y por una **prueba de integración
CI con datos sintéticos** que crea documentos reales (SI PPD/IVA + FFM → PE nativo con reclasificación →
Complemento histórico) y verifica importes/saldos/impuestos contra el XML. La ruta de reutilización fue
además **validada con datos reales** (carga de un lote emitido en un site de prueba: PE nativo, saldos y
GL balanceado, complementos exactos contra los XML).
