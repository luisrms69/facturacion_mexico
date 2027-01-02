import json
import re
from datetime import date, datetime

import frappe
from frappe import _
from frappe.utils import flt, now_datetime
from frappe.utils.file_manager import save_file

# ---------------------------------------------------------------------------
# Bloque 3B — Creación manual de Complemento Pago MX desde Payment Entry
# ---------------------------------------------------------------------------


@frappe.whitelist()
def crear_complemento_pago_desde_pe(payment_entry_name: str) -> dict:
	"""
	Crea Complemento Pago MX en borrador desde un Payment Entry PPD.

	Solo llena la cabecera básica. Los documentos_relacionados se llenan en Bloque 3C.

	Args:
		payment_entry_name: Nombre del Payment Entry (ej. ACC-PAY-2026-00001)

	Returns:
		dict con complemento_name y mensaje
	"""
	pe = frappe.get_doc("Payment Entry", payment_entry_name)

	# --- Validaciones previas ---
	if pe.docstatus != 1:
		frappe.throw(_("El Payment Entry debe estar enviado (docstatus=1)."))

	if pe.get("fm_complemento_pago"):
		frappe.throw(
			_("Este Payment Entry ya tiene un Complemento de Pago: {0}").format(pe.fm_complemento_pago)
		)

	if pe.payment_type != "Receive":
		frappe.throw(_("Solo se generan complementos para pagos de tipo Receive (cobro)."))

	# --- Verificar que exista al menos una SI PPD timbrada ---
	si_ppd = _obtener_si_ppd_validas(pe)
	if not si_ppd:
		frappe.throw(
			_(
				"No hay facturas PPD timbradas válidas referenciadas en este Payment Entry. Verificar que fm_es_ppd=1 y fm_fiscal_status=TIMBRADO."
			)
		)

	# --- Obtener forma de pago SAT desde mode_of_payment ---
	forma_pago_sat = _resolver_forma_pago_sat(pe.get("mode_of_payment"))

	# --- Crear complemento ---
	complemento = frappe.new_doc("Complemento Pago MX")
	complemento.payment_entry = pe.name
	complemento.company = pe.company
	complemento.customer = pe.party if pe.party_type == "Customer" else None
	complemento.status = "Pendiente"

	complemento.fecha_pago = pe.posting_date
	complemento.forma_pago_p = forma_pago_sat
	complemento.monto_p = flt(pe.paid_amount)
	complemento.moneda_p = _get_currency(pe)

	# TipoCambioP = MonedaP→MXN (Receive: target_exchange_rate). None cuando MonedaP == MXN.
	complemento.tipo_cambio_p = _tipo_cambio_p(
		complemento.moneda_p, flt(pe.get("target_exchange_rate")) or 1.0
	)

	complemento.fm_creation_source = "Timbrado directo"

	# num_operacion — referencia bancaria opcional
	if pe.get("reference_no"):
		complemento.num_operacion = pe.reference_no

	# --- Llenar documentos_relacionados ---
	_llenar_documentos_relacionados(complemento, pe)

	# --- Llenar detalles_impuestos ---
	_llenar_detalles_impuestos(complemento, pe)

	# --- Modelo canónico: un único nodo Pago en `pagos` (pago_idx=1) espejo de los escalares ---
	complemento.append(
		"pagos",
		{
			"pago_idx": 1,
			"fecha_pago": complemento.fecha_pago,
			"forma_pago_p": complemento.forma_pago_p,
			"moneda_p": complemento.moneda_p,
			"tipo_cambio_p": complemento.tipo_cambio_p,
			"monto_p": complemento.monto_p,
			"num_operacion": complemento.num_operacion,
			"payment_entry": pe.name,
		},
	)

	# ignore_mandatory: folio_fiscal se asigna tras el timbrado con el PAC.
	# No puede llenarse antes — es el UUID del CFDI timbrado.
	complemento.insert(ignore_permissions=True, ignore_mandatory=True)

	# --- Actualizar Payment Entry ---
	frappe.db.set_value(
		"Payment Entry",
		pe.name,
		{
			"fm_complemento_pago": complemento.name,
			"fm_require_complement": 1,
			"fm_complement_generated": 1,
		},
	)

	frappe.logger().info(f"Complemento {complemento.name} creado para PE {pe.name}")
	return {"complemento_name": complemento.name}


_PATRON_MOP_SAT = re.compile(r"^(\d{2}) (?![-\s]).+$")


def _resolver_forma_pago_sat(mode_of_payment: str | None) -> str:
	"""Resuelve el código SAT de Forma de Pago desde un Mode of Payment del fixture del app.

	Formato estándar del app: "NN Descripción" (sin guion).
	Ejemplos: "03 Transferencia electrónica de fondos", "99 Por definir".

	Validaciones en orden:
	1. mode_of_payment no vacío
	2. Mode of Payment existe en BD
	3. Mode of Payment está habilitado
	4. Nombre cumple patrón estricto ^(\\d{2})\\s+.+$ (dos dígitos + espacio + descripción)
	5. Código extraído existe en DocType 'Forma Pago SAT'

	Sin fallback. Sin inferencia. Falla explícitamente si el MoP no
	corresponde al catálogo SAT (ej: Cash, Wire Transfer, Check).
	"""
	if not mode_of_payment:
		frappe.throw(
			_(
				"El Payment Entry no tiene Forma de Pago configurada. Configure un modo de pago del catálogo SAT antes de crear el complemento."
			),
			frappe.ValidationError,
			title=_("Forma de Pago Faltante"),
		)

	enabled = frappe.db.get_value("Mode of Payment", mode_of_payment, "enabled")
	if enabled is None:
		frappe.throw(
			_("El modo de pago '{0}' no existe en el sistema.").format(mode_of_payment),
			frappe.ValidationError,
			title=_("Modo de Pago No Encontrado"),
		)
	if not enabled:
		frappe.throw(
			_(
				"El modo de pago '{0}' está deshabilitado. Seleccione un modo de pago del catálogo SAT activo."
			).format(mode_of_payment),
			frappe.ValidationError,
			title=_("Modo de Pago Deshabilitado"),
		)

	match = _PATRON_MOP_SAT.match(mode_of_payment)
	if not match:
		frappe.throw(
			_(
				"El modo de pago '{0}' no corresponde al catálogo SAT. Use un modo de pago con formato 'NN Descripción' (ejemplo: '03 Transferencia electrónica de fondos')."
			).format(mode_of_payment),
			frappe.ValidationError,
			title=_("Modo de Pago No Compatible con SAT"),
		)

	codigo = match.group(1)

	if not frappe.db.exists("Forma Pago SAT", codigo):
		frappe.throw(
			_(
				"El código '{0}' extraído del modo de pago '{1}' no existe en el catálogo SAT de Forma de Pago. Verifique la configuración del modo de pago."
			).format(codigo, mode_of_payment),
			frappe.ValidationError,
			title=_("Código SAT No Válido"),
		)

	return codigo


