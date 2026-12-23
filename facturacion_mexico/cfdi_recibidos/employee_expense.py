# Copyright (c) 2026, Consultoria en Negocios y Aplicaciones and contributors
# For license information, please see license.txt

"""Comprobación de gastos MX (Alt A) — revisión fiscal, candado y orquestación.

Arquitectura validada (PoC): la compra se registra en Purchase Invoice con `Is Paid` contra una
**cuenta de control** (pasivo circulante, NO Efectivo/Banco) que netea a cero contra el débito del
Expense Claim; el **pasivo con el empleado** es la cuenta NATIVA de ERPNext
`company.default_expense_claim_payable_account`. Cada PI corresponde **exactamente** a su CFDI.

Modelo de datos de la asociación (sobre campos ya existentes del CFDI Recibido):
- `fm_expense_claim`         → la comprobación a la que pertenece el comprobante (pool).
- `fm_expense_claim_detail`  → el renglón de gasto al que quedó asignado (vacío = sin asignar).

La cuenta de gasto de cada concepto la elige Contabilidad directamente (`concepto.expense_account`);
el motor de CFDI Recibido solo **sugiere**. Las diferencias sin comprobante y los gastos sin CFDI se
contabilizan como no deducibles en un renglón del Expense Claim, previa **autorización** de
Contabilidad (Comment nativo atribuible). Sin campos/DocTypes/Workflow nuevos.
"""

import frappe
from frappe import _
from frappe.utils import flt

SETTINGS_DOCTYPE = "Facturacion Mexico Company Settings"

AMOUNT_TOLERANCE = 0.05

_ACCOUNTS_ROLES = ["Accounts User", "Accounts Manager", "System Manager"]

# Marcador del Comment nativo con que Contabilidad AUTORIZA un gasto sin CFDI (o la diferencia sin
# comprobante). No es un campo ni un tipo de gasto: es un Comment atribuible (usuario + fecha) sobre
# el Expense Claim. El empleado puede usar cualquier categoría de gasto exista o no el CFDI.
ACCEPT_NOCFDI_MARKER = "FM-SIN-CFDI-ACEPTADO"

# Códigos de impuesto SAT -> etiqueta legible para el desglose en la UI.
_SAT_TAX = {"001": "ISR", "002": "IVA", "003": "IEPS"}

# Expense Claim Type (master NATIVO ya existente) cuya cuenta por compañía se usa SOLO para precargar
# (editable) la cuenta al autorizar un gasto sin CFDI. No cambia la categoría del gasto ni agrega config.
NONDEDUCTIBLE_EXPENSE_TYPE = "Gasto sin comprobante (no deducible)"


@frappe.whitelist()
def get_nondeductible_account(company: str) -> dict:
	"""Cuenta de gastos no deducibles configurada NATIVAMENTE (Expense Claim Account) en el tipo
	'Gasto sin comprobante (no deducible)' para la compañía. Solo lectura; para precargar la cuenta
	al autorizar un gasto sin CFDI. Devuelve '' si no está configurada."""
	account = frappe.db.get_value(
		"Expense Claim Account",
		{"parent": NONDEDUCTIBLE_EXPENSE_TYPE, "company": company},
		"default_account",
	)
	return {"account": account or ""}


# --- Configuración fiscal (candado de configuración, Etapa 1) --------------------------------


def get_expense_fiscal_config(company: str) -> dict:
	"""Devuelve {control_account, payable_account} de la compañía (solo lectura, sin validar)."""
	control = frappe.db.get_value(SETTINGS_DOCTYPE, {"company": company}, "fm_cuenta_control_empleados")
	payable = frappe.db.get_value("Company", company, "default_expense_claim_payable_account")
	return {"control_account": control, "payable_account": payable}


