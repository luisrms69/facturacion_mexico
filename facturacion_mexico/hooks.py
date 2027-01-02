app_name = "facturacion_mexico"
app_title = "Facturación México"
app_publisher = "Buzola"
app_description = "Sistema de Facturación Legal México para ERPNext"
app_email = "it@buzola.mx"
app_license = "gpl-3.0"

# Apps
# ------------------

required_apps = ["erpnext"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "facturacion_mexico",
# 		"logo": "/assets/facturacion_mexico/logo.png",
# 		"title": "Facturacion Mexico",
# 		"route": "/facturacion_mexico",
# 		"has_permission": "facturacion_mexico.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/facturacion_mexico/css/facturacion_mexico.css"
# app_include_js = "/assets/facturacion_mexico/js/facturacion_mexico.js"

# include js, css files in header of web template
# web_include_css = "/assets/facturacion_mexico/css/facturacion_mexico.css"
# web_include_js = "/assets/facturacion_mexico/js/facturacion_mexico.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "facturacion_mexico/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
	"Sales Invoice": [
		"public/js/sales_invoice.js",
		"public/js/ereceipt_handler.js",
		"public/js/sales_invoice_ffm_summary.js",
		"public/js/si_ereceipt_summary.js",
		"public/js/sales_invoice_block_cancel.js",
		"public/js/si_post_fiscal_actions.js",
		"public/js/si_nota_credito_descuento.js",
	],
	"Customer": ["public/js/customer.js"],
	"Payment Entry": ["public/js/payment_entry.js"],
	"Expense Claim": ["public/js/expense_claim_fiscal.js"],
	"Complemento Pago MX": ["complementos_pago/doctype/complemento_pago_mx/complemento_pago_mx.js"],
	"Factura Fiscal Mexico": [
		"public/js/fm_enums.js",
		"public/js/fm_policy.js",
		"ffm_cancel_ui_v2.js",
		"facturacion_fiscal/doctype/factura_fiscal_mexico/factura_fiscal_mexico.js",
	],
	"Configuracion CFDI Recibidos": [
		"cfdi_recibidos/doctype/configuracion_cfdi_recibidos/configuracion_cfdi_recibidos.js",
	],
}

# include css in doctype views
doctype_css = {
	"Factura Fiscal Mexico": ["public/css/fiscal_dashboard.css"],
}

doctype_list_js = {
	"Factura Fiscal Mexico": [
		"public/js/fm_enums.js",  # enum/colores primero
		"facturacion_fiscal/doctype/factura_fiscal_mexico/factura_fiscal_mexico_list.js",
	],
	"CFDI Recibido": [
		"cfdi_recibidos/doctype/cfdi_recibido/cfdi_recibido_list.js",
	],
}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "facturacion_mexico/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "facturacion_mexico.utils.jinja_methods",
# 	"filters": "facturacion_mexico.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "facturacion_mexico.install.before_install"
after_install = [
	"facturacion_mexico.install.after_install",
	"facturacion_mexico.setup.enforce_sat_uom.enforce_sat_uom_policy_on_install",
]
after_migrate = [
	"facturacion_mexico.setup.enforce_sat_uom.enforce_sat_uom_policy",
	"facturacion_mexico.setup.item_groups.ensure_fiscal_item_groups",
	"facturacion_mexico.setup.cfdi_received_expense_item_groups.ensure_cfdi_received_expense_item_groups",
	"facturacion_mexico.setup.cfdi_received_expense_items.ensure_cfdi_received_expense_items",
	"facturacion_mexico.setup.add_ereceipt_fiscal_states.ensure_ereceipt_fiscal_states",
]

