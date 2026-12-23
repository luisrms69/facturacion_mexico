// Revisión fiscal de gastos (Alt A) — integrada en Expense Claim.
// Para Contabilidad: procesa los XML ya adjuntos (nativo), revisa/asigna cuentas, asocia comprobantes,
// resuelve diferencias sin comprobante, autoriza gastos sin CFDI y genera/contabiliza las facturas.

frappe.ui.form.on("Expense Claim", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.docstatus !== 0) return;
		if (frm.doc.approval_status !== "Approved") return;
		if (!frappe.user.has_role(["Accounts User", "Accounts Manager", "System Manager"])) return;
		frm.add_custom_button(__("Revisión fiscal de gastos"), () => fm_open(frm));
	},
});

function fm_open(frm) {
	const d = new frappe.ui.Dialog({
		title: __("Revisión fiscal de gastos · {0}", [frm.doc.name]),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
		primary_action_label: __("Preparar registros contables"),
		primary_action: () => fm_primary(frm, d),
	});
	d.show();
	frappe.call({
		method: "facturacion_mexico.cfdi_recibidos.employee_expense.process_attached_xmls",
		args: { expense_claim: frm.doc.name },
		freeze: true,
		freeze_message: __("Procesando XML adjuntos..."),
		callback: (r) =>
			fm_render(frm, d, (r.message || {}).reconciliation, (r.message || {}).sin_xml),
	});
}

function fm_reload(frm, d) {
	frappe.call({
		method: "facturacion_mexico.cfdi_recibidos.employee_expense.get_reconciliation_status",
		args: { expense_claim: frm.doc.name },
		callback: (r) => fm_render(frm, d, r.message),
	});
}

function fm_money(v) {
	return format_currency(flt(v), "MXN");
}

function fm_chip(r) {
	let cls = "gray";
	if (r.ok) cls = "green";
	else if (r.needs_account || r.has_difference || r.can_accept) cls = "orange";
	else if (r.exceeds) cls = "red";
	else if (r.pending_draft || r.pending_post) cls = "blue";
	return `<span class="indicator-pill ${cls}" style="white-space:nowrap">${frappe.utils.escape_html(
		r.estado
	)}</span>`;
}

function fm_taxes_txt(taxes) {
	return (taxes || [])
		.map((t) => `${t.impuesto}${t.tasa ? " " + t.tasa : ""} ${fm_money(t.importe)}`)
		.join(" · ");
}