def validate_expense_fiscal_config(company: str) -> dict:
	"""Candado de configuración. Exige cuenta de control + pasivo nativo del empleado; la de control
	no puede ser de tipo Efectivo/Banco. Lanza `frappe.throw` con el detalle faltante."""
	cfg = get_expense_fiscal_config(company)
	missing = []
	if not cfg["control_account"]:
		missing.append(
			_("Cuenta de Control de Gastos Pagados por Empleados (Facturacion Mexico Company Settings)")
		)
	if not cfg["payable_account"]:
		missing.append(_("Default Expense Claim Payable Account (Company)"))
	if missing:
		frappe.throw(
			_(
				"Configuración fiscal de comprobación de gastos incompleta para {0}. Falta configurar: {1}."
			).format(frappe.bold(company), "; ".join(missing)),
			title=_("Configuración fiscal incompleta"),
		)

	account_type = frappe.db.get_value("Account", cfg["control_account"], "account_type")
	if account_type in ("Cash", "Bank"):
		frappe.throw(
			_(
				"La cuenta de control {0} es de tipo {1}: debe ser una cuenta de balance NO Efectivo/Banco "
				"para no contaminar el flujo de efectivo."
			).format(frappe.bold(cfg["control_account"]), frappe.bold(account_type)),
			title=_("Cuenta de control inválida"),
		)
	return cfg


def _validate_expense_account(account: str, company: str):
	"""Valida que la cuenta exista, sea de la compañía, imputable (no grupo) y activa."""
	data = (
		frappe.db.get_value("Account", account, ["company", "is_group", "disabled"], as_dict=True)
		if account
		else None
	)
	if not data or data.company != company:
		frappe.throw(_("Seleccione una cuenta contable válida de la compañía {0}.").format(company))
	if data.is_group:
		frappe.throw(_("La cuenta {0} es de grupo; seleccione una cuenta contabilizable.").format(account))
	if data.disabled:
		frappe.throw(_("La cuenta {0} está deshabilitada.").format(account))


# --- Acceso a comprobantes de una comprobación -----------------------------------------------

_CFDI_FIELDS = [
	"name",
	"total",
	"purchase_invoice",
	"cost_center",
	"project",
	"department",
	"supplier_rfc",
	"supplier_name",
	"impuestos_json",
	"fm_expense_claim_detail",
]


def _assigned_cfdis(expense_claim: str, row: str | None = None) -> list:
	"""CFDI del pool ASIGNADOS a un renglón (o a cualquier renglón si row=None)."""
	filters = {"fm_expense_claim": expense_claim}
	filters["fm_expense_claim_detail"] = row if row else ["is", "set"]
	return frappe.get_all("CFDI Recibido", filters=filters, fields=_CFDI_FIELDS)


def _unassigned_cfdis(expense_claim: str) -> list:
	"""CFDI del pool de la comprobación SIN renglón asignado (para asociación manual)."""
	return frappe.get_all(
		"CFDI Recibido",
		filters={"fm_expense_claim": expense_claim, "fm_expense_claim_detail": ["in", ["", None]]},
		fields=_CFDI_FIELDS,
	)


def _tax_summary(impuestos_json) -> list:
	"""Desglose compacto de impuestos del CFDI: [{tipo, impuesto, tasa, importe}] desde impuestos_json."""
	import json as _json

	if not impuestos_json:
		return []
	data = _json.loads(impuestos_json) if isinstance(impuestos_json, str) else impuestos_json
	out = []
	for tipo, key in (("Traslado", "traslados"), ("Retención", "retenciones")):
		for t in data.get(key) or []:
			tasa = flt(t.get("tasa_cuota"))
			out.append(
				{
					"tipo": tipo,
					"impuesto": _SAT_TAX.get(t.get("impuesto"), t.get("impuesto") or ""),
					"tasa": f"{tasa * 100:.0f}%" if tasa else "",
					"importe": flt(t.get("importe")),
				}
			)
	return out


def _concepto_rows(cfdi_name: str) -> list:
	return frappe.get_all(
		"CFDI Recibido Concepto",
		filters={"parent": cfdi_name},
		fields=["name", "description", "amount", "sat_product_key", "expense_account"],
		order_by="idx",
	)


# --- Sugerencia de cuenta (reusa el motor de CFDI Recibido, best-effort) ----------------------


def _suggested_account(cfdi_doc, concepto) -> str | None:
	"""Cuenta SUGERIDA para un concepto: el motor de CFDI Recibido propone un ítem y, de su grupo, se
	deriva la cuenta con el mismo resolvedor del builder. Best-effort: None si no hay base configurada."""
	from facturacion_mexico.cfdi_recibidos.services.item_resolution_engine import get_resolution_options
	from facturacion_mexico.cfdi_recibidos.services.purchase_invoice_builder import (
		_get_familia_sat,
		_load_resolution_config,
		_resolve_one,
	)

	opts = get_resolution_options(
		{
			"sat_product_key": concepto.sat_product_key or "",
			"no_identificacion": concepto.no_identificacion or "",
			"description": concepto.description or "",
			"item_group": concepto.item_group or "",
		},
		{
			"company": cfdi_doc.company,
			"supplier": cfdi_doc.supplier or "",
			"supplier_rfc": cfdi_doc.supplier_rfc or "",
		},
		current_concepto_name=concepto.name,
	)
	cand = opts.get("primary") or opts.get("generic")
	if not cand:
		return None
	config = _load_resolution_config(cfdi_doc.company)
	mode = config.get("modo_resolucion_contable") or "Manual"
	if mode != "Automatico CoA SAT":
		return None
	# Familia SAT por el DEPARTAMENTO DE ORIGEN de la comprobación: el del propio CFDI (heredado del
	# Expense Claim) y, si está vacío, el del EMPLEADO que originó la comprobación — nunca el del revisor.
	# Usa el mapeo existente (Configuracion CFDI Recibidos → Mapeo Departamento CFDI Recibido). Sin default
	# ni nombres codificados: si no hay departamento o mapeo, family=None → sugerencia vacía (selección
	# manual, sin mensajes emergentes).
	department = cfdi_doc.department
	if not department and cfdi_doc.get("fm_expense_claim"):
		employee = frappe.db.get_value("Expense Claim", cfdi_doc.fm_expense_claim, "employee")
		department = frappe.db.get_value("Employee", employee, "department") if employee else None
	if not department:
		return None
	family = _get_familia_sat(cfdi_doc.company, department)
	if not family:
		return None
	orig_group = concepto.item_group
	try:
		concepto.item_group = cand.get("item_group") or orig_group
		# raise_on_fail=False: la sugerencia NO emite frappe.throw (sin mensajes emergentes); devuelve
		# la cuenta inequívoca o None. Con familia resoluble, resultado idéntico al actual.
		return _resolve_one(
			concepto, cfdi_doc.company, mode, family, config.get("formato_coa") or "", raise_on_fail=False
		)
	finally:
		concepto.item_group = orig_group


# --- Autorización de gasto sin CFDI (Comment nativo atribuible) --------------------------------


def _nocfdi_acceptance(expense_claim: str, row: str) -> dict | None:
	"""Última AUTORIZACIÓN de Contabilidad para un gasto sin CFDI de un renglón (Comment-marcador)."""
	rows = frappe.get_all(
		"Comment",
		filters={
			"reference_doctype": "Expense Claim",
			"reference_name": expense_claim,
			"content": ["like", f"%{ACCEPT_NOCFDI_MARKER}|row={row}|%"],
		},
		fields=["content", "comment_email", "owner", "creation"],
		order_by="creation desc",
		limit=1,
	)
	if not rows:
		return None
	content = rows[0].content
	parts = dict(
		p.split("=", 1) for p in content.split(f"{ACCEPT_NOCFDI_MARKER}|", 1)[1].split("|") if "=" in p
	)
	return {
		"account": parts.get("account", ""),
		"amount": flt(parts.get("amount")),
		"by": rows[0].comment_email or rows[0].owner,
	}


def _write_nocfdi_acceptance(ec, row_name: str, idx, expense_type: str, amount: float, account: str):
	"""Registra el Comment nativo de autorización (atribuible: usuario + fecha)."""
	content = (
		_("Gasto sin CFDI autorizado por Contabilidad — renglón {0} ({1}), importe {2}, cuenta {3}.").format(
			idx, expense_type or "—", flt(amount), account
		)
		+ f" {ACCEPT_NOCFDI_MARKER}|row={row_name}|amount={flt(amount):.2f}|account={account}"
	)
	ec.add_comment("Comment", content)


# --- Asociación CFDI ↔ renglón ----------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def associate_cfdi_to_line(cfdi_recibido: str, expense_claim: str, expense_claim_detail: str) -> dict:
	"""Asigna un CFDI a un renglón del Expense Claim y HEREDA las dimensiones (centro de costos,
	proyecto, departamento) del renglón/encabezado. Reutilizable para asociación manual."""
	frappe.only_for(_ACCOUNTS_ROLES)
	ec = frappe.get_doc("Expense Claim", expense_claim)
	line = next((e for e in ec.expenses if e.name == expense_claim_detail), None)
	if not line:
		frappe.throw(_("El renglón {0} no existe en {1}.").format(expense_claim_detail, expense_claim))
	cfdi = frappe.get_doc("CFDI Recibido", cfdi_recibido)
	if cfdi.company != ec.company:
		frappe.throw(_("El comprobante {0} pertenece a otra compañía.").format(cfdi_recibido))
	if cfdi.purchase_invoice:
		frappe.throw(
			_("El comprobante {0} ya tiene factura de compra; cancélela antes de reasignar.").format(
				cfdi_recibido
			)
		)
	cfdi.fm_expense_claim = expense_claim
	cfdi.fm_expense_claim_detail = expense_claim_detail
	if line.cost_center:
		cfdi.cost_center = line.cost_center
	if line.project:
		cfdi.project = line.project
	if not cfdi.get("department") and ec.department:
		cfdi.department = ec.department
	cfdi.save(ignore_permissions=True)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste la asignación CFDI↔renglón antes de devolver el estado de conciliación a la UI
	return {"ok": True, "reconciliation": get_reconciliation_status(expense_claim)}


@frappe.whitelist(methods=["POST"])
def detach_cfdi(cfdi_recibido: str) -> dict:
	"""Quita la asignación de un CFDI a su renglón (vuelve al pool "sin asignar"). No lo saca de la
	comprobación. Bloquea si ya tiene factura de compra (cancélela primero)."""
	frappe.only_for(_ACCOUNTS_ROLES)
	ec = frappe.db.get_value("CFDI Recibido", cfdi_recibido, "fm_expense_claim")
	if frappe.db.get_value("CFDI Recibido", cfdi_recibido, "purchase_invoice"):
		frappe.throw(
			_("El comprobante {0} ya tiene factura de compra; cancélela antes de reasignar.").format(
				cfdi_recibido
			)
		)
	frappe.db.set_value("CFDI Recibido", cfdi_recibido, "fm_expense_claim_detail", None)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste la desasignación antes de devolver el estado de conciliación a la UI
	return {"ok": True, "reconciliation": get_reconciliation_status(ec)}


def _attach_and_match(ec, cfdi_name: str) -> bool:
	"""Incorpora el CFDI al pool de la comprobación y, como AYUDA, lo asigna a un renglón libre cuyo
	importe coincida (tol. 0.05). La coincidencia automática nunca es obligatoria: si no casa, queda
	"sin asignar" para asignación manual. Devuelve True si quedó asignado a un renglón."""
	if frappe.db.get_value("CFDI Recibido", cfdi_name, "fm_expense_claim") != ec.name:
		frappe.db.set_value("CFDI Recibido", cfdi_name, "fm_expense_claim", ec.name)
	if frappe.db.get_value("CFDI Recibido", cfdi_name, "fm_expense_claim_detail"):
		return True
	total = flt(frappe.db.get_value("CFDI Recibido", cfdi_name, "total"))
	for line in ec.expenses:
		if _assigned_cfdis(ec.name, line.name):
			continue
		if abs(flt(line.sanctioned_amount) - total) <= AMOUNT_TOLERANCE:
			associate_cfdi_to_line(cfdi_name, ec.name, line.name)
			return True
	return False


# --- Selección directa de cuenta por concepto -------------------------------------------------


@frappe.whitelist(methods=["POST"])
def set_concepto_account(concepto_name: str, account: str) -> dict:
	"""Contabilidad asigna DIRECTAMENTE la cuenta de gasto de un concepto (sin depender del ítem).
	El renglón de la Purchase Invoice se contabiliza a esta cuenta. No altera el CFDI."""
	frappe.only_for(_ACCOUNTS_ROLES)
	con = frappe.get_doc("CFDI Recibido Concepto", concepto_name)
	cfdi = frappe.db.get_value("CFDI Recibido", con.parent, ["company", "fm_expense_claim"], as_dict=True)
	_validate_expense_account(account, cfdi.company)
	frappe.db.set_value("CFDI Recibido Concepto", concepto_name, "expense_account", account)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste la cuenta directa del concepto antes de devolver el estado de conciliación
	return {
		"ok": True,
		"reconciliation": get_reconciliation_status(cfdi.fm_expense_claim) if cfdi.fm_expense_claim else None,
	}


# --- Autorización de gastos sin CFDI y diferencias --------------------------------------------


