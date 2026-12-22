# CONTINUITY.md — facturacion_mexico

**Fecha:** 2026-12-21
**Rama activa:** `feat/expense-claim-cfdi-control`
**Tarea actual:** Comprobación de gastos MX (Alt A) + reclasificación de IVA en Purchase Invoice con
`Is Paid`. En `/ship pr` hacia `main` con bump **v1.11.0** (MINOR). Sin merge (lo hace el usuario).

---

## Recuperación rápida

Estoy trabajando en:
El flujo fiscal de comprobación de gastos del empleado (Alt A): un **Expense Claim** genera **N
Purchase Invoice** (una por CFDI) contabilizadas con **`Is Paid` contra una cuenta de control** (pasivo
no-efectivo que netea a cero), el pasivo con el empleado es la cuenta nativa
`company.default_expense_claim_payable_account`, y el reembolso es **un único Payment Entry**. Revisión
fiscal integrada en un diálogo del Expense Claim: procesa XML ya adjuntos (nativo), asocia por importe o
manual, asigna cuenta por concepto, resuelve diferencias sin comprobante (división asistida de renglón),
autoriza gastos sin CFDI (Comment atribuible), genera PIs en borrador y las contabiliza en bloque.

Objetivo inmediato:
`/ship pr` hacia `main` con bump **v1.11.0** (MINOR). Sin merge (lo hace el usuario).

Criterio de avance:
PR verde (tests por impacto + CI); tras merge: `/sync-check` + `/ship release` v1.11.0. Despliegue:
`bench migrate` (campos nuevos en DocTypes propios).

---

## Estado actual (implementado en la rama)

- **`cfdi_recibidos/employee_expense.py` (nuevo):** orquestación de la comprobación (config/candado fiscal,
  asociación CFDI↔renglón, cuenta directa por concepto, autorización de gastos sin CFDI, división asistida
  de diferencias, generación en borrador + contabilización en bloque, estado de conciliación).
- **`public/js/expense_claim_fiscal.js` (nuevo):** diálogo "Revisión fiscal de gastos" en Expense Claim.
- **`cfdi_recibidos/services/purchase_invoice_builder.py`:** rama gasto‑empleado (Is Paid → cuenta de
  control, renglón con cuenta directa sin exigir ítem, fecha de pago = `expense_date`, `due_date ≥ bill_date`).
- **`facturacion_fiscal/services/payment_entry_reclasificacion.py`:** corrección GENERAL — hook `validate`
  de Purchase Invoice reclasifica el IVA (119→118) para **cualquier** PI con `Is Paid`, reutilizando el
  `Mapeo Reclasificacion Fiscal Payment Entry`. El pago por Payment Entry no cambia.
- **`hooks.py`:** `doc_events` Expense Claim `before_submit` (candado + redirección a control), Purchase
  Invoice `validate` (reclasificación IVA Is Paid), `doctype_js` Expense Claim.
- **DocTypes propios:** `CFDI Recibido` (+ `fm_expense_claim`, `fm_expense_claim_detail`),
  `Facturacion Mexico Company Settings` (+ `fm_cuenta_control_empleados`). Prefijo `fm_`.
- `__init__.py` — bump `1.10.4 → 1.11.0` (MINOR).

Validado por impacto en `test-facturacion.localhost`: reclasificación 14/14, mapeo departamento 8/8,
resolvedor de ítems 21/21; ruff/prettier OK. Ciclo contable real validado por el usuario en GUI
(HR-EXP-2026-00022: control 0, proveedores 0, pasivo empleado 0, un Payment Entry).

---

## Decisiones vigentes no evidentes en el código

- La familia SAT para la sugerencia de cuenta sale del **departamento de ORIGEN** (Expense Claim →
  empleado), con el mapeo existente `Mapeo Departamento CFDI Recibido`; **sin default ni nombres
  codificados**. Sin departamento/mapeo → selección manual sin mensajes emergentes.
- La reclasificación IVA de PI `Is Paid` y la del Payment Entry son el **mismo** mapeo; no se duplican
  (una PI Is Paid no recibe Payment Entry contra ella).

### Limitaciones operativas aceptadas (documentadas)
1. **IVA no acreditable** (CFDI no deducible): tratamiento manual editando la PI en borrador antes de
   contabilizar (no automatizado).
2. **Sugerencia de cuenta** requiere que el departamento del empleado esté mapeado; si no, selección manual.
3. Al crear un **departamento nuevo** debe configurarse su fila Departamento→Familia SAT.

### Issues pendientes (no bloquean el PR)
- #253 — ocultar el botón «Validar» hasta completar la revisión fiscal.
- #254 — el resolvedor aprende de las cuentas seleccionadas manualmente.
- (#255 cerrado `not planned`.)

### CI — investigación en curso (2026-12-22)
El job `Server` presenta un retraso de ~50 s por prueba (transversal a varios subsistemas), independiente
de MariaDB (verificado con `mariadb:11.8` nativo + contenedor healthy). Para obtener el resumen de errores
y tracebacks se dispara una corrida con la suite completa. Correcciones de CI ya integradas en la rama:
payments `version-16`, Semgrep (nosemgrep/type-hint/methods=POST) y MariaDB como servicio 11.8 con
`mariadb-admin ping`. Causa del ~50 s: pendiente de determinar con el traceback.

---

## No commitear
- `facturacion_mexico/one_offs/*` · `docs/audit/*` · `utils/masters/*` · `scripts/*` locales ·
  `working_docs/private/` · inventario privado (vive en hrms_mexico).