function fm_render(frm, d, data, sin_xml) {
	if (!data) return;
	d._data = data;
	const ov = data.overview || {};

	// Resumen superior
	const resumen = `
		<div style="display:flex;gap:18px;flex-wrap:wrap;padding:8px 2px 12px;border-bottom:1px solid var(--border-color);margin-bottom:10px;">
			${fm_kpi(__("Autorizado"), fm_money(ov.autorizado))}
			${fm_kpi(__("Respaldado por CFDI"), fm_money(ov.respaldado))}
			${fm_kpi(__("Impuestos"), fm_money(ov.impuestos))}
			${fm_kpi(__("Por resolver"), ov.pendientes, ov.pendientes ? "var(--text-on-orange)" : "")}
		</div>`;

	// Comprobantes sin asignar
	let sinAsignar = "";
	if ((data.unassigned || []).length) {
		const lineOpts = (data.lines || [])
			.map(
				(l) =>
					`<option value="${l.row}">#${l.idx} · ${frappe.utils.escape_html(
						l.expense_type || ""
					)} · ${fm_money(l.sancionado)}</option>`
			)
			.join("");
		const items = data.unassigned
			.map(
				(c) => `<div style="display:flex;align-items:center;gap:8px;margin:4px 0;">
					<span style="flex:1">${frappe.utils.escape_html(c.supplier)} · <b>${fm_money(c.total)}</b></span>
					<select class="form-control input-xs fm-asignar" data-cfdi="${c.name}" style="width:260px">
						<option value="">${__("Asignar a gasto…")}</option>${lineOpts}
					</select></div>`
			)
			.join("");
		sinAsignar = `<div style="background:#fff8e1;border:1px solid #ffe0a3;border-radius:6px;padding:8px 10px;margin-bottom:10px;">
			<div style="font-weight:600;margin-bottom:4px;">${__(
				"Comprobantes sin asignar"
			)}</div>${items}</div>`;
	}

	// Lista de gastos
	const filas = (data.rows || [])
		.map((r) => {
			const dims = [r.cost_center, r.project, r.department].filter(Boolean).join(" · ");
			const subpartes = [];
			if (r.has_cfdi && r.account)
				subpartes.push(__("Cuenta") + ": " + frappe.utils.escape_html(r.account));
			if (r.has_cfdi && r.taxes.length) subpartes.push(fm_taxes_txt(r.taxes));
			if (dims) subpartes.push("⌂ " + frappe.utils.escape_html(dims));
			if (r.accepted)
				subpartes.push(
					__("autorizó") + " " + frappe.utils.escape_html(r.accepted_by || "")
				);
			const sub = subpartes.join("  ·  ") || "&nbsp;";
			const titulo = r.has_cfdi
				? frappe.utils.escape_html(r.supplier || "—")
				: frappe.utils.escape_html(r.expense_type || "—");
			let accion = "";
			if (r.needs_account || (r.has_cfdi && (r.pending_draft || r.ok)))
				accion = `<button class="btn btn-xs btn-default fm-cuentas" data-cfdi="${
					(r.cfdi_names || [])[0] || ""
				}">${__("Revisar cuentas")}</button>`;
			if (r.has_difference)
				accion = `<button class="btn btn-xs btn-warning fm-diferencia" data-row="${
					r.row
				}" data-dif="${flt(r.diferencia)}">${__("Resolver diferencia")}</button>`;
			if (r.can_accept)
				accion = `<button class="btn btn-xs btn-default fm-autorizar" data-row="${
					r.row
				}">${__("Autorizar gasto sin CFDI")}</button>`;
			const difTxt = r.has_difference
				? `<div class="text-warning" style="font-size:11px;">${__(
						"Diferencia sin comprobante"
				  )}: ${fm_money(r.diferencia)}</div>`
				: "";
			return `<div style="display:flex;gap:10px;align-items:flex-start;padding:8px 2px;border-bottom:1px solid var(--border-color);">
				<div style="flex:1;min-width:0;">
					<div>${fm_chip(r)} &nbsp;<b>${titulo}</b>
						<span class="text-muted" style="font-size:12px;">· ${frappe.utils.escape_html(
							r.expense_type || ""
						)}</span></div>
					<div class="text-muted" style="font-size:11px;margin-top:2px;">${sub}</div>${difTxt}
				</div>
				<div style="text-align:right;white-space:nowrap;min-width:90px;">${fm_money(r.sancionado)}</div>
				<div style="white-space:nowrap;min-width:150px;text-align:right;">${accion}</div>
			</div>`;
		})
		.join("");

	// Pie
	let pie = "";
	if (!data.config_ok)
		pie = `<div class="text-danger" style="margin-top:10px;">${__(
			"Configuración fiscal incompleta (cuenta de control / pasivo)."
		)}</div>`;
	else if (data.candado_ok)
		pie = `<div class="text-success" style="margin-top:10px;"><b>${__(
			"Revisión completa. Cierre y pulse Enviar para registrar el reembolso."
		)}</b></div>`;
	else if (data.can_post)
		pie = `<div class="text-muted" style="margin-top:10px;font-size:12px;">${__(
			"Revise las facturas en borrador y autorícelas para contabilizarlas."
		)}</div>`;
	else if (!data.can_generate_draft)
		pie = `<div class="text-muted" style="margin-top:10px;font-size:12px;">${__(
			"Resuelva los gastos pendientes (cuentas, diferencias, autorizaciones y comprobantes sin asignar)."
		)}</div>`;

	d.fields_dict.body.$wrapper.html(resumen + sinAsignar + filas + pie);

	// Acción principal contextual
	const btn = d.get_primary_btn();
	if (data.can_generate_draft) {
		d._primary = "draft";
		btn.text(__("Preparar registros contables")).toggle(true);
	} else if (data.can_post) {
		d._primary = "post";
		btn.text(__("Autorizar contabilización")).toggle(true);
	} else {
		d._primary = null;
		btn.toggle(false);
	}

	// Handlers
	d.$wrapper.find(".fm-asignar").on("change", function () {
		const cfdi = $(this).data("cfdi");
		const row = $(this).val();
		if (row)
			fm_call(frm, d, "associate_cfdi_to_line", {
				cfdi_recibido: cfdi,
				expense_claim: frm.doc.name,
				expense_claim_detail: row,
			});
	});
	d.$wrapper.find(".fm-cuentas").on("click", function () {
		fm_cuentas(frm, d, $(this).data("cfdi"));
	});
	d.$wrapper.find(".fm-diferencia").on("click", function () {
		fm_diferencia(frm, d, $(this).data("row"), $(this).data("dif"));
	});
	d.$wrapper.find(".fm-autorizar").on("click", function () {
		fm_autorizar(frm, d, $(this).data("row"));
	});
}

