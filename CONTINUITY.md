# CONTINUITY.md — facturacion_mexico

**Fecha:** 2027-01-01
**Rama activa:** `feat/factoraje-financiero`
**Tarea actual:** Soporte de **factoraje financiero** en el Complemento de Recepción de Pagos (REP),
reutilizando el Payment Entry nativo. En `/ship pr` hacia `main` con bump **v1.13.0** (MINOR). Sin merge
(lo hace el usuario).

---

## Recuperación rápida

Estoy trabajando en:
Factoraje financiero sobre REP. El cliente deudor conserva el adeudo y las referencias a sus facturas; el
**receptor fiscal del REP es el factor** (reutilizando el mecanismo de receptor alternativo ya existente,
el mismo patrón de Venta Mostrador). Se mantiene **un Payment Entry por REP**. En la **compensación
(forma SAT 17)** de factoraje, el `paid_to` se fija automáticamente a la **cuenta de intereses
financieros configurada por empresa** (sin movimiento bancario, sin Journal Entry de ajuste); la
**transferencia (03)** conserva el banco nativo. La reclasificación de IVA y la lógica contable/fiscal no
se modifican. El **aforo** se maneja con pagos parciales nativos (saldo pendiente), sin desarrollo
adicional.

Objetivo inmediato:
`/ship pr` hacia `main` con bump **v1.13.0** (MINOR). Sin merge (lo hace el usuario).

Criterio de avance:
PR verde (CI); tras merge: `/sync-check` + `/ship release` v1.13.0. **Requiere `bench migrate`** en los
sites al instalar (crea los custom fields de Payment Entry y el campo de Company Settings). No requiere
`bench build` adicional más allá del estándar de assets.

---

## Estado actual (implementado en la rama)

- **`complementos_pago/hooks_handlers/payment_entry_factoraje.py` (nuevo):** hook `before_validate` que,
  en factoraje + compensación 17, fuerza `paid_to` a la cuenta de intereses por empresa (valida empresa /
  cuenta hoja / `root_type=Expense`); fuera de factoraje no tiene efecto.
- **`complementos_pago/hooks_handlers/payment_entry_validate.py`:** `check_ppd_requirement` (sin cambios de
  responsabilidad) + nuevo handler separado `require_mode_of_payment_si_complemento` que exige la forma de
  pago al contabilizar cuando el cobro requiere complemento (reutiliza `_resolver_forma_pago_sat`).
- **`complementos_pago/api.py`:** helper `_resolver_receptor_complemento` (receptor = factor | Venta
  Mostrador | cliente deudor) extraído y reutilizado en `timbrar_complemento_pago` (que conserva su
  `@frappe.whitelist()`).
- **`public/js/payment_entry.js`:** UX — `fm_es_factoraje`/`fm_factor` tras el cliente; `paid_to`
  read-only en compensación de factoraje; `mode_of_payment` obligatorio cuando requiere complemento.
- **Fixtures / DocType:** `Payment Entry-fm_es_factoraje` (Check) y `fm_factor` (Link Customer, reqd
  condicional) en `custom_field.json` + filtro en `hooks.py`; `fm_cuenta_intereses_factoraje` (Link
  Account) en el DocType propio `Facturacion Mexico Company Settings`.
- **`docs/tecnico/factoraje-financiero.md` (nuevo)** + nav y `exclude_docs` en `mkdocs.yml`.
- **`complementos_pago/tests/test_factoraje.py` (nuevo):** 9 pruebas (compensación fuerza cuenta, GL/PLE
  sin banco, receptor factor, parcial/total, cancelación, validaciones, forma obligatoria, whitelist,
  no-regresión).
- **`__init__.py`:** bump `1.12.0 → 1.13.0` (MINOR).

Validado: `test_factoraje` 9/9 + no-regresión (integración REP, importer, reclasificación, complemento
MVP, check_ppd) en aislamiento OK; ruff + prettier OK. Datos sintéticos en sitio de tests, sin PAC.

---

## Decisiones vigentes no evidentes en el código

- **Reutilización total del PE nativo:** sin Journal Entries de ajuste ni movimientos bancarios
  artificiales. La compensación postea `Dr cuenta de intereses / Cr clientes` vía `paid_to` (cuenta de
  gasto) — server-side confirma 0 movimientos de banco y liquidación de la SI por Payment Ledger.
- **Receptor = factor** por el mecanismo de receptor alternativo existente (no se toca la party del PE).
- **Centro de costo del PE** = el del encabezado de la SI (comportamiento nativo de `get_payment_entry`);
  cualquier homologación CC ingreso↔interés es decisión de Finanzas, no de esta implementación.
- **CFDI de intereses del factor:** escenario pendiente de confirmación → fuera de alcance; si existe, se
  revisa aparte para no duplicar el gasto.

### Fuera de alcance
- CFDI de intereses emitido por el factor (pendiente de confirmación).
- Homologación de centro de costo ingreso↔interés (decisión de Finanzas).
- Reclasificación de IVA (sin cambios; comportamiento ya validado).

### Salvedad de pruebas
- El run `/test-guard --app --lightmode` reporta 11 errores `ImportError: Payment Entry` del runner que
  afectan también a tests preexistentes y **pasan en aislamiento**; no atribuibles definitivamente a
  `main` ni a este cambio.

---

## No commitear
- `facturacion_mexico/one_offs/*` · `docs/audit/*` · `docs/tecnico/evaluacion-factoraje.md` (confidencial,
  excluido de MkDocs) · `scripts/*` locales · `working_docs/private/` · datos de cliente (rutas privadas
  fuera del repo).
