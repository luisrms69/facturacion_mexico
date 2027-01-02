# Factoraje financiero (REP)

Soporte de operaciones de **factoraje financiero** sobre el Complemento de Recepción de Pagos (REP),
reutilizando íntegramente el Payment Entry nativo de ERPNext. Sin Journal Entries de ajuste, sin
movimientos bancarios artificiales y sin alterar el mecanismo de reclasificación de IVA.

> Documento funcional genérico. No contiene datos de clientes, cuentas ni importes reales.

## Concepto

En una operación de factoraje, una empresa de **factoraje (factor)** paga las facturas de un cliente
(deudor) y descuenta sus intereses financieros. Fiscal y contablemente:

- El **cliente deudor** conserva el adeudo: la Sales Invoice y sus referencias no cambian.
- El **REP se emite a nombre del factor** (receptor fiscal distinto del deudor).
- Un pago por **transferencia** (forma SAT 03) liquida la parte depositada.
- El **interés** del factor se liquida por **compensación** (forma SAT 17) contra una cuenta de
  **gastos financieros**.

Se conserva la correspondencia **un Payment Entry por REP** (dos PE para una factura factorada con
transferencia + compensación).

## Campos

| DocType | Campo | Tipo | Función |
|---|---|---|---|
| Payment Entry (nativo) | `fm_es_factoraje` | Check | Marca la operación como factoraje (apagado por defecto). |
| Payment Entry (nativo) | `fm_factor` | Link → Customer | Factor (receptor fiscal del REP). Obligatorio/visible al activar factoraje. |
| Facturacion Mexico Company Settings | `fm_cuenta_intereses_factoraje` | Link → Account | Cuenta de gasto financiero por empresa, cargada automáticamente en la compensación. |

Los dos campos de Payment Entry se declaran como **fixtures** (`Custom Field`) con prefijo `fm_`;
el campo de Company Settings vive en el DocType propio del app.

## Comportamiento

1. **No factoraje** (`fm_es_factoraje` apagado): sin efectos. El Payment Entry y las compensaciones
   ajenas al factoraje operan de forma nativa, sin cambios.
2. **Factoraje por transferencia** (forma SAT ≠ 17): se conserva el `paid_to` bancario nativo.
3. **Factoraje por compensación** (forma SAT 17): el hook `before_validate`
   (`complementos_pago/hooks_handlers/payment_entry_factoraje.py`) **fija automáticamente** `paid_to`
   a la cuenta de intereses configurada por empresa. El operador no puede sustituirla.
   - Validaciones: la empresa debe tener la cuenta configurada; la cuenta debe pertenecer a la empresa,
     ser cuenta hoja y de tipo **gasto** (`root_type = Expense`).
4. **Receptor del complemento = factor**: el generador del complemento
   (`complementos_pago/api.py::_resolver_receptor_complemento`) usa `fm_factor` como receptor fiscal,
   reutilizando el mismo mecanismo de receptor alternativo que *Venta Mostrador*. El cliente deudor del
   complemento y los `documentos_relacionados` (facturas del deudor) no cambian.

### Asientos (compensación de interés)

```
PE transferencia (forma 03):   Dr Banco            / Cr Clientes      (nativo)
PE compensación (forma 17):    Dr Gastos financieros / Cr Clientes    (sin banco, sin JE)
```

El Payment Ledger liquida la Sales Invoice por el importe asignado en cada PE. La **reclasificación de
IVA** (IVA no cobrado → cobrado) la calcula el hook productivo existente, proporcional al importe
liquidado en cada PE; la suma de ambos PE reclasifica el IVA de la factura completa.

## Aforo

El aforo (retención en garantía del factor) se maneja mediante **pagos parciales nativos**: el importe
aforado permanece como **saldo pendiente** en la Sales Invoice hasta su recuperación, que se registra
como un pago posterior. No requiere desarrollo adicional ni modificar operaciones previas.

## Fuera de alcance

- **CFDI de intereses emitido por el factor**: escenario pendiente de confirmación. El diseño actual
  reconoce el interés como gasto en la compensación; si se confirma que el factor emite un CFDI de
  intereses, se evaluará por separado para no duplicar el gasto.

## Validación

Cubierto por `complementos_pago/tests/test_factoraje.py` (datos sintéticos, sin PAC): compensación 17
fuerza la cuenta y genera GL/Payment Ledger sin banco; reclasificación de IVA proporcional; receptor =
factor; transferencia conserva el banco; liquidación parcial/total; cancelación con reversión nativa;
validaciones de configuración; y no regresión de pagos ajenos al factoraje. Se verificó además la no
regresión de REP ordinarios, Venta Mostrador e importador histórico.

## Validación GUI (pasos)

1. Configurar en **Facturacion Mexico Company Settings** de la empresa la *Cuenta de Intereses de
   Factoraje* (cuenta de gasto).
2. En un Payment Entry (Receive) contra una factura PPD timbrada: activar **Es Factoraje Financiero**,
   seleccionar el **Factor**.
3. PE de transferencia: `mode_of_payment` 03, `paid_to` = banco → liquida la parte depositada.
4. PE de compensación: `mode_of_payment` 17 → `paid_to` se fija solo a la cuenta de intereses (read-only);
   liquida el interés sin banco.
5. Generar el complemento: el receptor fiscal es el factor; las facturas relacionadas son del deudor.