function fm_kpi(label, value, color) {
	return `<div><div class="text-muted" style="font-size:11px;">${label}</div>
		<div style="font-size:15px;font-weight:600;${color ? "color:" + color : ""}">${value}</div></div>`;
}

function fm_call(frm, d, method, args, msg) {
	frappe.call({
		method: "facturacion_mexico.cfdi_recibidos.employee_expense." + method,
		args: args,
		freeze: true,
		callback: (r) => {
			if (msg) frappe.show_alert({ message: msg, indicator: "green" });
			fm_render(frm, d, (r.message || {}).reconciliation);
		},
	});
}

function fm_primary(frm, d) {
	if (d._primary === "draft")
		fm_call(
			frm,
			d,
			"generate_purchase_invoices_draft",
			{ expense_claim: frm.doc.name },
			__("Facturas generadas en borrador")
		);
	else if (d._primary === "post")
		fm_call(
			frm,
			d,
			"post_purchase_invoices",
			{ expense_claim: frm.doc.name },
			__("Facturas autorizadas y contabilizadas")
		);
}

// Sub-diálogo: revisar/asignar la cuenta contable por concepto (selección directa)
function fm_cuentas(frm, d, cfdi) {
	if (!cfdi) return;
	const sd = new frappe.ui.Dialog({
		title: __("Cuentas del comprobante"),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "body" }],
		primary_action_label: __("Listo"),
		primary_action: () => fm_cuentas_guardar(frm, d, sd),
	});
	sd._cfdi = cfdi;
	sd._accs = [];
	sd.show();
	fm_cuentas_load(sd);
}

// Al pulsar "Listo": persiste TODAS las cuentas seleccionadas (incluidas las sugerencias no
// modificadas) que difieran de lo ya guardado; luego refresca el grid (estado y pendientes).
function fm_cuentas_guardar(frm, d, sd) {
	const pend = (sd._accs || []).filter((a) => {
		const v = a.ctrl.get_value();
		return v && v !== a.stored;
	});
	if (!pend.length) {
		sd.hide();
		fm_reload(frm, d);
		return;
	}
	let done = 0;
	const finish = () => {
		if (++done === pend.length) {
			sd.hide();
			fm_reload(frm, d);
		}
	};
	pend.forEach((a) => {
		frappe.call({
			method: "facturacion_mexico.cfdi_recibidos.employee_expense.set_concepto_account",
			args: { concepto_name: a.name, account: a.ctrl.get_value() },
			freeze: true,
			callback: () => {
				a.stored = a.ctrl.get_value();
			},
			always: finish,
		});
	});
}

function fm_cuentas_load(sd) {
	if (!sd._cfdi) return;
	frappe.call({
		method: "facturacion_mexico.cfdi_recibidos.employee_expense.get_cfdi_fiscal_detail",
		args: { cfdi_recibido: sd._cfdi },
		freeze: true,
		callback: (r) => fm_cuentas_render(sd, r.message),
	});
}

function fm_cuentas_render(sd, det) {
	if (!det) return;
	sd.set_title(__("Cuentas · {0}", [det.supplier_name || det.cfdi]));
	const dims = [det.cost_center, det.project, det.department].filter(Boolean).join(" · ");
	const $b = sd.fields_dict.body.$wrapper;
	$b.html(`
		<div class="text-muted" style="font-size:12px;margin-bottom:10px;">
			${fm_taxes_txt(det.taxes) || __("Sin impuestos")}${
		dims ? "  ·  ⌂ " + frappe.utils.escape_html(dims) : ""
	}
		</div>
		<div class="fm-conceptos"></div>
		<div class="text-muted" style="font-size:11px;margin-top:8px;">${__(
			"La factura de compra se contabiliza a la cuenta indicada. El motor sugiere una cuenta; puede cambiarla."
		)}</div>`);
	const $c = $b.find(".fm-conceptos");
	sd._accs = [];
	(det.conceptos || []).forEach((con) => {
		const $row =
			$(`<div style="display:flex;gap:10px;align-items:center;padding:6px 0;border-bottom:1px solid var(--border-color);">
			<div style="flex:1;min-width:0;">${frappe.utils.escape_html(con.description || "—")}</div>
			<div style="text-align:right;min-width:90px;">${fm_money(con.amount)}</div>
			<div class="fm-acc" style="min-width:280px;"></div></div>`);
		$c.append($row);
		const ctrl = frappe.ui.form.make_control({
			df: {
				fieldtype: "Link",
				options: "Account",
				placeholder: __("Cuenta contable"),
				get_query: () => ({ filters: { company: det.company, is_group: 0 } }),
			},
			parent: $row.find(".fm-acc"),
			render_input: true,
		});
		ctrl.set_value(con.account || con.suggested || "");
		// Se guardan todas en "Listo"; aquí solo se registra el control y la cuenta ya almacenada.
		sd._accs.push({ name: con.name, ctrl: ctrl, stored: con.account || "" });
		if (!con.account && con.suggested)
			$row.find(".fm-acc").append(
				`<div class="text-muted" style="font-size:10px;">${__(
					"sugerida por el motor"
				)}</div>`
			);
	});
}

function fm_diferencia(frm, d, row, dif) {
	const dp = new frappe.ui.Dialog({
		title: __("Resolver diferencia sin comprobante"),
		fields: [
			{
				fieldtype: "HTML",
				options: `<div class="text-muted" style="font-size:12px;margin-bottom:6px;">${__(
					"Se registrará un renglón de gasto sin comprobante por {0}, con la cuenta que indique. El importe total autorizado y el reembolso no cambian.",
					[fm_money(dif)]
				)}</div>`,
			},
			{
				fieldtype: "Link",
				fieldname: "account",
				label: __("Cuenta contable de la diferencia (no deducible)"),
				options: "Account",
				reqd: 1,
				get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
			},
		],
		primary_action_label: __("Resolver diferencia"),
		primary_action: (v) => {
			dp.hide();
			fm_call(
				frm,
				d,
				"resolver_diferencia_sin_cfdi",
				{ expense_claim: frm.doc.name, expense_claim_detail: row, account: v.account },
				__("Diferencia resuelta")
			);
		},
	});
	dp.show();
}

function fm_autorizar(frm, d, row) {
	// Precarga (editable) la cuenta de gastos no deducibles configurada de forma nativa por compañía.
	frappe.call({
		method: "facturacion_mexico.cfdi_recibidos.employee_expense.get_nondeductible_account",
		args: { company: frm.doc.company },
		callback: (r) => fm_autorizar_dialog(frm, d, row, (r.message || {}).account || ""),
	});
}

function fm_autorizar_dialog(frm, d, row, preset) {
	const dp = new frappe.ui.Dialog({
		title: __("Autorizar gasto sin CFDI"),
		fields: [
			{
				fieldtype: "Link",
				fieldname: "account",
				label: __("Cuenta contable del gasto (no deducible)"),
				options: "Account",
				reqd: 1,
				default: preset,
				get_query: () => ({ filters: { company: frm.doc.company, is_group: 0 } }),
			},
			{
				fieldtype: "HTML",
				options: `<div class="text-muted" style="font-size:11px;">${__(
					"Cuenta precargada desde la configuración del tipo de gasto sin comprobante; puede cambiarla. Se registra en la bitácora con su usuario y fecha."
				)}</div>`,
			},
		],
		primary_action_label: __("Autorizar gasto sin CFDI"),
		primary_action: (v) => {
			dp.hide();
			fm_call(
				frm,
				d,
				"accept_expense_without_cfdi",
				{ expense_claim: frm.doc.name, expense_claim_detail: row, account: v.account },
				__("Gasto sin CFDI autorizado")
			);
		},
	});
	dp.show();
}