@frappe.whitelist(methods=["POST"])
def accept_expense_without_cfdi(expense_claim: str, expense_claim_detail: str, account: str) -> dict:
	"""Contabilidad AUTORIZA un gasto sin CFDI y le asigna el tratamiento contable (cuenta no
	deducible). Se registra como Comment nativo atribuible. Solo roles de Contabilidad."""
	frappe.only_for(_ACCOUNTS_ROLES)
	ec = frappe.get_doc("Expense Claim", expense_claim)
	line = next((e for e in ec.expenses if e.name == expense_claim_detail), None)
	if not line:
		frappe.throw(_("El renglón {0} no existe en {1}.").format(expense_claim_detail, expense_claim))
	if _assigned_cfdis(expense_claim, line.name):
		frappe.throw(
			_("El renglón {0} tiene CFDI asignado; no requiere autorización sin comprobante.").format(
				line.idx
			)
		)
	_validate_expense_account(account, ec.company)
	_write_nocfdi_acceptance(ec, line.name, line.idx, line.expense_type, line.sanctioned_amount, account)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste la autorización de gasto sin CFDI antes de devolver el estado de conciliación
	return {"ok": True, "reconciliation": get_reconciliation_status(expense_claim)}


@frappe.whitelist(methods=["POST"])
def resolver_diferencia_sin_cfdi(expense_claim: str, expense_claim_detail: str, account: str) -> dict:
	"""DIVISIÓN ASISTIDA del renglón (mecanismo nativo): cuando el CFDI ampara menos que el gasto
	autorizado, reduce el renglón al importe del CFDI (la PI = CFDI exacto) y agrega un renglón nuevo
	por la diferencia, sin comprobante, con la cuenta que determine Contabilidad (no deducible). El
	importe total autorizado y el reembolso NO cambian; las dimensiones se conservan. Sin asientos
	adicionales ni modificación del core."""
	frappe.only_for(_ACCOUNTS_ROLES)
	ec = frappe.get_doc("Expense Claim", expense_claim)
	if ec.docstatus != 0:
		frappe.throw(_("La comprobación ya no está en borrador."))
	line = next((e for e in ec.expenses if e.name == expense_claim_detail), None)
	if not line:
		frappe.throw(_("El renglón {0} no existe en {1}.").format(expense_claim_detail, expense_claim))
	cfdis = _assigned_cfdis(expense_claim, line.name)
	if not cfdis:
		frappe.throw(_("El renglón {0} no tiene CFDI asignado.").format(line.idx))
	cfdi_total = sum(flt(c.total) for c in cfdis)
	diferencia = flt(line.sanctioned_amount) - cfdi_total
	if diferencia <= AMOUNT_TOLERANCE:
		frappe.throw(_("El renglón {0} no tiene diferencia por resolver.").format(line.idx))
	_validate_expense_account(account, ec.company)

	# Reduce el renglón original al importe amparado por el CFDI (PI = CFDI exacto).
	line.amount = cfdi_total
	line.sanctioned_amount = cfdi_total
	# Agrega el renglón de la diferencia (sin comprobante), conservando dimensiones y trazabilidad.
	nuevo = ec.append(
		"expenses",
		{
			"expense_type": line.expense_type,
			"amount": diferencia,
			"sanctioned_amount": diferencia,
			"expense_date": line.expense_date,
			"cost_center": line.cost_center,
			"project": line.project,
			"default_account": account,
			"description": _("Diferencia sin comprobante — deriva del gasto #{0} ({1})").format(
				line.idx, line.expense_type or ""
			),
		},
	)
	ec.save(ignore_permissions=True)
	_write_nocfdi_acceptance(ec, nuevo.name, nuevo.idx, nuevo.expense_type, diferencia, account)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste la división del renglón y su autorización antes de devolver el estado de conciliación
	return {"ok": True, "reconciliation": get_reconciliation_status(expense_claim)}


# --- Evaluación de renglones y estado de conciliación -----------------------------------------


