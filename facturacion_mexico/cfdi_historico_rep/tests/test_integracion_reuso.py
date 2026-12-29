"""Integración CI (datos sintéticos, documentos REALES) — ruta de reutilización del importador REP.

Reproduce el proceso completo SIN depender de datos de un cliente real y SIN omitir la creación real de
documentos: construye sobre `_Test Company` (plan de cuentas completo, patrón canónico de la suite)
una Sales Invoice PPD timbrada con IVA + su Factura Fiscal Mexico + un mapeo de reclasificación
fiscal, y ejerce la ruta de reutilización del importador (PE NATIVO + generador PRODUCTIVO + capa
histórica) creando un Payment Entry y un Complemento Pago MX REALES. Verifica:

  - Payment Entry NATIVO (get_payment_entry) con la factura e importe del REP,
  - reclasificación de IVA por el hook productivo (no cobrado → cobrado) en PE.taxes y GL,
  - Complemento por el generador PRODUCTIVO + capa histórica (identidad del CFDI externo, SIN PAC),
  - importes aplicados, saldo pendiente, impuestos y fecha/hora EXACTOS contra el XML.

Reutiliza `_Test Company` (NO crea Company: evita disparar la validación de Mode of Payment sobre
cruft del site). Moneda = la nativa de la company (mecánica agnóstica a la divisa; la fidelidad de
importes exactos en pesos se cubre además con la validación por lote en el site de prueba).

Reversible: neutraliza commit/save_file y hace rollback del savepoint (no persiste nada).
`unittest.TestCase` (evita la generación de dependencias de FrappeTestCase en el site de CI).
"""

import tempfile
import types
import unittest
from unittest.mock import patch

import frappe
from frappe.utils import flt, get_datetime

from facturacion_mexico.cfdi_historico_rep import importer
from facturacion_mexico.tests.fm_si_builder import resolve_test_accounts

TEST_COMPANY = "_Test Company"


def _get_or_create_account(nombre, parent_group, account_type, company):
	name = f"{nombre} - {frappe.get_cached_value('Company', company, 'abbr')}"
	if frappe.db.exists("Account", name):
		return name
	acc = frappe.new_doc("Account")
	acc.account_name = nombre
	acc.parent_account = parent_group
	acc.company = company
	acc.account_type = account_type
	acc.flags.ignore_permissions = True
	acc.insert()
	return acc.name


def _ensure(doctype, name, payload):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **payload}).insert(ignore_permissions=True)


