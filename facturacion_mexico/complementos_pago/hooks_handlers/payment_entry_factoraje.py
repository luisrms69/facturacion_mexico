"""Factoraje financiero — lógica de Payment Entry.

Reutiliza íntegramente el Payment Entry nativo. NO crea Journal Entries, NO genera movimientos
bancarios artificiales y NO altera el mecanismo de reclasificación de IVA.

Comportamiento (hook `before_validate`, para que `set_missing_values` recalcule divisa/tipo tras fijar
la cuenta):

- Operación NO factoraje (`fm_es_factoraje` apagado) → no se toca nada (sin efectos colaterales).
- Factoraje por **transferencia** (forma SAT ≠ 17) → se conserva el funcionamiento bancario nativo
  (`paid_to` = banco). No se modifica.
- Factoraje por **compensación (forma SAT 17)** → se carga automáticamente como `paid_to` la
  **cuenta de intereses de factoraje configurada por empresa**
  (`Facturacion Mexico Company Settings.fm_cuenta_intereses_factoraje`), validando que:
    * exista configuración para la empresa del PE,
    * la cuenta pertenezca a esa empresa,
    * sea una cuenta de **gasto** (`root_type = Expense`) y no sea de grupo.
  El operador **no** puede sustituir arbitrariamente esa cuenta: se fuerza el valor configurado.

El receptor fiscal del REP = factor se resuelve en el generador del complemento
(`complementos_pago/api.py`), reutilizando el mecanismo de receptor alternativo existente.
"""

import re

import frappe
from frappe import _

_PREFIJO_FORMA = re.compile(r"^(\d{2})\b")
FORMA_COMPENSACION = "17"


def _forma_sat(mode_of_payment: str | None) -> str | None:
	"""Código SAT de forma de pago a partir del Mode of Payment 'NN Descripción'. None si no aplica."""
	if not mode_of_payment:
		return None
	m = _PREFIJO_FORMA.match(mode_of_payment.strip())
	return m.group(1) if m else None


def _cuenta_intereses_empresa(company: str) -> str:
	"""Cuenta de intereses de factoraje configurada para la empresa. Valida existencia y naturaleza."""
	cuenta = frappe.db.get_value(
		"Facturacion Mexico Company Settings", {"company": company}, "fm_cuenta_intereses_factoraje"
	)
	if not cuenta:
		frappe.throw(
			_(
				"Factoraje por compensación (17): la empresa {0} no tiene configurada la "
				"'Cuenta de Intereses de Factoraje' en Facturacion Mexico Company Settings."
			).format(company),
			title=_("Configuración de Factoraje Faltante"),
		)

	acc = frappe.db.get_value("Account", cuenta, ["company", "root_type", "is_group"], as_dict=True)
	if not acc:
		frappe.throw(_("La cuenta de intereses de factoraje {0} no existe.").format(cuenta))
	if acc.company != company:
		frappe.throw(
			_("La cuenta de intereses de factoraje {0} no pertenece a la empresa {1}.").format(
				cuenta, company
			)
		)
	if acc.is_group:
		frappe.throw(
			_("La cuenta de intereses de factoraje {0} es de grupo; use una cuenta hoja.").format(cuenta)
		)
	if acc.root_type != "Expense":
		frappe.throw(
			_(
				"La cuenta de intereses de factoraje {0} debe ser de gasto (root_type=Expense); "
				"actualmente es {1}."
			).format(cuenta, acc.root_type)
		)
	return cuenta


def aplicar_cuenta_factoraje(doc, method=None):
	"""before_validate: aplica la cuenta de intereses en la compensación de factoraje.

	Idempotente y acotado: solo actúa si `fm_es_factoraje` está activo y la operación es un cobro
	(Receive). Fuera de factoraje no tiene ningún efecto (comportamiento de compensaciones ajenas
	al factoraje intacto)."""
	if not doc.get("fm_es_factoraje"):
		return

	# Factor obligatorio a nivel servidor (además del mandatory_depends_on de la UI)
	if not doc.get("fm_factor"):
		frappe.throw(
			_("Factoraje: debe indicar el Factor (receptor fiscal del REP)."),
			title=_("Factor Requerido"),
		)

	if doc.get("payment_type") != "Receive":
		return

	forma = _forma_sat(doc.get("mode_of_payment"))
	if forma != FORMA_COMPENSACION:
		# Transferencia u otra forma: se conserva el banco nativo. No se toca paid_to.
		return

	cuenta = _cuenta_intereses_empresa(doc.company)

	# Forzar la cuenta configurada (el operador no la sustituye). Limpiar divisa/tipo para que
	# el flujo nativo (set_missing_values) los recalcule a partir de la nueva cuenta.
	if doc.get("paid_to") != cuenta:
		if doc.get("paid_to"):
			frappe.msgprint(
				_(
					"Factoraje por compensación: la cuenta de destino se fija automáticamente en "
					"la cuenta de intereses configurada ({0})."
				).format(cuenta),
				indicator="blue",
				alert=True,
			)
		doc.paid_to = cuenta
		doc.paid_to_account_currency = None
		doc.paid_to_account_type = None