def _evaluate_line(expense_claim: str, line) -> dict:
	"""Estado fiscal de un renglón (sin lanzar), con datos para la UI. Estados en español llano."""
	base = {
		"idx": line.idx,
		"row": line.name,
		"expense_type": line.expense_type,
		"sancionado": flt(line.sanctioned_amount),
		"supplier": "",
		"total_cfdi": 0.0,
		"diferencia": 0.0,
		"account": "",
		"cfdi_names": [],
		"taxes": [],
		"cost_center": line.cost_center or "",
		"project": line.project or "",
		"department": "",
		"has_cfdi": False,
	}
	cfdis = _assigned_cfdis(expense_claim, line.name)
	if cfdis:
		base["has_cfdi"] = True
		base["supplier"] = ", ".join(
			sorted({c.supplier_name for c in cfdis if c.supplier_name})
		) or ", ".join(sorted({c.supplier_rfc for c in cfdis if c.supplier_rfc}))
		base["total_cfdi"] = sum(flt(c.total) for c in cfdis)
		base["cfdi_names"] = [c.name for c in cfdis]
		base["department"] = next((c.department for c in cfdis if c.department), "")
		base["cost_center"] = next((c.cost_center for c in cfdis if c.cost_center), base["cost_center"])
		base["project"] = next((c.project for c in cfdis if c.project), base["project"])
		cuentas, sin_cuenta = set(), 0
		for c in cfdis:
			base["taxes"].extend(_tax_summary(c.impuestos_json))
			for con in _concepto_rows(c.name):
				if con.expense_account:
					cuentas.add(con.expense_account)
				else:
					sin_cuenta += 1
		base["account"] = ", ".join(sorted(cuentas))
		if sin_cuenta:
			return {**base, "estado": _("Falta asignar cuenta contable"), "ok": False, "needs_account": True}
		base["diferencia"] = flt(line.sanctioned_amount) - base["total_cfdi"]
		if base["total_cfdi"] - flt(line.sanctioned_amount) > AMOUNT_TOLERANCE:
			return {
				**base,
				"estado": _("El comprobante excede el gasto autorizado"),
				"ok": False,
				"exceeds": True,
			}
		if base["diferencia"] > AMOUNT_TOLERANCE:
			return {
				**base,
				"estado": _("Diferencia sin comprobante por resolver"),
				"ok": False,
				"has_difference": True,
			}
		estados_pi = [
			frappe.db.get_value("Purchase Invoice", c.purchase_invoice, "docstatus")
			if c.purchase_invoice
			else None
			for c in cfdis
		]
		if any(ds is None for ds in estados_pi):
			return {
				**base,
				"estado": _("Revisado"),
				"ok": False,
				"pending_draft": True,
			}
		if any(ds == 0 for ds in estados_pi):
			return {
				**base,
				"estado": _("Factura en borrador — por autorizar"),
				"ok": False,
				"pending_post": True,
			}
		return {**base, "estado": _("Conciliado"), "ok": True}

	# Renglón sin CFDI → requiere AUTORIZACIÓN expresa para el importe vigente.
	acc = _nocfdi_acceptance(expense_claim, line.name)
	base["account"] = (acc["account"] if acc else "") or (line.default_account or "")
	if acc and abs(acc["amount"] - flt(line.sanctioned_amount)) <= AMOUNT_TOLERANCE:
		return {
			**base,
			"estado": _("Autorizado sin comprobante"),
			"ok": True,
			"accepted": True,
			"accepted_by": acc["by"],
		}
	if acc:
		return {
			**base,
			"estado": _("Autorización desfasada (cambió el importe)"),
			"ok": False,
			"can_accept": True,
		}
	return {**base, "estado": _("Sin comprobante — por autorizar"), "ok": False, "can_accept": True}


@frappe.whitelist()
def get_reconciliation_status(expense_claim: str) -> dict:
	"""Estado completo para la interfaz: resumen superior, renglones, comprobantes sin asignar y los
	habilitadores de las acciones (generar borrador / autorizar y contabilizar / listo para enviar)."""
	ec = frappe.get_doc("Expense Claim", expense_claim)
	cfg = get_expense_fiscal_config(ec.company)
	config_ok = bool(cfg["control_account"] and cfg["payable_account"])
	rows = [_evaluate_line(expense_claim, line) for line in ec.expenses]
	unassigned = [
		{"name": c.name, "supplier": c.supplier_name or c.supplier_rfc or c.name, "total": flt(c.total)}
		for c in _unassigned_cfdis(expense_claim)
	]
	lines = [
		{"row": r["row"], "idx": r["idx"], "expense_type": r["expense_type"], "sancionado": r["sancionado"]}
		for r in rows
	]

	autorizado = sum(r["sancionado"] for r in rows)
	respaldado = sum(r["total_cfdi"] for r in rows if r["has_cfdi"])
	impuestos = sum(t["importe"] for r in rows for t in r["taxes"] if t["tipo"] == "Traslado")
	# "Por resolver" cuenta solo gastos PENDIENTES DE REVISIÓN (falta cuenta, diferencia, excede,
	# sin comprobante por autorizar) + comprobantes sin asignar. NO cuenta los ya revisados que solo
	# esperan generar/contabilizar la factura (pending_draft / pending_post).
	pendientes = sum(
		1
		for r in rows
		if r.get("needs_account") or r.get("has_difference") or r.get("exceeds") or r.get("can_accept")
	) + len(unassigned)

	bloqueos = (
		any(
			r.get("needs_account") or r.get("has_difference") or r.get("exceeds") or r.get("can_accept")
			for r in rows
		)
		or bool(unassigned)
		or not config_ok
	)
	can_generate_draft = not bloqueos and any(r.get("pending_draft") for r in rows)
	can_post = not bloqueos and any(r.get("pending_post") for r in rows)
	candado_ok = config_ok and not unassigned and all(r["ok"] for r in rows)

	return {
		"rows": rows,
		"unassigned": unassigned,
		"lines": lines,
		"overview": {
			"autorizado": autorizado,
			"respaldado": respaldado,
			"impuestos": impuestos,
			"pendientes": pendientes,
		},
		"config_ok": config_ok,
		"config": cfg,
		"can_generate_draft": can_generate_draft,
		"can_post": can_post,
		"candado_ok": candado_ok,
	}