@unittest.skipUnless(
	frappe.db.exists("Company", TEST_COMPANY), f"requiere la company canónica {TEST_COMPANY}"
)
class TestIntegracionReusoSintetico(unittest.TestCase):
	def test_proceso_completo_documentos_reales(self):
		company = TEST_COMPANY
		currency = frappe.get_cached_value("Company", company, "default_currency") or "MXN"
		debit_to, income_account = resolve_test_accounts(company)
		cost_center = frappe.db.get_value("Cost Center", {"company": company, "is_group": 0}, "name")
		cash_account = frappe.db.get_value(
			"Account", {"account_type": "Cash", "company": company, "is_group": 0}, "name"
		)
		tax_group = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Tax", "is_group": 1}, "name"
		) or frappe.db.get_value(
			"Account", {"company": company, "root_type": "Liability", "is_group": 1}, "name"
		)
		h = frappe.generate_hash()[:6]
		uuid = f"{h}1111-1111-4111-8111-111111111111".upper()
		cus_rfc = f"CUS{h[:3].upper()}010101AA"

		frappe.db.savepoint("rep_integ_sint")
		orig_commit = importer.frappe.db.commit
		orig_save = importer.save_file
		importer.frappe.db.commit = lambda *a, **k: None
		importer.save_file = lambda *a, **k: None
		try:
			# Catálogos mínimos (idempotentes) requeridos para emitir la SI
			_ensure(
				"Customer Group",
				"All Customer Groups",
				{"customer_group_name": "All Customer Groups", "is_group": 1},
			)
			_ensure(
				"Customer Group",
				"Individual",
				{
					"customer_group_name": "Individual",
					"is_group": 0,
					"parent_customer_group": "All Customer Groups",
				},
			)
			_ensure("Territory", "All Territories", {"territory_name": "All Territories", "is_group": 1})
			_ensure(
				"Territory",
				"Rest Of The World",
				{"territory_name": "Rest Of The World", "is_group": 0, "parent_territory": "All Territories"},
			)
			sat_code = frappe.db.get_value("SAT Producto Servicio", {}, "name")
			# Moneda SAT de la divisa de la company (el Complemento liga moneda_p/moneda_dr a este catálogo)
			_ensure("Moneda SAT", currency, {"code": currency, "description": f"Moneda test {currency}"})

			# Cuentas de IVA (nombre con 'IVA' → _get_impuesto_sat las clasifica 002)
			iva_no_cobrado = _get_or_create_account(f"IVA Traslado No Cobrado {h}", tax_group, "Tax", company)
			iva_cobrado = _get_or_create_account(f"IVA Traslado Cobrado {h}", tax_group, "Tax", company)

			# Mapeo de reclasificación (Cobro): IVA no cobrado → IVA cobrado
			mapeo = frappe.new_doc("Mapeo Reclasificacion Fiscal Payment Entry")
			mapeo.company = company
			mapeo.tipo_operacion = "Cobro"
			mapeo.cuenta_origen = iva_no_cobrado
			mapeo.cuenta_destino = iva_cobrado
			mapeo.activo = 1
			mapeo.flags.ignore_permissions = True
			mapeo.insert()

			# Customer (receptor) con RFC único
			cus = frappe.new_doc("Customer")
			cus.customer_name = f"REP Integ {h}"
			cus.customer_type = "Individual"
			cus.customer_group = "Individual"
			cus.territory = "Rest Of The World"
			cus.tax_id = cus_rfc
			cus.flags.ignore_permissions = True
			cus.insert()

			# Item no-almacenable con clave SAT
			item = frappe.new_doc("Item")
			item.item_code = f"REP-ITEM-{h}"
			item.item_name = f"REP Item {h}"
			item.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
			item.is_stock_item = 0
			item.stock_uom = frappe.db.get_value("UOM", {"enabled": 1}, "name")
			item.fm_producto_servicio_sat = sat_code
			item.flags.ignore_permissions = True
			item.insert()

			# Sales Invoice con IVA 16% (base 1000 → IVA 160 → total 1160)
			si = frappe.new_doc("Sales Invoice")
			si.company = company
			si.customer = cus.name
			si.debit_to = debit_to
			si.currency = currency
			si.conversion_rate = 1.0
			si.cost_center = cost_center
			si.append(
				"items",
				{
					"item_code": item.name,
					"qty": 1,
					"rate": 1000,
					"income_account": income_account,
					"cost_center": cost_center,
				},
			)
			si.append(
				"taxes",
				{
					"charge_type": "On Net Total",
					"account_head": iva_no_cobrado,
					"description": "IVA 16%",
					"rate": 16,
					"cost_center": cost_center,
				},
			)
			si.flags.ignore_permissions = True
			si.insert()
			si.submit()
			grand_total = flt(si.grand_total)
			iva_amount = flt(si.total_taxes_and_charges)
			self.assertAlmostEqual(grand_total, 1160.0, places=2)
			self.assertAlmostEqual(iva_amount, 160.0, places=2)

			# Factura Fiscal Mexico timbrada + enlace desde la SI (campos fiscales vía db_set)
			ffm = frappe.new_doc("Factura Fiscal Mexico")
			ffm.sales_invoice = si.name
			ffm.company = company
			ffm.customer = cus.name
			ffm.status = "TIMBRADO"
			ffm.fm_tipo_comprobante = "I"
			ffm.fm_uuid = uuid
			ffm.fm_cfdi_use = frappe.db.get_value(
				"Uso CFDI SAT", {"name": "G03"}, "name"
			) or frappe.db.get_value("Uso CFDI SAT", {}, "name")
			ffm.serie = "A"
			ffm.folio = "1"
			ffm.flags.ignore_permissions = True
			ffm.insert(ignore_mandatory=True)
			frappe.db.set_value(
				"Sales Invoice",
				si.name,
				{"fm_es_ppd": 1, "fm_fiscal_status": "TIMBRADO", "fm_factura_fiscal_mx": ffm.name},
				update_modified=False,
			)

			# --- Datos del REP (sintéticos) alineados a la SI ---
			parsed = {
				"uuid": uuid,
				"fecha_timbrado": "2026-06-15T12:00:05",
				"no_certificado_sat": "30001000000500000001",
			}
			pago = {
				"fecha_pago": "2026-06-15T12:34:56",
				"forma_pago": "03",
				"moneda_p": currency,
				"tipo_cambio_p": "1",
				"monto": f"{grand_total:.2f}",
				"num_operacion": "OP-TEST",
				"docs": [
					{
						"id_documento": uuid,
						"moneda_dr": currency,
						"equivalencia_dr": "1",
						"num_parcialidad": "1",
						"imp_saldo_ant": f"{grand_total:.2f}",
						"imp_pagado": f"{grand_total:.2f}",
						"imp_saldo_insoluto": "0.00",
						"objeto_imp_dr": "02",
					}
				],
				"impuestos_p": [
					{
						"tipo_impuesto": "Traslado",
						"impuesto": "002",
						"tasa_cuota": "0.160000",
						"base": "1000.00",
						"importe": f"{iva_amount:.2f}",
					}
				],
			}
			cfg = types.SimpleNamespace(company=company, company_currency=currency)
			ref_map = [(si.name, grand_total, currency)]
			raw = b"<rep-sintetico/>"

			# ── Ruta de reutilización REAL: PE nativo + generador productivo + capa histórica ──
			with patch.object(importer, "save_file", lambda *a, **k: None):
				pe_name = importer._crear_pe_nativo(cfg, parsed, pago, ref_map, 1.0, cash_account)
				comp_name = importer._generar_y_finalizar_historico(pe_name, parsed, pago, raw)

			# ── Complemento: identidad CFDI externo + sin PAC + fecha/hora del XML ──
			comp = frappe.get_doc("Complemento Pago MX", comp_name)
			self.assertEqual(comp.folio_fiscal, uuid)
			self.assertEqual(comp.uuid_sat, uuid)
			self.assertEqual(comp.status, "Timbrado")
			self.assertEqual(comp.estatus_sat, "Vigente")
			self.assertEqual(comp.fm_creation_source, "")
			self.assertEqual(comp.docstatus, 1)
			self.assertEqual(comp.forma_pago_p, "03")
			self.assertEqual(get_datetime(comp.fecha_pago).hour, 12)
			self.assertEqual(get_datetime(comp.fecha_pago).minute, 34)
			self.assertAlmostEqual(flt(comp.monto_p), grand_total, places=2)

			# ── DoctoRelacionado == XML (importe aplicado, parcialidad, saldos) ──
			self.assertEqual(len(comp.documentos_relacionados), 1)
			dr = comp.documentos_relacionados[0]
			self.assertEqual(dr.id_documento, uuid)
			self.assertEqual(dr.referencia_documento, si.name)
			self.assertEqual(dr.num_parcialidad, 1)
			self.assertAlmostEqual(flt(dr.imp_saldo_ant), grand_total, places=2)
			self.assertAlmostEqual(flt(dr.imp_pagado), grand_total, places=2)
			self.assertAlmostEqual(flt(dr.imp_saldo_insoluto), 0.0, places=2)

			# ── Impuestos del complemento == XML (IVA 160) ──
			tras = [d for d in comp.detalles_impuestos if d.tipo_impuesto == "Traslado"]
			self.assertTrue(tras)
			self.assertAlmostEqual(sum(flt(t.importe_dr) for t in tras), iva_amount, places=2)
			self.assertEqual(tras[0].impuesto, "002")

			# ── Payment Entry NATIVO + saldo pendiente de la SI a 0 ──
			pe = frappe.get_doc("Payment Entry", pe_name)
			self.assertEqual(pe.payment_type, "Receive")
			self.assertEqual(pe.paid_to, cash_account)
			self.assertEqual(pe.docstatus, 1)
			self.assertEqual(pe.get("fm_complemento_pago"), comp.name)
			self.assertAlmostEqual(flt(pe.paid_amount), grand_total, places=2)
			self.assertEqual(pe.references[0].reference_name, si.name)
			self.assertAlmostEqual(
				flt(frappe.db.get_value("Sales Invoice", si.name, "outstanding_amount")), 0.0, places=2
			)

			# ── Reclasificación de IVA (hook productivo): filas [RECLAS-MX] en PE.taxes ──
			reclas = [t for t in pe.get("taxes", []) if "[RECLAS-MX]" in (t.description or "")]
			self.assertEqual(len(reclas), 2, "deben existir fila origen y destino de reclasificación")
			self.assertIn(iva_no_cobrado, {t.account_head for t in reclas})
			self.assertIn(iva_cobrado, {t.account_head for t in reclas})

			# ── GL balanceado + reclasificación (Dr IVA no cobrado, Cr IVA cobrado) ──
			gl = frappe.get_all(
				"GL Entry",
				filters={"voucher_no": pe.name, "voucher_type": "Payment Entry", "is_cancelled": 0},
				fields=["account", "debit", "credit"],
			)
			self.assertAlmostEqual(
				round(sum(g.debit for g in gl), 2), round(sum(g.credit for g in gl), 2), places=2
			)
			self.assertAlmostEqual(
				sum(flt(g.credit) for g in gl if g.account == iva_cobrado), iva_amount, places=2
			)
			self.assertAlmostEqual(
				sum(flt(g.debit) for g in gl if g.account == iva_no_cobrado), iva_amount, places=2
			)
		finally:
			importer.frappe.db.rollback(save_point="rep_integ_sint")
			importer.frappe.db.commit = orig_commit
			importer.save_file = orig_save


if __name__ == "__main__":
	unittest.main()