# Custom Fields & SAT Catalogs Fixtures
# -------------
# Fixtures for custom fields - ISSUE #31 CRITICAL MIGRATION + SAT Catalogs Migration
fixtures = [
	{
		"dt": "Custom Field",
		"filters": [
			[
				"name",
				"in",
				[
					# Branch custom fields (20 campos)
					"Branch-company",
					"Branch-fm_fiscal_configuration_section",
					"Branch-fm_certificate_ids",
					"Branch-fm_enable_fiscal",
					"Branch-fm_folio_current",
					"Branch-fm_folio_end",
					"Branch-fm_folio_start",
					"Branch-fm_folio_warning_threshold",
					"Branch-fm_is_border_zone",
					"Branch-fm_last_invoice_date",
					"Branch-fm_lugar_expedicion",
					"Branch-fm_monthly_average",
					"Branch-fm_serie_pattern",
					"Branch-fm_share_certificates",
					"Branch-folio_management_section",
					"Branch-column_break_folios_1",
					"Branch-column_break_folios_2",
					"Branch-certificate_management_section",
					"Branch-statistics_section",
					"Branch-column_break_stats_1",
					"Customer-fm_addenda_info_section",
					"Customer-fm_column_break_validacion",
					"Customer-fm_customer_default_cost_center",
					"Customer-fm_default_addenda_type",
					"Customer-fm_envio_email_cliente",
					"Customer-fm_lista_69b_status",
					"Customer-fm_requires_addenda",
					"Customer-fm_allow_generic_rfc",
					"Customer-fm_rfc_validated",
					"Customer-fm_rfc_validation_date",
					"Customer-fm_tax_regime",
					"Customer-fm_num_reg_id_trib",
					"Customer-fm_uso_cfdi_default",
					"Customer-fm_validacion_sat_section",
					# Customer tab + addenda EDI fields
					"Customer-fm_fiscal_mexico_tab",
					"Customer-fm_buyer_gln",
					"Customer-fm_dias_credito_addenda",
					"Customer-fm_seller_gln",
					"Customer-fm_seller_id",
					"Customer-fm_invoice_creator_gln",
					# Address addenda EDI field
					"Address-fm_gln",
					# Item Customer Detail — campos EDI por cliente
					"Item Customer Detail-fm_customer_uom",
					"Item Customer Detail-fm_customer_description",
					# Cost Center custom fields (2 campos)
					"Cost Center-fm_default_selling_price_list",
					"Cost Center-fm_mapped_branch",
					"Item-fm_clasificacion_sat_section",
					"Item-fm_producto_servicio_sat",
					"Item-fm_column_break_item_sat",
					# Sales Invoice Item custom fields (1 campo)
					"Sales Invoice Item-fm_descripcion_cfdi",
					# Payment Entry custom fields (7 campos)
					"Payment Entry-fm_complement_generated",
					"Payment Entry-fm_complemento_pago",
					"Payment Entry-fm_comp_summary_html",
					"Payment Entry-fm_informacion_fiscal_section",
					"Payment Entry-fm_require_complement",
					"Payment Entry-fm_es_factoraje",
					"Payment Entry-fm_factor",
					# Sales Invoice custom fields (33 campos activos + 7 migrados)
					"Sales Invoice-fm_addenda_column_break",
					"Sales Invoice-fm_addenda_errors",
					"Sales Invoice-fm_addenda_generated_date",
					"Sales Invoice-fm_addenda_required",
					"Sales Invoice-fm_addenda_section",
					"Sales Invoice-fm_addenda_status",
					"Sales Invoice-fm_addenda_type",
					"Sales Invoice-fm_addenda_xml",
					"Sales Invoice-fm_auto_selected_branch",
					"Sales Invoice-fm_branch",
					"Sales Invoice-fm_branch_health_status",
					"Sales Invoice-fm_certificate_info",
					# "Sales Invoice-fm_cfdi_use", # MIGRADO A Factura Fiscal Mexico
					"Sales Invoice-fm_complementos_count",
					"Sales Invoice-fm_create_as_draft",
					"Sales Invoice-fm_draft_approved_by",
					"Sales Invoice-fm_draft_column_break",
					"Sales Invoice-fm_draft_created_date",
					"Sales Invoice-fm_draft_section",
					"Sales Invoice-fm_draft_status",
					"Sales Invoice-fm_ereceipt_column_break",
					"Sales Invoice-fm_ereceipt_expiry_date",
					"Sales Invoice-fm_ereceipt_expiry_days",
					"Sales Invoice-fm_ereceipt_expiry_type",
					"Sales Invoice-fm_ereceipt_mode",
					"Sales Invoice-fm_ereceipt_mx",
					"Sales Invoice-fm_ereceipt_section",
					"Sales Invoice-fm_ereceipt_summary_html",
					"Sales Invoice-fm_factorapi_draft_id",
					"Sales Invoice-fm_es_ppd",
					"Sales Invoice-fm_factura_fiscal_mx",
					"Sales Invoice-fm_fiscal_column_break",
					"Sales Invoice-fm_ffm_summary_html",
					"Sales Invoice-fm_fiscal_section",
					"Sales Invoice-fm_fiscal_status",
					"Sales Invoice-fm_folio_fiscal",
					"Sales Invoice-fm_folio_reserved",
					"Sales Invoice-fm_quick_status",
					# "Sales Invoice-fm_informacion_fiscal_section", # ELIMINADO - Sección vacía migrada a Factura Fiscal Mexico
					# "Sales Invoice-fm_lugar_expedicion", # MIGRADO A Factura Fiscal Mexico
					# Purchase Invoice custom fields — CFDI Recibidos Fase 3
					"Purchase Invoice-fm_cfdi_uuid",
					"Purchase Invoice-fm_cfdi_recibido",
					# Item Group custom fields — CFDI Recibidos resolución de cuenta de gasto
					"Item Group-fm_codigo_sufijo_sat",
					"Sales Invoice-fm_multi_sucursal_column",
					"Sales Invoice-fm_multi_sucursal_section",
					# "Sales Invoice-fm_payment_method_sat", # MIGRADO A Factura Fiscal Mexico
					"Sales Invoice-fm_pending_amount",
					# "Sales Invoice-fm_serie_folio", # MIGRADO A Factura Fiscal Mexico
					"Sales Invoice-ffm_substitution_source_uuid",
					# "Sales Invoice-fm_uuid_fiscal", # ELIMINADO: Usar función puente get_invoice_uuid() - NO duplicar UUID
					# Factura Fiscal Mexico custom fields - ELIMINADOS (migrados a JSON nativo del DocType)
					# NOTA: Estos campos ahora están definidos directamente en factura_fiscal_mexico.json
					# "Factura Fiscal Mexico-fm_cfdi_use",           # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_fiscal_status",      # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_forma_pago_timbrado", # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_lugar_expedicion",   # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_payment_method_sat", # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_serie_folio",        # ✅ Migrado a JSON DocType
					# "Factura Fiscal Mexico-fm_uuid_fiscal",        # ✅ Migrado a JSON DocType
				],
			]
		],
	},
	# SAT Catalogs Fixtures - Migration from install.py to fixtures (Temporarily disabled for fixtures export)
	# "facturacion_mexico/fixtures/sat_uso_cfdi.json",
	# "facturacion_mexico/fixtures/sat_regimen_fiscal.json",
	# "facturacion_mexico/fixtures/sat_forma_pago.json",
	# Mode of Payment SAT - Formas de pago con códigos SAT
	{"dt": "Mode of Payment", "filters": [["name", "like", "%-%"]]},
	# UOM SAT - Unidades de medida con códigos SAT (20 principales)
	{"dt": "UOM", "filters": [["uom_name", "like", "% - %"]]},
	# FASE 4: Roles y permisos sistema facturación México
	{
		"dt": "Role",
		"filters": [
			[
				"role_name",
				"in",
				[
					"Facturacion Mexico User",
					"Facturacion Mexico Manager",
					"Facturacion Mexico System Manager",
				],
			]
		],
	},
	{
		"dt": "DocPerm",
		"filters": [
			[
				"parent",
				"in",
				[
					"Factura Fiscal Mexico",
					"Sales Invoice",
				],
			],
			[
				"role",
				"in",
				[
					"Facturacion Mexico User",
					"Facturacion Mexico Manager",
					"Facturacion Mexico System Manager",
				],
			],
		],
	},
	# Read-only de Facturacion Mexico User sobre settings/catalogos nativos (Selling Settings, Branch).
	# Custom DocPerm (no DocPerm): sobre DocTypes nativos sobrevive al reload_doc en upgrades de ERPNext.
	{
		"dt": "Custom DocPerm",
		"filters": [
			["parent", "in", ["Selling Settings", "Branch"]],
			["role", "=", "Facturacion Mexico User"],
		],
	},
]