@frappe.whitelist()
def get_cfdi_fiscal_detail(cfdi_recibido: str) -> dict:
	"""Detalle de un CFDI para el sub-diálogo de revisión de cuentas: proveedor, impuestos reales,
	dimensiones heredadas y, por concepto, su cuenta actual y la cuenta SUGERIDA por el motor."""
	doc = frappe.get_doc("CFDI Recibido", cfdi_recibido)
	conceptos = [
		{
			"name": c.name,
			"description": c.description or "",
			"amount": flt(c.amount),
			"account": c.expense_account or "",
			"suggested": _suggested_account(doc, c),
		}
		for c in doc.conceptos
	]
	return {
		"cfdi": doc.name,
		"company": doc.company,
		"supplier_name": doc.supplier_name or doc.supplier_rfc or "",
		"department": doc.department or "",
		"cost_center": doc.cost_center or "",
		"project": doc.project or "",
		"taxes": _tax_summary(doc.impuestos_json),
		"conceptos": conceptos,
	}


# --- Generación (borrador) y contabilización (autorización conjunta) --------------------------


@frappe.whitelist(methods=["POST"])
def generate_purchase_invoices_draft(expense_claim: str) -> dict:
	"""Genera las Purchase Invoice en BORRADOR (sin contabilizar) de los CFDI asignados que aún no
	tengan factura. Cada PI corresponde exactamente a su CFDI. Reutiliza el builder validado."""
	from facturacion_mexico.cfdi_recibidos.services.purchase_invoice_builder import build_purchase_invoice

	frappe.only_for(_ACCOUNTS_ROLES)
	validate_expense_fiscal_config(frappe.db.get_value("Expense Claim", expense_claim, "company"))
	generated = []
	for c in _assigned_cfdis(expense_claim):
		pi = c.purchase_invoice
		# Una PI CANCELADA referida en el CFDI no cuenta como vigente: se genera una nueva.
		if pi and frappe.db.get_value("Purchase Invoice", pi, "docstatus") == 2:
			pi = None
		if not pi:
			pi = build_purchase_invoice(c.name)["purchase_invoice"]
		generated.append(
			{
				"cfdi": c.name,
				"purchase_invoice": pi,
				"docstatus": frappe.db.get_value("Purchase Invoice", pi, "docstatus"),
			}
		)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste las PI en borrador generadas para conservar el avance del lote
	return {"generated": generated, "reconciliation": get_reconciliation_status(expense_claim)}


@frappe.whitelist(methods=["POST"])
def post_purchase_invoices(expense_claim: str) -> dict:
	"""Autoriza y CONTABILIZA (Submit) en bloque todas las Purchase Invoice en borrador de la
	comprobación, sin abrir cada una. Las PI quedan Is Paid contra la cuenta de control."""
	frappe.only_for(_ACCOUNTS_ROLES)
	posted = []
	for c in _assigned_cfdis(expense_claim):
		if not c.purchase_invoice:
			continue
		pidoc = frappe.get_doc("Purchase Invoice", c.purchase_invoice)
		if pidoc.docstatus == 2:
			continue  # PI cancelada: se ignora (se regenera al preparar registros)
		if pidoc.docstatus == 0:
			pidoc.submit()
		posted.append({"purchase_invoice": pidoc.name, "docstatus": pidoc.docstatus})
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste las PI contabilizadas para conservar el avance del lote
	return {"posted": posted, "reconciliation": get_reconciliation_status(expense_claim)}


# --- Candado + redirección contable (before_submit del Expense Claim) --------------------------


def on_expense_claim_before_submit(doc, method=None):
	"""Candado fiscal + redirección contable. Bloquea la contabilización si queda algo sin resolver.
	Si pasa, redirige a la cuenta de CONTROL los renglones con CFDI (netean contra las PIs) y conserva
	la cuenta autorizada en los renglones sin comprobante. No se tocan los tipos de gasto."""
	cfg = validate_expense_fiscal_config(doc.company)
	control = cfg["control_account"]

	problemas = []
	for line in doc.expenses:
		r = _evaluate_line(doc.name, line)
		if not r["ok"]:
			problemas.append(
				_("Renglón {0} [{1}]: {2}.").format(line.idx, line.expense_type or "—", r["estado"])
			)
	if _unassigned_cfdis(doc.name):
		problemas.append(_("Hay comprobantes sin asignar a un renglón."))

	if problemas:
		frappe.throw(
			_("Candado fiscal — no se puede contabilizar la comprobación:")
			+ "<br>• "
			+ "<br>• ".join(problemas),
			title=_("Candado fiscal de comprobación de gastos"),
		)

	for line in doc.expenses:
		if _assigned_cfdis(doc.name, line.name):
			line.default_account = control
			continue
		acc = _nocfdi_acceptance(doc.name, line.name)
		if acc and acc["account"]:
			line.default_account = acc["account"]


# --- Procesamiento de los XML adjuntos (mecanismo nativo de adjuntos) --------------------------


def _read_file_bytes(file_url: str) -> bytes:
	f = frappe.get_doc("File", {"file_url": file_url})
	content = f.get_content()
	return content.encode("utf-8") if isinstance(content, str) else content


@frappe.whitelist(methods=["POST"])
def ingest_xml_batch(expense_claim: str, file_urls: str | list) -> dict:
	"""Ingiere una lista de XML (por file_url de adjuntos existentes) a CFDI Recibido (reusa el servicio
	nativo), los incorpora al pool de la comprobación y, como ayuda, los asigna por importe. NO vuelve
	a adjuntar nada. Un archivo inválido no aborta el lote."""
	import json as _json

	from facturacion_mexico.cfdi_recibidos.services.xml_ingestion import ingest_xml

	if isinstance(file_urls, str):
		file_urls = _json.loads(file_urls)
	ec = frappe.get_doc("Expense Claim", expense_claim)
	ingested = []
	for url in file_urls:
		name = url.split("/")[-1]
		try:
			res = ingest_xml(_read_file_bytes(url), ec.company, file_name=name)
		except Exception as e:  # un archivo malo no debe abortar el lote
			ingested.append({"file": name, "status": "Error", "message": str(e)[:160], "cfdi": None})
			continue
		cfdi = res.get("cfdi_recibido")
		asignado = _attach_and_match(ec, cfdi) if cfdi else False
		ingested.append(
			{
				"file": name,
				"status": res.get("status"),
				"uuid": res.get("uuid"),
				"cfdi": cfdi,
				"asignado": asignado,
			}
		)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit - persiste los CFDI ya ingeridos para no perderlos si el request falla después
	return {"ingested": ingested, "reconciliation": get_reconciliation_status(expense_claim)}


@frappe.whitelist()
def process_attached_xmls(expense_claim: str) -> dict:
	"""Procesa los XML YA ADJUNTOS al Expense Claim (adjuntos nativos): descubre los .xml, ingiere los
	que falten y los incorpora al pool (asignando por importe como ayuda). No duplica archivos."""
	attachments = frappe.get_all(
		"File",
		filters={"attached_to_doctype": "Expense Claim", "attached_to_name": expense_claim},
		fields=["file_name", "file_url"],
	)
	xml_urls = [f.file_url for f in attachments if (f.file_name or "").lower().endswith(".xml")]
	if not xml_urls:
		return {"ingested": [], "sin_xml": True, "reconciliation": get_reconciliation_status(expense_claim)}
	return ingest_xml_batch(expense_claim, xml_urls)
