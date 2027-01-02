"""Factoraje financiero — pruebas de integración con datos sintéticos (documentos REALES).

Construye sobre `_Test Company` (patrón canónico de la suite): cuenta de intereses (gasto) + Company
Settings, IVA no-cobrado/cobrado + mapeo de reclasificación, SI PPD timbrada con IVA (+ FFM), cliente
deudor y factor distintos, y Modes of Payment SAT 03/17. Ejerce:

  - Factoraje por TRANSFERENCIA (03): paid_to = banco nativo (sin cambios).
  - Factoraje por COMPENSACIÓN (17): paid_to forzado = cuenta de intereses por empresa; GL Dr gasto /
    Cr clientes; Payment Ledger liquida la SI; SIN banco; reclasificación de IVA proporcional.
  - Receptor fiscal del complemento = FACTOR (≠ cliente deudor), referencias a la SI del deudor intactas.
  - Liquidación parcial (03) y total (03+17).
  - Cancelación del PE de compensación → reversión contable nativa.
  - Validaciones de configuración (cuenta faltante / no-gasto / de otra empresa / factor requerido).
  - No regresión: PE NO factoraje no se altera (compensación 17 ajena al factoraje intacta).

Reversible: savepoint + rollback; no persiste nada. `unittest.TestCase` (evita dependencias de
FrappeTestCase en el site). Sin PAC.
"""

import unittest

import frappe
from frappe.utils import flt

TC = "_Test Company"


def _acc(nombre, parent, atype, company):
	abbr = frappe.get_cached_value("Company", company, "abbr")
	name = f"{nombre} - {abbr}"
	if frappe.db.exists("Account", name):
		return name
	a = frappe.new_doc("Account")
	a.account_name = nombre
	a.parent_account = parent
	a.company = company
	if atype:
		a.account_type = atype
	a.flags.ignore_permissions = True
	a.insert()
	return a.name


def _ensure(dt, name, payload):
	if not frappe.db.exists(dt, name):
		frappe.get_doc({"doctype": dt, **payload}).insert(ignore_permissions=True)


def _ensure_mop(name):
	"""Mode of Payment con prefijo SAT 'NN ...' habilitado."""
	if not frappe.db.exists("Mode of Payment", name):
		frappe.get_doc(
			{"doctype": "Mode of Payment", "mode_of_payment": name, "enabled": 1, "type": "Bank"}
		).insert(ignore_permissions=True)


@unittest.skipUnless(frappe.db.exists("Company", TC), f"requiere company canónica {TC}")
class TestFactoraje(unittest.TestCase):
	def setUp(self):
		# Neutralizar commit para que el savepoint sobreviva toda la prueba (patrón reversible).
		self._orig_commit = frappe.db.commit
		frappe.db.commit = lambda *a, **k: None
		frappe.db.savepoint("factoraje_test")
		self.company = TC
		self.currency = frappe.get_cached_value("Company", TC, "default_currency") or "MXN"
		self.debit_to = frappe.db.get_value("Company", TC, "default_receivable_account")
		self.cc = frappe.db.get_value("Cost Center", {"company": TC, "is_group": 0}, "name")
		self.cash = frappe.db.get_value(
			"Account", {"account_type": "Cash", "company": TC, "is_group": 0}, "name"
		)
		self.income = frappe.db.get_value(
			"Account", {"company": TC, "root_type": "Income", "is_group": 0}, "name"
		)
		tax_group = frappe.db.get_value(
			"Account", {"company": TC, "account_type": "Tax", "is_group": 1}, "name"
		) or frappe.db.get_value("Account", {"company": TC, "root_type": "Liability", "is_group": 1}, "name")
		exp_group = frappe.db.get_value(
			"Account", {"company": TC, "root_type": "Expense", "is_group": 1}, "name"
		)
		self.h = frappe.generate_hash()[:6]
		self.iva_nc = _acc(f"IVA No Cobrado {self.h}", tax_group, "Tax", TC)
		self.iva_c = _acc(f"IVA Cobrado {self.h}", tax_group, "Tax", TC)
		self.interes = _acc(f"Intereses Factoraje {self.h}", exp_group, None, TC)
		# Mapeo reclasificación (Cobro)
		mp = frappe.new_doc("Mapeo Reclasificacion Fiscal Payment Entry")
		mp.company = TC
		mp.tipo_operacion = "Cobro"
		mp.cuenta_origen = self.iva_nc
		mp.cuenta_destino = self.iva_c
		mp.activo = 1
		mp.flags.ignore_permissions = True
		mp.insert()
		# Company Settings con la cuenta de intereses
		cs = frappe.db.get_value("Facturacion Mexico Company Settings", {"company": TC}, "name")
		if cs:
			frappe.db.set_value(
				"Facturacion Mexico Company Settings", cs, "fm_cuenta_intereses_factoraje", self.interes
			)
			self.cs = cs
		else:
			d = frappe.new_doc("Facturacion Mexico Company Settings")
			d.company = TC
			d.fm_cuenta_intereses_factoraje = self.interes
			d.flags.ignore_permissions = True
			d.insert(ignore_mandatory=True)
			self.cs = d.name
		# Catálogos mínimos + factor + deudor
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
		_ensure(
			"Moneda SAT",
			self.currency,
			{"code": self.currency, "description": f"Moneda test {self.currency}"},
		)
		self.deudor = self._customer(f"Deudor {self.h}", "XAXX010101000")
		self.factor = self._customer(f"Factor {self.h}", "XEXX010101000")
		_ensure_mop("03 Transferencia electrónica de fondos")
		_ensure_mop("17 Compensación")

	def tearDown(self):
		try:
			frappe.db.rollback(save_point="factoraje_test")
		except Exception:
			frappe.db.rollback()
		finally:
			frappe.db.commit = self._orig_commit

	# ── helpers ────────────────────────────────────────────────────────────
	def _customer(self, nombre, rfc):
		c = frappe.new_doc("Customer")
		c.customer_name = nombre
		c.customer_type = "Individual"
		c.customer_group = "Individual"
		c.territory = "Rest Of The World"
		c.tax_id = rfc
		c.flags.ignore_permissions = True
		c.insert()
		return c.name

	def _si_ppd(self):
		sat = frappe.db.get_value("SAT Producto Servicio", {}, "name")
		it = frappe.new_doc("Item")
		it.item_code = f"FACT-{self.h}-{frappe.generate_hash()[:4]}"
		it.item_name = "Serv factoraje"
		it.item_group = frappe.db.get_value("Item Group", {"is_group": 0}, "name")
		it.is_stock_item = 0
		it.stock_uom = frappe.db.get_value("UOM", {"enabled": 1}, "name")
		it.fm_producto_servicio_sat = sat
		it.flags.ignore_permissions = True
		it.insert()
		si = frappe.new_doc("Sales Invoice")
		si.company = self.company
		si.customer = self.deudor
		si.set_posting_time = 1
		si.posting_date = "2026-12-15"
		si.debit_to = self.debit_to
		si.currency = self.currency
		si.conversion_rate = 1.0
		si.cost_center = self.cc
		si.append(
			"items",
			{
				"item_code": it.name,
				"qty": 1,
				"rate": 100000,
				"income_account": self.income,
				"cost_center": self.cc,
			},
		)
		si.append(
			"taxes",
			{
				"charge_type": "On Net Total",
				"account_head": self.iva_nc,
				"description": "IVA 16%",
				"rate": 16,
				"cost_center": self.cc,
			},
		)
		si.flags.ignore_permissions = True
		si.insert()
		si.submit()
		uuid = f"{self.h}3333-3333-4333-8333-{frappe.generate_hash()[:12]}".upper()
		ffm = frappe.new_doc("Factura Fiscal Mexico")
		ffm.sales_invoice = si.name
		ffm.company = self.company
		ffm.customer = self.deudor
		ffm.status = "TIMBRADO"
		ffm.fm_tipo_comprobante = "I"
		ffm.fm_uuid = uuid
		ffm.fm_cfdi_use = frappe.db.get_value("Uso CFDI SAT", {"name": "G03"}, "name") or frappe.db.get_value(
			"Uso CFDI SAT", {}, "name"
		)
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
		return si.name, uuid

	def _pe(self, si_name, monto, forma_mop, paid_to, *, factoraje=True, factor=None):
		pe = frappe.new_doc("Payment Entry")
		pe.payment_type = "Receive"
		pe.company = self.company
		pe.posting_date = "2026-12-20"
		pe.cost_center = self.cc
		pe.party_type = "Customer"
		pe.party = self.deudor
		pe.paid_from = self.debit_to
		pe.paid_to = paid_to
		pe.paid_amount = monto
		pe.received_amount = monto
		pe.mode_of_payment = forma_mop
		if factoraje:
			pe.fm_es_factoraje = 1
			pe.fm_factor = factor or self.factor
		pe.append(
			"references",
			{"reference_doctype": "Sales Invoice", "reference_name": si_name, "allocated_amount": monto},
		)
		pe.flags.ignore_permissions = True
		pe.insert()
		pe.submit()
		return pe

	# ── escenarios ───────────────────────────────────────────────────────────
	def test_compensacion_17_fuerza_cuenta_gl_ple_sin_banco(self):
		si, _ = self._si_ppd()
		# PE1 transferencia (forma 03) — banco nativo
		pe1 = self._pe(si, 114000.0, "03 Transferencia electrónica de fondos", self.cash)
		self.assertEqual(pe1.paid_to, self.cash, "transferencia conserva banco nativo")
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Sales Invoice", si, "outstanding_amount")), 2000.0, places=2
		)
		# PE2 compensación (forma 17) — aun pasando paid_to=banco, el hook DEBE forzar la cuenta de intereses
		pe2 = self._pe(si, 2000.0, "17 Compensación", self.cash)
		self.assertEqual(pe2.paid_to, self.interes, "compensación fuerza paid_to=cuenta de intereses")
		# liquidación total
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Sales Invoice", si, "outstanding_amount")), 0.0, places=2
		)
		gl = frappe.get_all(
			"GL Entry", {"voucher_no": pe2.name, "is_cancelled": 0}, ["account", "debit", "credit"]
		)
		# Dr intereses 2000 / Cr Debtors 2000 (+ reclas IVA no-cobrado->cobrado)
		self.assertAlmostEqual(sum(flt(g.debit) for g in gl if g.account == self.interes), 2000.0, places=2)
		self.assertAlmostEqual(sum(flt(g.credit) for g in gl if g.account == self.debit_to), 2000.0, places=2)
		self.assertAlmostEqual(sum(flt(g.debit) for g in gl), sum(flt(g.credit) for g in gl), places=2)
		# SIN banco
		bank_accts = {
			g.account for g in gl if (frappe.get_cached_value("Account", g.account, "account_type") == "Bank")
		}
		self.assertFalse(bank_accts, "la compensación no genera movimiento bancario")
		# Payment Ledger liquida la SI
		ple = frappe.get_all(
			"Payment Ledger Entry", {"voucher_no": pe2.name, "against_voucher_no": si}, ["amount"]
		)
		self.assertTrue(ple, "existe PLE contra la SI")
		# Reclasificación de IVA proporcional (2000/116000 * 16000)
		reclas = [t for t in pe2.get("taxes", []) if "[RECLAS-MX]" in (t.description or "")]
		self.assertEqual(len(reclas), 2)
		self.assertAlmostEqual(
			sum(flt(g.credit) for g in gl if g.account == self.iva_c),
			round(2000 / 116000 * 16000, 2),
			places=1,
		)

	def test_receptor_complemento_es_el_factor(self):
		"""El receptor FISCAL del complemento = factor; el cliente deudor del complemento no cambia. Sin PAC."""
		from facturacion_mexico.complementos_pago import api as cpapi

		si, _ = self._si_ppd()
		pe = self._pe(si, 116000.0, "03 Transferencia electrónica de fondos", self.cash)
		comp = frappe.get_doc(
			"Complemento Pago MX", cpapi.crear_complemento_pago_desde_pe(pe.name)["complemento_name"]
		)
		receptor = cpapi._resolver_receptor_complemento(comp)
		self.assertEqual(receptor, self.factor, "receptor fiscal = factor")
		self.assertEqual(comp.customer, self.deudor, "el cliente deudor del complemento no cambia")

	def test_validacion_cuenta_no_configurada(self):
		frappe.db.set_value(
			"Facturacion Mexico Company Settings", self.cs, "fm_cuenta_intereses_factoraje", None
		)
		si, _ = self._si_ppd()
		self._pe(si, 114000.0, "03 Transferencia electrónica de fondos", self.cash)
		with self.assertRaises(frappe.ValidationError):
			self._pe(si, 2000.0, "17 Compensación", self.cash)

	def test_validacion_cuenta_no_es_gasto(self):
		# apuntar la config a una cuenta que NO es de gasto (la de IVA, Tax/Liability)
		frappe.db.set_value(
			"Facturacion Mexico Company Settings", self.cs, "fm_cuenta_intereses_factoraje", self.iva_nc
		)
		si, _ = self._si_ppd()
		self._pe(si, 114000.0, "03 Transferencia electrónica de fondos", self.cash)
		with self.assertRaises(frappe.ValidationError):
			self._pe(si, 2000.0, "17 Compensación", self.cash)

	def test_factor_requerido(self):
		si, _ = self._si_ppd()
		with self.assertRaises(frappe.ValidationError):
			pe = frappe.new_doc("Payment Entry")
			pe.payment_type = "Receive"
			pe.company = self.company
			pe.party_type = "Customer"
			pe.party = self.deudor
			pe.paid_from = self.debit_to
			pe.paid_to = self.cash
			pe.paid_amount = 1000.0
			pe.mode_of_payment = "03 Transferencia electrónica de fondos"
			pe.fm_es_factoraje = 1  # sin fm_factor
			pe.append(
				"references",
				{"reference_doctype": "Sales Invoice", "reference_name": si, "allocated_amount": 1000.0},
			)
			pe.flags.ignore_permissions = True
			pe.insert()

	def test_no_regresion_no_factoraje_conserva_paid_to(self):
		"""Compensación 17 AJENA al factoraje: no se toca paid_to (comportamiento nativo intacto)."""
		si, _ = self._si_ppd()
		pe = self._pe(si, 1000.0, "17 Compensación", self.cash, factoraje=False)
		self.assertEqual(pe.paid_to, self.cash, "sin factoraje, paid_to NO se altera")

	def test_cancelacion_revierte_gl(self):
		si, _ = self._si_ppd()
		self._pe(si, 114000.0, "03 Transferencia electrónica de fondos", self.cash)
		pe2 = self._pe(si, 2000.0, "17 Compensación", self.cash)
		pe2.reload()
		pe2.cancel()
		self.assertEqual(pe2.docstatus, 2)
		activos = frappe.get_all("GL Entry", {"voucher_no": pe2.name, "is_cancelled": 0})
		self.assertFalse(activos, "al cancelar no quedan GL activos (reversión nativa)")
		# la SI vuelve a tener saldo pendiente
		self.assertAlmostEqual(
			flt(frappe.db.get_value("Sales Invoice", si, "outstanding_amount")), 2000.0, places=2
		)

	# ── Fix 1: Forma de Pago obligatoria cuando requiere complemento ──────────
	def test_mode_of_payment_obligatorio_al_contabilizar_ppd(self):
		"""Un PE que referencia SI PPD timbrada NO puede contabilizarse sin mode_of_payment."""
		si, _ = self._si_ppd()
		pe = frappe.new_doc("Payment Entry")
		pe.payment_type = "Receive"
		pe.company = self.company
		pe.posting_date = "2026-12-20"
		pe.cost_center = self.cc
		pe.party_type = "Customer"
		pe.party = self.deudor
		pe.paid_from = self.debit_to
		pe.paid_to = self.cash
		pe.paid_amount = 1000.0
		pe.received_amount = 1000.0
		# SIN mode_of_payment
		pe.append(
			"references",
			{"reference_doctype": "Sales Invoice", "reference_name": si, "allocated_amount": 1000.0},
		)
		pe.flags.ignore_permissions = True
		pe.insert()  # borrador permitido
		self.assertEqual(pe.fm_require_complement, 1)
		with self.assertRaises(frappe.ValidationError):
			pe.submit()  # contabilizar sin forma de pago → bloqueado

	# ── Fix 2: whitelist restaurada ──────────────────────────────────────────
	def test_whitelist_timbrar_restaurada(self):
		from frappe import whitelisted

		from facturacion_mexico.complementos_pago import api as cpapi

		self.assertIn(cpapi.timbrar_complemento_pago, whitelisted, "timbrar debe estar whitelisted")
		self.assertNotIn(
			cpapi._resolver_receptor_complemento, whitelisted, "el helper NO debe estar whitelisted"
		)


if __name__ == "__main__":
	unittest.main()