# Uninstallation
# ------------

# before_uninstall = "facturacion_mexico.uninstall.before_uninstall"
# after_uninstall = "facturacion_mexico.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "facturacion_mexico.utils.before_app_install"
# after_app_install = "facturacion_mexico.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "facturacion_mexico.utils.before_app_uninstall"
# after_app_uninstall = "facturacion_mexico.utils.after_app_uninstall"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "facturacion_mexico.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# DocType Class
# ---------------
# Override standard doctype classes

override_doctype_class = {
	"Factura Fiscal Mexico": "facturacion_mexico.facturacion_fiscal.doctype.factura_fiscal_mexico.overrides.FacturaFiscalMexico"
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	# =============================================================================
	# VALIDACIONES CRÍTICAS - PRIMERA PRIORIDAD
	# =============================================================================
	# Sales Invoice Cancellation - REMOVIDO: Override class FFM maneja LinkExistsError
	# "Sales Invoice": {
	# 	"before_cancel": "facturacion_mexico.api.fiscal_operations.before_cancel_sales_invoice_orchestrator",
	# },
	# Customer RFC Validation - Validación obligatoria México
	"Customer": {
		"validate": "facturacion_mexico.validaciones.hooks_handlers.customer_validate.validate_rfc_format",
		"before_save": "facturacion_mexico.validaciones.hooks_handlers.customer_validate.validate_rfc_format",
		"after_insert": "facturacion_mexico.validaciones.hooks_handlers.customer_validate.schedule_rfc_validation",
	},
	# Comprobación de gastos MX (Alt A): candado fiscal + redirección contable a la cuenta de control.
	# Solo actúa sobre comprobaciones con CFDI vinculados; no afecta compras ordinarias.
	"Expense Claim": {
		"before_submit": "facturacion_mexico.cfdi_recibidos.employee_expense.on_expense_claim_before_submit",
	},
	# =============================================================================
	# AUTOMATED TAX SYSTEM - SALES INVOICE AUTOMATION
	# =============================================================================
	# Sales Invoice Automated Tax - Sistema automatizado impuestos
	"Sales Invoice": {
		"before_validate": [
			"facturacion_mexico.hooks_handlers.sales_invoice_automated_tax.before_validate",
			# Ventas extranjeras — Fase 1 two-phase: blanquear income_account antes del controller
			"facturacion_mexico.ventas_extranjeras.ruteo_ingreso.before_validate",
		],
		"validate": [
			"facturacion_mexico.hooks_handlers.sales_invoice_automated_tax.validate",
			# Fase 3 Issue #129: propaga fm_requires_addenda y fm_default_addenda_type del Customer
			"facturacion_mexico.addendas.hooks_handlers.sales_invoice_addenda_propagate.propagate_addenda_from_customer",
			# Ventas extranjeras — Fase 2 two-phase: reaplicar cuenta de ingreso extranjera + fail-closed
			"facturacion_mexico.ventas_extranjeras.ruteo_ingreso.validate",
		],
		# E4: TODOS los hooks manipulación impuestos COMENTADOS
		# Objetivo: ERPNext debe calcular impuestos 100% nativo
		# STCT con charge_type="On Item Quantity" + cuotas en ITT = cálculo nativo
		"before_save": [
			# E4 DISABLED: Hook calculaba IEPS Cuota manualmente
			# "facturacion_mexico.hooks_handlers.sales_invoice_ieps.calcular_ieps_cuota",
			# E4 DISABLED: Hook ajustaba base IVA combustibles (IEPS no integra base)
			# "facturacion_mexico.hooks_handlers.sales_invoice_ieps.ajustar_base_iva_combustibles",
			# E4 DISABLED: Hook corregía redistribución ERPNext post-submit
			# "facturacion_mexico.hooks_handlers.sales_invoice_ieps.corregir_ieps_cuota_final",
		],
	},
	# =============================================================================
	# PURCHASE INVOICE - RECLASIFICACIÓN FISCAL IVA (Is Paid / pago integrado)
	# =============================================================================
	# Cuando la factura se contabiliza con Is Paid, el pago al proveedor se reconoce dentro de la propia
	# factura y el IVA pasa a acreditable. Reutiliza el MISMO Mapeo Reclasificacion Fiscal Payment Entry
	# (tipo "Pago", 119->118) que usa el Payment Entry. Aplica a cualquier origen (ordinaria o Expense
	# Claim); las facturas no pagadas se reclasifican al liquidarse por Payment Entry (sin cambios).
	"Purchase Invoice": {
		"validate": "facturacion_mexico.facturacion_fiscal.services.payment_entry_reclasificacion.reclasificar_iva_purchase_invoice_is_paid",
	},
	# =============================================================================
	# MULTI-SUCURSAL - CONFIGURACIÓN FISCAL
	# =============================================================================
	# Branch Fiscal Configuration - Configuración multi-sucursal
	"Branch": {
		"validate": "facturacion_mexico.multi_sucursal.custom_fields.branch_fiscal_fields.validate_branch_fiscal_configuration",
		"after_insert": "facturacion_mexico.multi_sucursal.custom_fields.branch_fiscal_fields.after_branch_insert",
		"on_update": "facturacion_mexico.multi_sucursal.custom_fields.branch_fiscal_fields.on_branch_update",
	},
	# =============================================================================
	# COMPLEMENTOS DE PAGO - AUTOMATIZACIÓN SAT
	# =============================================================================
	# Payment Entry PPD - Complementos automáticos + Reclasificación fiscal
	"Payment Entry": {
		"before_validate": "facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_factoraje.aplicar_cuenta_factoraje",
		"validate": [
			"facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_validate.check_ppd_requirement",
			"facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_validate.require_mode_of_payment_si_complemento",
			"facturacion_mexico.facturacion_fiscal.services.payment_entry_reclasificacion.cargar_impuestos_en_payment_entry",
		],
		"on_submit": "facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_submit.create_complement_if_required",
		"before_cancel": "facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_cancel.block_cancel_if_complemento_activo",
		"on_cancel": "facturacion_mexico.complementos_pago.hooks_handlers.payment_entry_cancel.cancel_related_complement",
	},
	# =============================================================================
	# ERECEIPTS - FACTURAPI INTEGRATION
	# =============================================================================
	# EReceipt Automation - Automatización recibos digitales
	"EReceipt MX": {
		"before_save": [
			"facturacion_mexico.ereceipts.hooks_handlers.ereceipt_validate.calculate_expiry_date",
			"facturacion_mexico.ereceipts.hooks_handlers.ereceipt_validate.populate_fiscal_info",
		],
		"after_insert": "facturacion_mexico.ereceipts.hooks_handlers.ereceipt_insert.generate_facturapi_ereceipt",
	},
	# P6.1.4d: Factura Fiscal Mexico hooks eliminados - solo logging legacy sin FiscalEventMX
}

