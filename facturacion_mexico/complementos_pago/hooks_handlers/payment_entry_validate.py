"""
Payment Entry validate hook — Complemento Pago MX.

Detecta si el PE referencia Sales Invoices PPD timbradas y actualiza
fm_require_complement como fuente única de verdad en BD.
"""

import frappe
from frappe.utils import flt


def check_ppd_requirement(doc, method=None):
	"""Actualiza fm_require_complement según SIs PPD timbradas referenciadas.

	Regla:
	  fm_require_complement = 1  si existe al menos una SI referenciada con
	                              fm_es_ppd=1 Y con FFM en status TIMBRADO.
	  fm_require_complement = 0  en cualquier otro caso.

	Solo aplica a Payment Entry de tipo Receive (cobros).
	"""
	if doc.payment_type != "Receive":
		doc.fm_require_complement = 0
		return

	if doc.docstatus == 2:
		doc.fm_require_complement = 0
		return

	si_names = [
		ref.reference_name
		for ref in doc.get("references", [])
		if ref.reference_doctype == "Sales Invoice" and flt(ref.allocated_amount) > 0
	]

	if not si_names:
		doc.fm_require_complement = 0
		return

	# Buscar SIs PPD con FFM timbrada
	ppd_timbradas = frappe.get_all(
		"Sales Invoice",
		filters={
			"name": ["in", si_names],
			"fm_es_ppd": 1,
			"fm_fiscal_status": "TIMBRADO",
		},
		fields=["name"],
		ignore_permissions=True,
		limit=1,
	)

	doc.fm_require_complement = 1 if ppd_timbradas else 0


def require_mode_of_payment_si_complemento(doc, method=None):
	"""Valida la Forma de Pago obligatoria cuando el cobro requiere Complemento.

	Handler de validación **separado** de `check_ppd_requirement` (que solo calcula el flag). Se
	registra después en `doc_events`, de modo que `fm_require_complement` ya está establecido.

	Regla: si el PE requiere complemento (factura PPD timbrada) y se está **contabilizando**
	(`docstatus=1`), la Forma de Pago es obligatoria. Se reutiliza el resolvedor canónico
	`_resolver_forma_pago_sat` (valida presencia y validez SAT). Los PE que no requieren REP
	(`fm_require_complement=0`) no se ven afectados."""
	if doc.get("fm_require_complement") and doc.docstatus == 1:
		from facturacion_mexico.complementos_pago.api import _resolver_forma_pago_sat

		_resolver_forma_pago_sat(doc.get("mode_of_payment"))