def _obtener_si_ppd_validas(pe) -> list:
	"""Retorna las SI PPD timbradas válidas referenciadas en el PE."""
	validas = []
	for ref in pe.get("references", []):
		if ref.reference_doctype != "Sales Invoice":
			continue
		if flt(ref.allocated_amount) <= 0:
			continue
		si = frappe.db.get_value(
			"Sales Invoice",
			ref.reference_name,
			["fm_es_ppd", "fm_fiscal_status", "fm_factura_fiscal_mx"],
			as_dict=True,
		)
		if not si:
			continue
		if si.fm_es_ppd == 1 and si.fm_fiscal_status == "TIMBRADO" and si.fm_factura_fiscal_mx:
			validas.append(ref.reference_name)
	return validas


def _get_currency(pe) -> str:
	"""Obtener moneda del pago."""
	return pe.get("paid_to_account_currency") or pe.get("paid_from_account_currency") or "MXN"


def _equivalencia_dr(moneda_dr: str, moneda_p: str, inv_rate_dr_to_mxn, pay_rate_p_to_mxn) -> float:
	"""EquivalenciaDR (SAT Pagos 2.0) = unidades de MonedaDR por 1 unidad de MonedaP.

	Equivale a (MonedaP→MXN) / (MonedaDR→MXN). Por regla SAT, si MonedaDR == MonedaP ⇒ 1.

	- inv_rate_dr_to_mxn: tipo de cambio de la factura = MonedaDR→MXN (Sales Invoice.conversion_rate).
	- pay_rate_p_to_mxn:  tipo de cambio del pago    = MonedaP→MXN (Receive: PE.target_exchange_rate).
	"""
	if (moneda_dr or "MXN") == (moneda_p or "MXN"):
		return 1.0
	inv = flt(inv_rate_dr_to_mxn) or 1.0
	pay = flt(pay_rate_p_to_mxn) or 1.0
	return round(pay / inv, 6)


def _tipo_cambio_p(moneda_p: str, pay_rate_p_to_mxn):
	"""TipoCambioP (SAT) = tipo de cambio de MonedaP respecto a MXN. Depende SOLO de MonedaP.

	None cuando MonedaP == MXN (SAT no lo exige). Para Receive, pay_rate = PE.target_exchange_rate."""
	if (moneda_p or "MXN") == "MXN":
		return None
	return round(flt(pay_rate_p_to_mxn) or 1.0, 6)


def _build_related_docs(comp, pago_idx=None):
	"""related_documents del payload FacturAPI para un nodo Pago (o todos si pago_idx=None).

	Filtra documentos_relacionados y detalles_impuestos por pago_idx (agrupación multi-Pago)."""
	related = []
	for dr in comp.documentos_relacionados:
		if pago_idx is not None and int(dr.get("pago_idx") or 1) != pago_idx:
			continue
		taxes_payload = []
		for det in comp.detalles_impuestos:
			if det.documento_relacionado != dr.id_documento:
				continue
			if pago_idx is not None and int(det.get("pago_idx") or 1) != pago_idx:
				continue
			taxes_payload.append(
				{
					"base": round(flt(det.base_dr), 6),
					"type": _impuesto_sat_to_facturapi(det.impuesto),
					"rate": round(flt(det.tasa_cuota), 6),
					"factor": det.tipo_factor,
					"withholding": det.tipo_impuesto == "Retencion",
				}
			)
		related_doc = {
			"uuid": dr.id_documento,
			"folio_number": str(dr.folio) if dr.folio else "",
			"amount": round(flt(dr.imp_pagado), 2),
			"last_balance": round(flt(dr.imp_saldo_ant), 2),
			"installment": int(dr.num_parcialidad),
			"taxability": dr.objeto_imp_dr,
		}
		if taxes_payload:
			related_doc["taxes"] = taxes_payload
		related.append(related_doc)
	return related


def _resolver_receptor_complemento(comp) -> str:
	"""Resuelve el receptor FISCAL del complemento (puede diferir del cliente deudor).

	Reutiliza el mecanismo de receptor alternativo:
	- **Factoraje** (`Payment Entry.fm_es_factoraje` + `fm_factor`): el receptor del REP es el **factor**.
	  El cliente deudor y las referencias a sus facturas NO cambian.
	- **Venta Mostrador** (`Factura Fiscal Mexico.fm_facturar_venta_mostrador`): receptor 'VENTA MOSTRADOR'.
	Por defecto, el cliente del complemento (deudor).
	"""
	receptor_name = comp.customer
	if not comp.payment_entry:
		return receptor_name
	pe = frappe.get_doc("Payment Entry", comp.payment_entry)
	# Factoraje financiero: receptor fiscal = factor
	if pe.get("fm_es_factoraje") and pe.get("fm_factor"):
		receptor_name = pe.fm_factor
	# Venta Mostrador (excluyente; las SIs deben ser homogéneas)
	venta_mostrador_flags = set()
	for ref in pe.get("references", []):
		if ref.reference_doctype != "Sales Invoice":
			continue
		ffm_name = frappe.db.get_value("Sales Invoice", ref.reference_name, "fm_factura_fiscal_mx")
		if not ffm_name:
			continue
		flag = frappe.db.get_value("Factura Fiscal Mexico", ffm_name, "fm_facturar_venta_mostrador") or 0
		venta_mostrador_flags.add(int(flag))
	if len(venta_mostrador_flags) > 1:
		frappe.throw(
			_(
				"Las facturas de este pago tienen configuraciones de receptor distintas "
				"(mezcla de Venta Mostrador y cliente normal). Separe el pago."
			)
		)
	if venta_mostrador_flags == {1} and frappe.db.exists("Customer", "VENTA MOSTRADOR"):
		receptor_name = "VENTA MOSTRADOR"
	return receptor_name


@frappe.whitelist()
def timbrar_complemento_pago(complemento_name: str) -> dict:
	"""
	Timbra un Complemento Pago MX con FacturAPI.

	Usa el payload confirmado en implementación legacy (facturacion_mx):
	  complements[0].type = "pago"
	  complements[0].data[0] = { payment_form, currency, exchange, date, related_documents }

	Args:
		complemento_name: Nombre del Complemento Pago MX

	Returns:
		dict con uuid, folio_fiscal y mensaje
	"""
	from facturacion_mexico.facturacion_fiscal.api_client import get_facturapi_client

	comp = frappe.get_doc("Complemento Pago MX", complemento_name)

	# --- Validaciones previas ---
	if comp.status not in ("Pendiente", "Error"):
		frappe.throw(_("El complemento ya fue timbrado o cancelado. Estado: {0}").format(comp.status))
	if comp.uuid_sat or comp.folio_fiscal:
		frappe.throw(_("El complemento ya tiene UUID/folio fiscal. No se puede timbrar de nuevo."))
	if not comp.payment_entry:
		frappe.throw(_("El complemento no está ligado a un Payment Entry."))
	if not comp.forma_pago_p:
		frappe.throw(_("Falta Forma de Pago SAT (forma_pago_p)."))
	if not comp.moneda_p:
		frappe.throw(_("Falta Moneda (moneda_p)."))
	if not comp.fecha_pago:
		frappe.throw(_("Falta Fecha de Pago (fecha_pago)."))
	if not flt(comp.monto_p) > 0:
		frappe.throw(_("El monto del pago debe ser mayor a cero."))
	if not comp.documentos_relacionados:
		frappe.throw(_("El complemento no tiene documentos relacionados. Ejecutar Bloque 3C primero."))
	for dr in comp.documentos_relacionados:
		if dr.objeto_imp_dr == "02" and not comp.detalles_impuestos:
			frappe.throw(
				_("Faltan detalles de impuestos para documento {0} con objeto_imp_dr=02.").format(
					dr.id_documento
				)
			)

	# --- Datos del cliente (receptor fiscal; puede diferir del deudor) ---
	receptor_name = _resolver_receptor_complemento(comp)
	customer_data = _build_customer_data(receptor_name, comp.company)

	# --- Construir data[] de Pago (modelo canónico `pagos`; fallback legacy a escalares) ---
	# Cada nodo Pago aporta un elemento en complements[].data con sus propios related_documents
	# (agrupados por pago_idx). FacturAPI admite múltiples pagos en data[].
	pagos_data = []
	if comp.pagos:
		for pg in sorted(comp.pagos, key=lambda r: int(r.pago_idx or 1)):
			pagos_data.append(
				{
					"payment_form": str(pg.forma_pago_p),
					"currency": str(pg.moneda_p),
					"exchange": round(flt(pg.tipo_cambio_p or 1), 6),
					"date": str(pg.fecha_pago),
					"related_documents": _build_related_docs(comp, int(pg.pago_idx or 1)),
				}
			)
	else:
		# Legacy: sin filas `pagos` → un único Pago desde los escalares del padre.
		pagos_data.append(
			{
				"payment_form": str(comp.forma_pago_p),
				"currency": str(comp.moneda_p),
				"exchange": round(flt(comp.tipo_cambio_p or 1), 6),
				"date": str(comp.fecha_pago),
				"related_documents": _build_related_docs(comp, None),
			}
		)

	# --- Payload FacturAPI ---
	payload = {
		"type": "P",
		"customer": customer_data,
		"complements": [{"type": "pago", "data": pagos_data}],
	}

	frappe.logger().info(f"Complemento {complemento_name} — payload: {json.dumps(payload, default=str)}")

	# --- Llamar FacturAPI ---
	client = get_facturapi_client()
	request_ts = now_datetime()
	success = False
	response_data = {}
	error_msg = ""

	try:
		raw = client.create_invoice(payload)
		# _make_request devuelve {'success': bool, 'status_code': int, 'raw_response': dict}
		if isinstance(raw, dict) and not raw.get("success", True):
			raise Exception(raw.get("error") or "Error desconocido en FacturAPI")
		response_data = raw.get("raw_response", raw) if isinstance(raw, dict) else raw
		success = True
	except Exception as e:
		error_msg = str(e)
		frappe.log_error(
			f"Error timbrado complemento {complemento_name}: {error_msg}", "Timbrado Complemento"
		)

	# --- Crear Response Log ---
	log_name = _crear_response_log_complemento(
		complemento_name=complemento_name,
		payload=payload,
		response=response_data,
		success=success,
		error_msg=error_msg,
		request_ts=request_ts,
	)
	if log_name:
		frappe.db.set_value("Complemento Pago MX", complemento_name, "fm_ultimo_response_log", log_name)

	if not success:
		frappe.db.set_value("Complemento Pago MX", complemento_name, "status", "Error")
		frappe.throw(_("Error al timbrar: {0}").format(error_msg))

	# --- Guardar resultado ---
	stamp = response_data.get("stamp") or {}
	uuid = response_data.get("uuid") or stamp.get("uuid", "")
	folio = str(response_data.get("folio_number", ""))
	serie = response_data.get("series", "")
	facturapi_id = response_data.get("id", "")

	frappe.db.set_value(
		"Complemento Pago MX",
		complemento_name,
		{
			"uuid_sat": uuid,
			"folio_fiscal": uuid,
			"id_documento": uuid,
			"serie_folio": f"{serie}-{folio}" if serie and folio else folio,
			"fecha_folio_fiscal": (stamp.get("date") or now_datetime()),
			"facturapi_id": facturapi_id,
			"no_certificado_sat": stamp.get("sat_cert_number", ""),
			"pac_cert_sat": stamp.get("rfc_provider_cert_number", ""),
			"fecha_certificacion_sat": stamp.get("date") or now_datetime(),
			"fecha_timbrado": now_datetime(),
			"estatus_sat": "Vigente",
			"status": "Timbrado",
			**({"tipo_cambio_p": 1.0} if comp.moneda_p == "MXN" else {}),
		},
	)

	comp_submitted = frappe.get_doc("Complemento Pago MX", complemento_name)
	comp_submitted.submit()

	if frappe.db.get_value(
		"Facturacion Mexico Company Settings",
		{"company": comp_submitted.company},
		"download_files_default",
	):
		_attach_files_complemento(comp_submitted, facturapi_id, uuid)

	frappe.logger().info(f"Complemento {complemento_name} timbrado. UUID: {uuid}")
	return {"uuid": uuid, "folio_fiscal": uuid, "serie_folio": f"{serie}-{folio}"}


@frappe.whitelist()
def cancelar_complemento_pago(complemento_name: str, motivo: str = "02") -> dict:
	"""
	Cancela un Complemento Pago MX timbrado con FacturAPI.

	Args:
		complemento_name: Nombre del Complemento Pago MX
		motivo: Código motivo SAT ("02" por default)

	Returns:
		dict con nuevo status y mensaje
	"""
	from facturacion_mexico.facturacion_fiscal.api_client import get_facturapi_client

	comp = frappe.get_doc("Complemento Pago MX", complemento_name)

	if comp.status != "Timbrado":
		frappe.throw(
			_("Solo se pueden cancelar complementos en estado Timbrado. Estado actual: {0}").format(
				comp.status
			)
		)
	if not comp.uuid_sat:
		frappe.throw(_("El complemento no tiene UUID SAT. No se puede cancelar."))
	if not comp.facturapi_id:
		frappe.throw(_("El complemento no tiene ID de FacturAPI. No se puede cancelar automáticamente."))

	client = get_facturapi_client()
	request_ts = now_datetime()
	success = False
	response_data = {}
	error_msg = ""

	try:
		raw = client.cancel_invoice(comp.facturapi_id, motivo)
		if isinstance(raw, dict) and not raw.get("success", True):
			raise Exception(raw.get("error") or "Error desconocido en FacturAPI")
		response_data = raw.get("raw_response", raw) if isinstance(raw, dict) else raw
		success = True
	except Exception as e:
		error_msg = str(e)
		frappe.log_error(
			f"Error cancelación complemento {complemento_name}: {error_msg}", "Cancelación Complemento"
		)

	# --- Crear Response Log ---
	log_name = None
	try:
		log = frappe.new_doc("FacturAPI Response Log")
		log.operation_type = "Cancelación Complemento Pago"
		log.complemento_pago_mx = complemento_name
		log.request_id = f"CANCEL-{complemento_name}-{frappe.generate_hash(length=6)}"
		log.request_timestamp = request_ts
		log.request_payload = json.dumps(
			{"invoice_id": comp.facturapi_id, "motive": motivo}, ensure_ascii=False
		)
		log.success = 1 if success else 0
		log.facturapi_response = (
			json.dumps(response_data, default=str, ensure_ascii=False) if response_data else ""
		)
		if not success:
			log.error_message = error_msg
		log.insert(ignore_permissions=True)
		log_name = log.name
	except Exception as le:
		frappe.log_error(
			f"Error creando response log cancelación: {le}", "Response Log Cancelación Complemento"
		)

	if not success:
		frappe.db.set_value("Complemento Pago MX", complemento_name, "status", "Error")
		frappe.throw(_("Error al cancelar: {0}").format(error_msg))

	nuevo_status, nuevo_estatus_sat = _interpretar_respuesta_cancelacion(response_data)
	_aplicar_cancelacion(complemento_name, comp.payment_entry, nuevo_status, nuevo_estatus_sat, log_name)

	frappe.logger().info(f"Complemento {complemento_name} cancelado. Status: {nuevo_status}")
	return {"status": nuevo_status, "cancellation_status": response_data.get("cancellation_status", "")}


@frappe.whitelist()
def revisar_estatus_cancelacion_complemento(complemento_name: str) -> dict:
	"""Consulta FacturAPI para actualizar estado de cancelación pendiente."""
	from facturacion_mexico.facturacion_fiscal.api_client import get_facturapi_client

	comp = frappe.get_doc("Complemento Pago MX", complemento_name)

	if comp.status != "Pendiente Cancelación":
		frappe.throw(
			_("Solo aplica para complementos en estado Pendiente Cancelación. Estado actual: {0}").format(
				comp.status
			)
		)
	if not comp.facturapi_id:
		frappe.throw(_("El complemento no tiene ID de FacturAPI."))

	client = get_facturapi_client()
	request_ts = now_datetime()
	success = False
	response_data = {}
	error_msg = ""

	try:
		raw = client.get_invoice(comp.facturapi_id)
		response_data = raw.get("raw_response", raw) if isinstance(raw, dict) else raw
		success = True
	except Exception as e:
		error_msg = str(e)
		frappe.log_error(
			f"Error consulta estatus {complemento_name}: {error_msg}", "Consulta Estatus Complemento"
		)

	# --- Response Log ---
	log_name = None
	try:
		log = frappe.new_doc("FacturAPI Response Log")
		log.operation_type = "Consulta Estado Complemento Pago"
		log.complemento_pago_mx = complemento_name
		log.request_id = f"STATUS-{complemento_name}-{frappe.generate_hash(length=6)}"
		log.request_timestamp = request_ts
		log.request_payload = json.dumps({"invoice_id": comp.facturapi_id}, ensure_ascii=False)
		log.success = 1 if success else 0
		log.facturapi_response = (
			json.dumps(response_data, default=str, ensure_ascii=False) if response_data else ""
		)
		if not success:
			log.error_message = error_msg
		log.insert(ignore_permissions=True)
		log_name = log.name
	except Exception as le:
		frappe.log_error(f"Error creando response log consulta: {le}", "Response Log Consulta Complemento")

	if not success:
		frappe.throw(_("Error al consultar estado: {0}").format(error_msg))

	nuevo_status, nuevo_estatus_sat = _interpretar_respuesta_cancelacion(response_data)
	_aplicar_cancelacion(complemento_name, comp.payment_entry, nuevo_status, nuevo_estatus_sat, log_name)

	frappe.logger().info(f"Estatus {complemento_name} revisado. Status: {nuevo_status}")
	return {"status": nuevo_status}


@frappe.whitelist()
def action_send_email_complemento(complemento_name: str, to: str | None = None) -> dict:
	"""Envía el Complemento de Pago por email via FacturAPI. Equivalente al botón en FFM."""
	comp = frappe.get_doc("Complemento Pago MX", complemento_name)
	frappe.has_permission(doctype="Complemento Pago MX", ptype="write", doc=comp, throw=True)

	if comp.status != "Timbrado":
		frappe.throw(
			_("Solo se puede enviar por email un complemento en estado Timbrado. Estado actual: {0}").format(
				comp.status
			)
		)
	if not comp.uuid_sat:
		frappe.throw(_("El complemento no está timbrado (no tiene UUID)."))
	if not comp.facturapi_id:
		frappe.throw(_("El complemento no tiene ID de FacturAPI."))

	# Resolución canónica: mismo criterio que Factura Fiscal Mexico (dirección principal del
	# Customer -> customer_email_fallback de Company Settings por comp.company). Usa el documento
	# como fuente de Customer/Company; no se consultan fuentes del Payment Entry ni del Customer.
	from facturacion_mexico.facturacion_fiscal.email_recipient import resolve_fiscal_recipient_email

	to_email = resolve_fiscal_recipient_email(
		customer=comp.customer,
		company=comp.company,
		to=to,
	)

	if not to_email:
		comp.add_comment("Comment", "No se envió complemento: no hay destinatario.")
		return {"sent": False, "reason": "no-recipient"}

	try:
		from facturacion_mexico.facturacion_fiscal.api_client import get_facturapi_client

		client = get_facturapi_client()
		client.send_invoice_email(comp.facturapi_id, to_email)
		comp.add_comment("Comment", f"Complemento enviado por email a: {to_email}")
		return {"sent": True, "to": to_email}
	except Exception as e:
		comp.add_comment("Comment", f"Error al enviar complemento por email: {e}")
		return {"sent": False, "error": str(e)}


@frappe.whitelist()
def descargar_archivos_complemento(complemento_name: str) -> dict:
	"""Descarga manual de PDF/XML — equivalente al botón en FFM."""
	comp = frappe.get_doc("Complemento Pago MX", complemento_name)
	if not comp.facturapi_id:
		frappe.throw(_("El complemento no tiene ID de FacturAPI."))
	_attach_files_complemento(comp, comp.facturapi_id, comp.uuid_sat or comp.name)
	return {"success": True}


def _attach_files_complemento(comp_doc, facturapi_id: str, uuid_sat: str):
	"""Descarga y adjunta PDF y XML del Complemento desde FacturAPI. Igual que FFM.
	Si falla la descarga no interrumpe el timbrado — solo registra el error."""
	from frappe.utils.file_manager import save_file

	from facturacion_mexico.facturacion_fiscal.api_client import get_facturapi_client

	try:
		client = get_facturapi_client()
		update = {}

		try:
			pdf_content = client.download_pdf(facturapi_id)
			filename_pdf = f"{comp_doc.name}_{uuid_sat}.pdf"
			file_doc = save_file(filename_pdf, pdf_content, comp_doc.doctype, comp_doc.name, is_private=1)
			update["pdf_file"] = file_doc.file_url
		except Exception as e:
			frappe.log_error(
				f"Error descargando PDF complemento {comp_doc.name}: {e}", "File Attachment Error"
			)

		try:
			xml_content = client.download_xml(facturapi_id)
			filename_xml = f"{comp_doc.name}_{uuid_sat}.xml"
			file_doc = save_file(
				filename_xml, xml_content.encode("utf-8"), comp_doc.doctype, comp_doc.name, is_private=1
			)
			update["xml_file"] = file_doc.file_url
		except Exception as e:
			frappe.log_error(
				f"Error descargando XML complemento {comp_doc.name}: {e}", "File Attachment Error"
			)

		if update:
			frappe.db.set_value("Complemento Pago MX", comp_doc.name, update)

	except Exception as e:
		frappe.log_error(
			f"Error adjuntando archivos complemento {comp_doc.name}: {e}", "File Attachment Error"
		)


def _interpretar_respuesta_cancelacion(response_data: dict) -> tuple:
	"""Devuelve (nuevo_status, nuevo_estatus_sat) según respuesta FacturAPI."""
	status_facturapi = response_data.get("status", "")
	cancellation_status = response_data.get("cancellation_status", "")

	if status_facturapi == "canceled" or cancellation_status == "accepted":
		return "Cancelado", "Cancelado"
	elif cancellation_status == "pending":
		return "Pendiente Cancelación", "Pendiente Cancelación"
	elif cancellation_status == "rejected":
		return "Timbrado", "Vigente"
	else:
		return "Pendiente Cancelación", "Pendiente Cancelación"


def _aplicar_cancelacion(
	complemento_name: str,
	payment_entry_name: str,
	nuevo_status: str,
	nuevo_estatus_sat: str,
	log_name: str | None = None,
):
	"""Aplica transición de estado + cancela DocType + libera PE si accepted."""
	update_fields = {"status": nuevo_status, "estatus_sat": nuevo_estatus_sat}
	if log_name:
		update_fields["fm_ultimo_response_log"] = log_name
	frappe.db.set_value("Complemento Pago MX", complemento_name, update_fields)

	if nuevo_status == "Cancelado":
		# Liberar PE primero para que Frappe no bloquee el cancel por link activo
		if payment_entry_name:
			frappe.db.set_value(
				"Payment Entry",
				payment_entry_name,
				{
					"fm_complemento_pago": "",
					"fm_complement_generated": 0,
					"fm_require_complement": 1,
				},
			)
		comp_doc = frappe.get_doc("Complemento Pago MX", complemento_name)
		comp_doc.flags.allow_fiscal_cancel = True
		comp_doc.cancel()


def _build_customer_data(customer_name: str, company: str) -> dict:
	"""Construye customer payload para FacturAPI desde Customer DocType."""
	if not customer_name:
		frappe.throw(_("El complemento no tiene cliente configurado."))

	customer = frappe.get_doc("Customer", customer_name)

	if not customer.tax_id:
		frappe.throw(_("El cliente {0} no tiene RFC configurado (tax_id).").format(customer_name))

	# Tax system desde fm_tax_regime (campo custom SAT) o tax_category como fallback
	tax_system = None
	fm_tax_regime = customer.get("fm_tax_regime") or ""
	if fm_tax_regime:
		# fm_tax_regime formato: "601 - General de Ley Personas Morales" → tomar código
		tax_system = fm_tax_regime.split(" - ")[0].strip()
	if not tax_system and customer.tax_category:
		tax_system = str(customer.tax_category)
	if not tax_system:
		frappe.throw(
			_("El cliente {0} no tiene régimen fiscal SAT configurado (fm_tax_regime).").format(customer_name)
		)

	# Email
	email = customer.email_id or ""
	if not email:
		contacts = frappe.get_all(
			"Contact",
			filters={"link_doctype": "Customer", "link_name": customer_name},
			fields=["email_id"],
			limit=1,
		)
		email = contacts[0].email_id if contacts else ""

	# Dirección principal — código postal obligatorio
	addresses = frappe.get_all(
		"Address",
		filters={"link_doctype": "Customer", "link_name": customer_name, "is_primary_address": 1},
		fields=["pincode", "city", "state", "country"],
		limit=1,
	)
	if not addresses or not addresses[0].pincode:
		frappe.throw(
			_("El cliente {0} no tiene dirección principal con código postal.").format(customer_name)
		)

	addr = addresses[0]
	return {
		"legal_name": customer.customer_name,
		"tax_id": customer.tax_id,
		"tax_system": tax_system,
		"email": email,
		"address": {"zip": addr.pincode},
	}


def _impuesto_sat_to_facturapi(impuesto_sat_code: str) -> str:
	"""Convierte código Impuesto SAT (001/002/003) al tipo FacturAPI (ISR/IVA/IEPS)."""
	mapping = {"001": "ISR", "002": "IVA", "003": "IEPS"}
	return mapping.get(str(impuesto_sat_code), str(impuesto_sat_code))


def _crear_response_log_complemento(
	complemento_name: str,
	payload: dict,
	response: dict,
	success: bool,
	error_msg: str,
	request_ts,
) -> str | None:
	"""Crea FacturAPI Response Log para operación de complemento. Retorna el nombre del log."""
	try:
		log = frappe.new_doc("FacturAPI Response Log")
		log.operation_type = "Timbrado Complemento Pago"
		log.complemento_pago_mx = complemento_name
		log.request_id = f"COMP-{complemento_name}-{frappe.generate_hash(length=6)}"
		log.request_timestamp = request_ts
		log.request_payload = json.dumps(payload, default=str, ensure_ascii=False)
		log.success = 1 if success else 0
		log.facturapi_response = json.dumps(response, default=str, ensure_ascii=False) if response else ""
		if not success:
			log.error_message = error_msg
		log.insert(ignore_permissions=True)
		return log.name
	except Exception as e:
		frappe.log_error(f"Error creando response log de complemento: {e}", "Response Log Complemento")
		return None