# Scheduled Tasks
# ---------------

# Scheduled Tasks
scheduler_events = {
	"hourly": [
		"facturacion_mexico.complementos_pago.api.process_pending_complements",
		"facturacion_mexico.ereceipts.api.expire_ereceipts",
	],
	"hourly_long": [
		# Reconciliación FFM ↔ FacturAPI: solo consulta al PAC; nunca timbra ni cancela.
		"facturacion_mexico.facturacion_fiscal.services.ffm_reconciliation.run_auto_reconciliation",
	],
	"cron": {
		# Reintento diferido de cancelaciones motivo 01 (SUSTITUCIÓN) que quedaron PENDIENTE_CANCELACION
		# tras agotar los reintentos inmediatos de la cascada. Acotado (batch + ventana máx) para no
		# bloquear la API del PAC. Durable vía estado en BD; NO reenvía cancelaciones no-sustitución.
		"* * * * *": [
			"facturacion_mexico.facturacion_fiscal.timbrado_api.retry_pending_substitution_cancellations",
		],
		# Validación RFC automática nocturna a las 2:00 AM todos los días
		"0 2 * * *": [
			"facturacion_mexico.validaciones.api.run_nightly_rfc_validation",
			"facturacion_mexico.facturacion_fiscal.tasks.cleanup_old_logs",
		],
	},
	"daily": [
		"facturacion_mexico.validaciones.api.bulk_validate_customers",
		"facturacion_mexico.validaciones.doctype.sat_validation_cache.sat_validation_cache.cleanup_expired_cache",
		"facturacion_mexico.ereceipts.doctype.ereceipt_mx.ereceipt_mx.bulk_expire_ereceipts",
	],
	"weekly": [
		# P6.1.4d: cleanup_old_fiscal_events eliminado - FiscalEventMX no existe
		# Red de seguridad: reconcilia SI.fm_folio_fiscal con FFM.folio (idempotente, sin FacturAPI)
		"facturacion_mexico.facturacion_fiscal.tasks.sync_folio_fiscal_scheduled",
	],
}

# Testing
# -------

# Dependencias de test comentadas - causan error de orden de carga
# test_dependencies = [
# 	"Company",
# 	"Account",
# 	"Item Tax Template",
# 	"Item Group",
# 	"Customer Group",
# 	"Supplier Group",
# 	"UOM",
# 	"Warehouse Type",
# 	"Territory",
# 	"Gender",
# 	"Salutation",
# ]

# before_tests = "facturacion_mexico.tests.bootstrap.ensure_test_deps"  # DESHABILITADO: usar pre-seed manual en CI

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "facturacion_mexico.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "facturacion_mexico.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["facturacion_mexico.utils.before_request"]
# after_request = ["facturacion_mexico.utils.after_request"]

# Job Events
# ----------
# before_job = ["facturacion_mexico.utils.before_job"]
# after_job = ["facturacion_mexico.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"facturacion_mexico.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }
