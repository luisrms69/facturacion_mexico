# CONTINUITY.md — facturacion_mexico

**Fecha:** 2026-12-28
**Rama activa:** `fix/rep-fechapago-normalize`
**Tarea actual:** Mejora del **importador histórico de REP** (`cfdi_historico_rep`): ruta de
reutilización (PE nativo + generador productivo de complemento + capa histórica) para REP EMITIDO de un
solo Pago. En `/ship pr` hacia `main` con bump **v1.12.0** (MINOR). Sin merge (lo hace el usuario).

---

## Recuperación rápida

Estoy trabajando en:
El importador histórico de REP ahora, para **REP EMITIDO con un solo nodo Pago**, construye el Payment
Entry con el `get_payment_entry` **nativo** de ERPNext (los hooks fiscales existentes calculan y
reclasifican el IVA), genera el Complemento con el generador **productivo**
`crear_complemento_pago_desde_pe`, y aplica una **capa histórica** que fija la identidad del CFDI externo,
usa el **XML como fuente de verdad** (saldos, parcialidad, impuestos) y registra el Complemento **sin
PAC**. La ruta manual (RECIBIDO / multi-Pago) queda intacta. Incluye la normalización de fechas del XML
(ISO con `T`) con `get_datetime`.

Objetivo inmediato:
`/ship pr` hacia `main` con bump **v1.12.0** (MINOR). Sin merge (lo hace el usuario).

Criterio de avance:
PR verde (CI); tras merge: `/sync-check` + `/ship release` v1.12.0. **No requiere** `bench migrate` ni
`bench build` (solo código Python + tests + doc; sin cambios de schema/fixtures). La re-carga del lote de
REP en staging/producción es un paso operativo aparte, por el procedimiento del servidor.

---

## Estado actual (implementado en la rama)

- **`cfdi_historico_rep/importer.py`:** ruta de reutilización para EMITIDO 1-Pago (`_crear_pe_nativo`
  nativo + `crear_complemento_pago_desde_pe` + `_generar_y_finalizar_historico`); `_mop_por_forma_pago`
  (FormaDePagoP → Mode of Payment); normalización de fechas del XML con `get_datetime` en
  `_crear_complemento`. Ruta manual (`_crear_payment_entry`/`_crear_complemento`) **byte-idéntica** para
  RECIBIDO / multi-Pago.
- **`cfdi_historico_rep/tests/test_importer.py`:** tests de dispatch de la ruta de reutilización,
  `_mop_por_forma_pago`, y regresión de normalización de fecha.
- **`cfdi_historico_rep/tests/test_integracion_reuso.py` (nuevo):** integración CI con **datos
  sintéticos** que crea documentos reales (SI PPD/IVA + FFM → PE nativo con reclasificación →
  Complemento) y verifica importes/saldos/impuestos contra el XML; sin depender de datos de cliente.
- **`docs/tecnico/importador-rep-historico.md`:** ruta de reutilización, normalización de fecha,
  característica de redondeo de IVA del hook productivo, estado de validación.
- **`__init__.py`:** bump `1.11.1 → 1.12.0` (MINOR).

Validado: suite completa `facturacion_mexico` en verde vía `/test-guard` (seed + `--lightmode`); módulos
del importador 34 + 1 OK. La ruta de reutilización fue además validada con datos reales en un site de
prueba (PE nativo, saldos, GL balanceado y complementos exactos contra los XML del lote).

---

## Decisiones vigentes no evidentes en el código

- **No se corrige el redondeo de IVA de la reclasificación.** El hook productivo
  `cargar_impuestos_en_payment_entry` arma la reclasificación 209→208 con `rate` a 6 decimales; en pagos
  grandes o por el redondeo propio del CFDI, el GL puede diferir **≤ un par de centavos** del `TrasladosP`
  del XML. El **complemento fiscal es exacto**; el desfase vive solo en el split interno 208/209 del GL.
  Se descartó la corrección aditiva por filas `Actual` (ERPNext exige contrapartida en el banco para
  `Actual` no inclusivo → líneas net-zero en el banco). Las diferencias quedan **documentadas para
  tratamiento de Finanzas**; no se modifica el mecanismo productivo.
- **Sin PAC:** `fm_creation_source` vacío → la UI no ofrece cancelación/timbrado de un CFDI externo.

### Fuera de alcance
- Corrección del redondeo de IVA (decisión de Finanzas).
- Re-carga del lote de REP en staging/producción (operación de servidor, aparte).

---

## No commitear
- `facturacion_mexico/one_offs/*` · `docs/audit/*` · `scripts/*` locales · `working_docs/private/` ·
  datos de cliente (rutas privadas fuera del repo).