def _llenar_documentos_relacionados(complemento, pe):
	"""
	Agrega una fila en documentos_relacionados por cada SI PPD válida
	referenciada en el Payment Entry.

	Calcula:
	  imp_saldo_ant   = grand_total - pagos previos (excluye este PE)
	  imp_pagado      = allocated_amount del PE actual
	  imp_saldo_insoluto = imp_saldo_ant - imp_pagado
	  num_parcialidad = count(pagos previos) + 1
	"""
	for ref in pe.get("references", []):
		if ref.reference_doctype != "Sales Invoice":
			continue
		if flt(ref.allocated_amount) <= 0:
			continue

		si = frappe.db.get_value(
			"Sales Invoice",
			ref.reference_name,
			[
				"fm_es_ppd",
				"fm_fiscal_status",
				"fm_factura_fiscal_mx",
				"currency",
				"conversion_rate",
				"grand_total",
				"outstanding_amount",
			],
			as_dict=True,
		)
		if not si:
			continue
		if si.fm_es_ppd != 1 or si.fm_fiscal_status != "TIMBRADO":
			continue

		if not si.fm_factura_fiscal_mx:
			frappe.throw(
				_("La factura {0} no tiene Factura Fiscal Mexico vinculada.").format(ref.reference_name)
			)

		# UUID y serie/folio desde la FFM
		ffm = frappe.db.get_value(
			"Factura Fiscal Mexico",
			si.fm_factura_fiscal_mx,
			["fm_uuid", "serie", "folio", "fm_serie_folio"],
			as_dict=True,
		)
		if not ffm or not ffm.fm_uuid:
			frappe.throw(
				_("La Factura Fiscal Mexico {0} no tiene UUID. No se puede generar el complemento.").format(
					si.fm_factura_fiscal_mx
				)
			)

		# imp_saldo_ant: saldo antes del pago
		# ERPNext guarda en per.outstanding_amount el saldo DESPUÉS del pago,
		# así que: saldo_antes = allocated + outstanding
		imp_pagado = round(flt(ref.allocated_amount), 2)
		imp_saldo_insoluto = round(max(flt(ref.outstanding_amount), 0), 2)
		imp_saldo_ant = round(imp_pagado + imp_saldo_insoluto, 2)

		# num_parcialidad: posición de este PE en la lista de PEs de la SI
		pes_de_la_si = frappe.db.sql(
			"""
			SELECT DISTINCT per.parent
			FROM `tabPayment Entry Reference` per
			JOIN `tabPayment Entry` pe ON pe.name = per.parent
			WHERE per.reference_name = %s
			  AND per.reference_doctype = 'Sales Invoice'
			  AND pe.docstatus = 1
			ORDER BY pe.posting_date ASC, pe.creation ASC
			""",
			(ref.reference_name,),
			pluck="parent",
		)
		try:
			num_parcialidad = pes_de_la_si.index(pe.name) + 1
		except ValueError:
			num_parcialidad = len(pes_de_la_si) + 1

		# Objeto de impuesto: 02 si la SI tiene taxes, 01 si no
		tiene_taxes = frappe.db.count(
			"Sales Taxes and Charges",
			{"parent": ref.reference_name, "tax_amount": [">", 0]},
		)
		objeto_imp = "02" if tiene_taxes else "01"

		# Serie y folio por separado si están disponibles
		serie = ffm.serie or (
			ffm.fm_serie_folio.split("-")[0] if ffm.fm_serie_folio and "-" in ffm.fm_serie_folio else ""
		)
		folio = (
			str(ffm.folio)
			if ffm.folio
			else (
				ffm.fm_serie_folio.split("-")[-1] if ffm.fm_serie_folio and "-" in ffm.fm_serie_folio else ""
			)
		)

		complemento.append(
			"documentos_relacionados",
			{
				"id_documento": ffm.fm_uuid,
				"serie": serie,
				"folio": folio,
				"moneda_dr": si.currency or "MXN",
				# EquivalenciaDR SAT = MonedaDR por MonedaP (no es el conversion_rate de la factura).
				"equivalencia_dr": _equivalencia_dr(
					si.currency or "MXN",
					complemento.moneda_p or "MXN",
					si.conversion_rate,
					flt(pe.get("target_exchange_rate")) or 1.0,
				),
				"num_parcialidad": num_parcialidad,
				"imp_saldo_ant": imp_saldo_ant,
				"imp_pagado": imp_pagado,
				"imp_saldo_insoluto": imp_saldo_insoluto,
				"objeto_imp_dr": objeto_imp,
				"tipo_documento": "Sales Invoice",
				"referencia_documento": ref.reference_name,
			},
		)


def _llenar_detalles_impuestos(complemento, pe):
	"""
	Llena detalles_impuestos con los traslados reales de cada SI PPD.

	Por cada SI válida:
	  - Lee sus tax rows
	  - Calcula los montos proporcionales al imp_pagado
	  - Agrega una fila en detalles_impuestos por impuesto (IVA, IEPS)

	Campos:
	  tipo_impuesto = Traslado | Retencion
	  impuesto      = Link → Impuesto SAT (001=ISR, 002=IVA, 003=IEPS)
	  tipo_factor   = Tasa | Cuota | Exento
	  tasa_cuota    = decimal SAT (0.16 para IVA 16%)
	  base_dr       = base proporcional
	  importe_dr    = impuesto proporcional
	  documento_relacionado = UUID de la FFM (id_documento del doc relacionado)
	"""
	for ref in pe.get("references", []):
		if ref.reference_doctype != "Sales Invoice":
			continue
		if flt(ref.allocated_amount) <= 0:
			continue

		si = frappe.db.get_value(
			"Sales Invoice",
			ref.reference_name,
			["fm_es_ppd", "fm_fiscal_status", "fm_factura_fiscal_mx", "grand_total"],
			as_dict=True,
		)
		if not si or si.fm_es_ppd != 1 or si.fm_fiscal_status != "TIMBRADO":
			continue
		if not si.fm_factura_fiscal_mx:
			continue

		uuid = frappe.db.get_value("Factura Fiscal Mexico", si.fm_factura_fiscal_mx, "fm_uuid")
		if not uuid:
			continue

		grand_total = flt(si.grand_total)
		proporcion = flt(ref.allocated_amount) / grand_total if grand_total else 0

		# Leer impuestos reales de la SI
		taxes = frappe.db.get_all(
			"Sales Taxes and Charges",
			filters={"parent": ref.reference_name},
			fields=["account_head", "rate", "tax_amount", "base_tax_amount"],
		)

		for tax in taxes:
			if flt(tax.tax_amount) == 0:
				continue

			impuesto_sat = _get_impuesto_sat(tax.account_head, pe.company)
			if not impuesto_sat:
				continue  # cuenta no mapeada a catálogo SAT — omitir silenciosamente

			tipo_impuesto, impuesto_code, tipo_factor = impuesto_sat

			tasa = flt(tax.rate)
			importe_prop = round(flt(tax.tax_amount) * proporcion, 2)
			# base = importe / tasa (si tasa > 0) o base_tax_amount proporcional
			if tasa > 0:
				base_prop = round(importe_prop / (tasa / 100), 2)
			else:
				base_prop = round(flt(tax.base_tax_amount) * proporcion, 2)

			complemento.append(
				"detalles_impuestos",
				{
					"tipo_impuesto": tipo_impuesto,
					"impuesto": impuesto_code,
					"tipo_factor": tipo_factor,
					"tasa_cuota": round(tasa / 100, 6),  # formato SAT: 0.16 no 16
					"base_dr": base_prop,
					"importe_dr": importe_prop,
					"documento_relacionado": uuid,
				},
			)


def _get_impuesto_sat(account_head: str, company: str):
	"""
	Mapea account_head → (tipo_impuesto, impuesto_sat_code, tipo_factor).

	Estrategia:
	1. Buscar en Configuracion Fiscal Mexico mapeo_cuentas → rol_fiscal
	2. Derivar tipo de impuesto desde el rol_fiscal
	3. Fallback: nombre de cuenta
	"""
	# Buscar rol_fiscal en Configuracion Fiscal Mexico
	cfg_name = frappe.db.get_value("Configuracion Fiscal Mexico", {"company": company}, "name")
	rol_fiscal = None
	if cfg_name:
		rol_fiscal = frappe.db.get_value(
			"Mapeo Cuenta Fiscal Mexico",
			{"parent": cfg_name, "cuenta_impuesto": account_head},
			"rol_fiscal",
		)

	# Si no hay mapeo en CFM, intentar por nombre de cuenta
	fuente = (rol_fiscal or account_head or "").upper()

	if "IVA" in fuente and "RETEN" not in fuente:
		return ("Traslado", "002", "Tasa")
	if "IEPS" in fuente:
		return ("Traslado", "003", "Tasa")
	if "ISR" in fuente or "RETEN" in fuente:
		return ("Retencion", "001", "Tasa")

	return None  # cuenta no reconocida


# ---------------------------------------------------------------------------
# Funciones legacy previas al Bloque 3B
# ---------------------------------------------------------------------------


def process_pending_complements():
	"""Procesar complementos de pago pendientes - scheduled task."""
	try:
		frappe.logger().info("Ejecutando proceso de complementos pendientes...")
		# TODO: Implementar lógica real cuando esté disponible
		return {"status": "success", "message": "Proceso completado (placeholder)"}
	except Exception as e:
		frappe.log_error(f"Error procesando complementos pendientes: {e}")
		return {"status": "error", "message": str(e)}


def reconcile_payment_tracking():
	"""Reconciliar seguimiento de pagos - scheduled task."""
	try:
		frappe.logger().info("Ejecutando reconciliación de seguimiento de pagos...")
		# TODO: Implementar lógica real cuando esté disponible
		return {"status": "success", "message": "Reconciliación completada (placeholder)"}
	except Exception as e:
		frappe.log_error(f"Error en reconciliación de pagos: {e}")
		return {"status": "error", "message": str(e)}


@frappe.whitelist()
def crear_complemento_desde_payment_entry(payment_entry_name: str | None = None):
	"""
	Crea un Complemento de Pago MX basado en un Payment Entry de ERPNext
	"""
	try:
		payment_entry = frappe.get_doc("Payment Entry", payment_entry_name)

		# Validar que el Payment Entry esté en estado válido
		if payment_entry.docstatus != 1:
			frappe.throw(_("El Payment Entry debe estar en estado 'Submitted'"))

		# Crear el complemento de pago
		complemento = frappe.new_doc("Complemento Pago MX")

		# Información general del pago
		complemento.fecha_pago = payment_entry.posting_date
		complemento.forma_pago_p = obtener_forma_pago_sat(payment_entry.mode_of_payment)
		complemento.moneda_p = payment_entry.paid_from_account_currency or "MXN"
		complemento.monto_p = payment_entry.paid_amount

		# Tipo de cambio si es moneda extranjera
		if complemento.moneda_p != "MXN":
			complemento.tipo_cambio_p = payment_entry.source_exchange_rate or 1.0

		# Información bancaria si existe
		if payment_entry.bank_account:
			bank_account = frappe.get_doc("Bank Account", payment_entry.bank_account)
			complemento.cta_ordenante = bank_account.bank_account_no

		# Agregar documentos relacionados
		if payment_entry.payment_type == "Receive":
			agregar_documentos_relacionados_receive(complemento, payment_entry)
		elif payment_entry.payment_type == "Pay":
			agregar_documentos_relacionados_pay(complemento, payment_entry)

		complemento.insert()

		return {
			"success": True,
			"complemento_name": complemento.name,
			"message": f"Complemento de pago creado exitosamente: {complemento.name}",
		}

	except Exception as e:
		frappe.log_error(f"Error creando complemento de pago: {e!s}")
		return {"success": False, "message": f"Error: {e!s}"}


def obtener_forma_pago_sat(mode_of_payment):
	"""
	Mapea el modo de pago de ERPNext a la forma de pago SAT
	"""
	mapping = {
		"Cash": "01",  # Efectivo
		"Check": "02",  # Cheque nominativo
		"Wire Transfer": "03",  # Transferencia electrónica
		"Credit Card": "04",  # Tarjeta de crédito
		"Debit Card": "28",  # Tarjeta de débito
	}

	# Buscar mapeo personalizado en configuración
	sat_form = frappe.db.get_value("Mode of Payment", mode_of_payment, "custom_forma_pago_sat")
	if sat_form:
		return sat_form

	return mapping.get(mode_of_payment, "99")  # Otros por defecto


def agregar_documentos_relacionados_receive(complemento, payment_entry):
	"""
	Agrega documentos relacionados para pagos recibidos (facturas de venta)
	"""
	for reference in payment_entry.references:
		if reference.reference_doctype == "Sales Invoice":
			invoice = frappe.get_doc("Sales Invoice", reference.reference_name)

			doc_relacionado = complemento.append("documentos_relacionados", {})
			doc_relacionado.id_documento = invoice.custom_folio_fiscal or invoice.name
			doc_relacionado.serie = invoice.custom_serie_sat or ""
			doc_relacionado.folio = invoice.custom_folio_sat or ""
			doc_relacionado.moneda_dr = invoice.currency
			doc_relacionado.equivalencia_dr = invoice.conversion_rate if invoice.currency != "MXN" else 1.0
			doc_relacionado.num_parcialidad = obtener_numero_parcialidad(
				invoice.name, reference.outstanding_amount
			)
			doc_relacionado.imp_saldo_ant = reference.outstanding_amount + reference.allocated_amount
			doc_relacionado.imp_pagado = reference.allocated_amount
			doc_relacionado.imp_saldo_insoluto = reference.outstanding_amount
			doc_relacionado.objeto_imp_dr = "02"  # Sí objeto de impuestos
			doc_relacionado.tipo_documento = "Sales Invoice"
			doc_relacionado.referencia_documento = reference.reference_name


def agregar_documentos_relacionados_pay(complemento, payment_entry):
	"""
	Agrega documentos relacionados para pagos realizados (facturas de compra)
	"""
	for reference in payment_entry.references:
		if reference.reference_doctype == "Purchase Invoice":
			invoice = frappe.get_doc("Purchase Invoice", reference.reference_name)

			doc_relacionado = complemento.append("documentos_relacionados", {})
			doc_relacionado.id_documento = invoice.custom_folio_fiscal or invoice.name
			doc_relacionado.serie = invoice.custom_serie_sat or ""
			doc_relacionado.folio = invoice.custom_folio_sat or ""
			doc_relacionado.moneda_dr = invoice.currency
			doc_relacionado.equivalencia_dr = invoice.conversion_rate if invoice.currency != "MXN" else 1.0
			doc_relacionado.num_parcialidad = obtener_numero_parcialidad(
				invoice.name, reference.outstanding_amount
			)
			doc_relacionado.imp_saldo_ant = reference.outstanding_amount + reference.allocated_amount
			doc_relacionado.imp_pagado = reference.allocated_amount
			doc_relacionado.imp_saldo_insoluto = reference.outstanding_amount
			doc_relacionado.objeto_imp_dr = "02"  # Sí objeto de impuestos
			doc_relacionado.tipo_documento = "Purchase Invoice"
			doc_relacionado.referencia_documento = reference.reference_name


def obtener_numero_parcialidad(invoice_name, outstanding_amount):
	"""
	Calcula el número de parcialidad basado en complementos de pago existentes
	"""
	parcialidades_existentes = frappe.db.sql(
		"""
		SELECT COUNT(*) as count
		FROM `tabDocumento Relacionado Pago MX` dr
		JOIN `tabComplemento Pago MX` cp ON dr.parent = cp.name
		WHERE dr.referencia_documento = %s
		AND cp.docstatus = 1
	""",
		(invoice_name,),
		as_dict=True,
	)

	return (parcialidades_existentes[0].count or 0) + 1


@frappe.whitelist()
def consultar_estatus_complemento(complemento_id: str | None = None):
	"""
	Consulta el estatus de un complemento de pago en el SAT
	"""
	try:
		complemento = frappe.get_doc("Complemento Pago MX", complemento_id)

		if not complemento.folio_fiscal:
			frappe.throw(_("El complemento no tiene folio fiscal para consultar"))

		# Configuración del servicio SAT
		sat_config = frappe.get_single("Configuracion SAT MX")

		# Preparar datos para consulta
		consulta_data = {
			"uuid": complemento.folio_fiscal,
			"rfc_emisor": sat_config.rfc_empresa,
			"rfc_receptor": obtener_rfc_receptor(complemento),
			"total": str(complemento.monto_p),
		}

		# Realizar consulta al SAT (simulado - reemplazar con servicio real)
		resultado = realizar_consulta_sat(consulta_data)

		# Actualizar estatus del complemento
		complemento.db_set("estatus_sat", resultado.get("estatus", "No Encontrado"))
		complemento.db_set("fecha_certificacion_sat", resultado.get("fecha_certificacion"))

		frappe.db.commit()  # nosemgrep: frappe-manual-commit - Required to persist SAT status update after external API query

		return {
			"success": True,
			"estatus": resultado.get("estatus"),
			"message": f"Estatus actualizado: {resultado.get('estatus')}",
		}

	except Exception as e:
		frappe.log_error(f"Error consultando estatus SAT: {e!s}")
		return {"success": False, "message": f"Error: {e!s}"}


def obtener_rfc_receptor(complemento):
	"""
	Obtiene el RFC del receptor basado en los documentos relacionados
	"""
	if complemento.documentos_relacionados:
		primer_doc = complemento.documentos_relacionados[0]
		if primer_doc.tipo_documento == "Sales Invoice":
			invoice = frappe.get_doc("Sales Invoice", primer_doc.referencia_documento)
			customer = frappe.get_doc("Customer", invoice.customer)
			return customer.tax_id
		elif primer_doc.tipo_documento == "Purchase Invoice":
			invoice = frappe.get_doc("Purchase Invoice", primer_doc.referencia_documento)
			supplier = frappe.get_doc("Supplier", invoice.supplier)
			return supplier.tax_id

	return ""


def realizar_consulta_sat(consulta_data):
	"""
	Realiza la consulta al SAT (implementación simulada)
	TODO: Integrar con servicio real del SAT
	"""
	# Simulación de respuesta del SAT
	return {
		"estatus": "Vigente",
		"fecha_certificacion": datetime.now(),
		"codigo_estatus": "S - Comprobante consultado correctamente",
	}


@frappe.whitelist()
def generar_xml_complemento(complemento_name: str | None = None):
	"""
	Genera el XML del complemento de pago según estándar SAT
	"""
	try:
		complemento = frappe.get_doc("Complemento Pago MX", complemento_name)

		# Generar estructura XML
		xml_structure = {
			"cfdi:Comprobante": {
				"@Version": "4.0",
				"@TipoDeComprobante": "P",
				"@Exportacion": "01",
				"@Fecha": complemento.fecha_pago.isoformat(),
				"@Folio": complemento.name,
				"@Moneda": "XXX",
				"@Total": "0",
				"@SubTotal": "0",
				"cfdi:Complemento": {
					"pago20:Pagos": {
						"@Version": "2.0",
						"pago20:Totales": {"@MontoTotalPagos": str(complemento.monto_p)},
						"pago20:Pago": generar_datos_pago(complemento),
					}
				},
			}
		}

		# Convertir a XML (implementación simplificada)
		xml_content = json.dumps(xml_structure, indent=2)

		# Guardar archivo XML
		file_doc = save_file(
			fname=f"{complemento.name}_complemento.xml",
			content=xml_content,
			dt="Complemento Pago MX",
			dn=complemento.name,
			is_private=0,
		)

		return {"success": True, "file_url": file_doc.file_url, "message": "XML generado exitosamente"}

	except Exception as e:
		frappe.log_error(f"Error generando XML: {e!s}")
		return {"success": False, "message": f"Error: {e!s}"}


def generar_datos_pago(complemento):
	"""
	Genera la estructura de datos del pago para el XML
	"""
	pago_data = {
		"@FechaPago": complemento.fecha_pago.isoformat(),
		"@FormaDePagoP": complemento.forma_pago_p,
		"@MonedaP": complemento.moneda_p,
		"@Monto": str(complemento.monto_p),
	}

	if complemento.tipo_cambio_p and complemento.moneda_p != "MXN":
		pago_data["@TipoCambioP"] = str(complemento.tipo_cambio_p)

	# Agregar documentos relacionados
	documentos_relacionados = []
	for doc in complemento.documentos_relacionados:
		doc_data = {
			"@IdDocumento": doc.id_documento,
			"@MonedaDR": doc.moneda_dr,
			"@NumParcialidad": str(doc.num_parcialidad),
			"@ImpSaldoAnt": str(doc.imp_saldo_ant),
			"@ImpPagado": str(doc.imp_pagado),
			"@ImpSaldoInsoluto": str(doc.imp_saldo_insoluto),
			"@ObjetoImpDR": doc.objeto_imp_dr,
		}
		documentos_relacionados.append(doc_data)

	pago_data["pago20:DoctoRelacionado"] = documentos_relacionados

	return pago_data


@frappe.whitelist()
def obtener_complementos_pendientes_timbrado():
	"""
	Obtiene complementos de pago pendientes de timbrado
	"""
	complementos = frappe.get_all(
		"Complemento Pago MX",
		filters={
			"docstatus": 1,
			"estatus_sat": ["in", ["", "No Encontrado"]],
			"fecha_timbrado": ["is", "not set"],
		},
		fields=["name", "folio_fiscal", "fecha_pago", "monto_p", "creation"],
	)

	return complementos


@frappe.whitelist()
def reporte_complementos_periodo(fecha_inicio: str | None = None, fecha_fin: str | None = None):
	"""
	Genera reporte de complementos de pago por período
	"""
	complementos = frappe.db.sql(
		"""
		SELECT
			name,
			folio_fiscal,
			fecha_pago,
			forma_pago_p,
			moneda_p,
			monto_p,
			estatus_sat,
			fecha_timbrado
		FROM `tabComplemento Pago MX`
		WHERE docstatus = 1
		AND fecha_pago BETWEEN %s AND %s
		ORDER BY fecha_pago DESC
	""",
		(fecha_inicio, fecha_fin),
		as_dict=True,
	)

	# Calcular totales
	total_monto = sum([comp.monto_p for comp in complementos])
	total_documentos = len(complementos)

	return {
		"complementos": complementos,
		"resumen": {
			"total_documentos": total_documentos,
			"total_monto": total_monto,
			"periodo": f"{fecha_inicio} - {fecha_fin}",
		},
	}


@frappe.whitelist()
def get_active_pe_for_si(si_name: str) -> str | None:
	"""
	Retorna el name del primer Payment Entry submitted ligado a la SI,
	o None si no hay ninguno activo.
	Usado por FFM para bloquear cancelación cuando hay pagos pendientes de cancelar.
	"""
	refs = frappe.get_all(
		"Payment Entry Reference",
		filters={"reference_doctype": "Sales Invoice", "reference_name": si_name},
		fields=["parent"],
		limit=10,
	)
	for ref in refs:
		docstatus = frappe.db.get_value("Payment Entry", ref.parent, "docstatus")
		if docstatus == 1:
			return ref.parent
	return None
