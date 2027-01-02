def run():
	import frappe

	def log(msg):
		frappe.logger().info("CI_PRE: " + str(msg))

	# --- 1) Warehouse Types requeridos por ERPNext y tus tests ---
	for wt in ("Stores", "Work In Progress", "Finished Goods", "Transit"):
		if not frappe.db.exists("Warehouse Type", wt):
			frappe.get_doc({"doctype": "Warehouse Type", "name": wt}).insert(ignore_permissions=True)

	# --- 2) UOMs mínimos que piden tus tests ---
	for u in ("Nos", "Unit", "Piece"):
		if not frappe.db.exists("UOM", u):
			frappe.get_doc({"doctype": "UOM", "uom_name": u, "name": u}).insert(ignore_permissions=True)

	# --- 3) Customer Group raíz + hoja que usa tu test ---
	if not frappe.db.exists("Customer Group", "All Customer Groups"):
		frappe.get_doc(
			{
				"doctype": "Customer Group",
				"name": "All Customer Groups",
				"customer_group_name": "All Customer Groups",
				"is_group": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Customer Group", "Individual"):
		frappe.get_doc(
			{
				"doctype": "Customer Group",
				"name": "Individual",
				"customer_group_name": "Individual",
				"is_group": 0,
				"parent_customer_group": "All Customer Groups",
			}
		).insert(ignore_permissions=True)

	# --- 3a) Supplier Group raíz + hoja ---
	#     ERPNext los crea en el Setup Wizard (install_fixtures); un site de CI sin wizard no los tiene,
	#     y generate_missing_suppliers falla ("No se encontró Supplier Group") al crear un Supplier nuevo
	#     desde un CFDI Recibido. Mismo patrón que Customer Group. Idempotente, solo entorno de test.
	if not frappe.db.exists("Supplier Group", "All Supplier Groups"):
		frappe.get_doc(
			{
				"doctype": "Supplier Group",
				"name": "All Supplier Groups",
				"supplier_group_name": "All Supplier Groups",
				"is_group": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Supplier Group", "Services"):
		frappe.get_doc(
			{
				"doctype": "Supplier Group",
				"name": "Services",
				"supplier_group_name": "Services",
				"is_group": 0,
				"parent_supplier_group": "All Supplier Groups",
			}
		).insert(ignore_permissions=True)

	# --- 3b) Party Types — ERPNext solo los crea en el Setup Wizard (install_fixtures),
	#     no en after_install. Un site de CI sin wizard no los tiene y las validaciones
	#     contables (gl_entry.validate_account_party_type) fallan. Valores oficiales
	#     exactos de erpnext/setup/setup_wizard/operations/install_fixtures.py ---
	for party_type, account_type in (
		("Customer", "Receivable"),
		("Supplier", "Payable"),
		("Employee", "Payable"),
		("Shareholder", "Payable"),
	):
		if not frappe.db.exists("Party Type", party_type):
			frappe.get_doc(
				{
					"doctype": "Party Type",
					"party_type": party_type,
					"account_type": account_type,
				}
			).insert(ignore_permissions=True)

	# --- 4) Territory raíz + hoja que usan tus tests ---
	if not frappe.db.exists("Territory", "All Territories"):
		frappe.get_doc(
			{
				"doctype": "Territory",
				"name": "All Territories",
				"territory_name": "All Territories",
				"is_group": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Territory", "Rest Of The World"):
		frappe.get_doc(
			{
				"doctype": "Territory",
				"name": "Rest Of The World",
				"territory_name": "Rest Of The World",
				"is_group": 0,
				"parent_territory": "All Territories",
			}
		).insert(ignore_permissions=True)

	# --- 5) Item Group raíz y una hoja básica ---
	if not frappe.db.exists("Item Group", "All Item Groups"):
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"name": "All Item Groups",
				"item_group_name": "All Item Groups",
				"is_group": 1,
			}
		).insert(ignore_permissions=True)
	if not frappe.db.exists("Item Group", "Products"):
		frappe.get_doc(
			{
				"doctype": "Item Group",
				"name": "Products",
				"item_group_name": "Products",
				"is_group": 0,
				"parent_item_group": "All Item Groups",
			}
		).insert(ignore_permissions=True)

	# --- 5b) Grupos fiscales de la app (IEPS, retenciones, etc.) ---
	try:
		from facturacion_mexico.setup.item_groups import ensure_groups_after_install

		ensure_groups_after_install()
	except Exception:
		pass

	# --- 6) Price Lists básicos para Sales Invoice ---
	for currency in ("INR", "MXN"):
		pl_name = f"Standard Selling ({currency})"
		if not frappe.db.exists("Price List", pl_name):
			frappe.get_doc(
				{
					"doctype": "Price List",
					"price_list_name": pl_name,
					"currency": currency,
					"enabled": 1,
					"selling": 1,
				}
			).insert(ignore_permissions=True)

	# --- 7) Items mínimos que tus tests intentan usar ---
	for item_code in ("Test Item Default", "_Test Item"):
		if not frappe.db.exists("Item", item_code):
			frappe.get_doc(
				{
					"doctype": "Item",
					"item_code": item_code,
					"item_name": item_code,
					"item_group": "Products",
					"stock_uom": "Unit",  # Requerido por ERPNext
					"is_stock_item": 0,  # que no pida inventario
				}
			).insert(ignore_permissions=True)

	# --- 7b) Address Template por defecto (nativo) ---
	#     erpnext lo crea en el Setup Wizard (install_fixtures); un site de CI sin wizard no lo tiene,
	#     y al insertar un Address (p. ej. test_venta_mostrador_address_display) falla con
	#     "No default Address Template found". Se crea por el mecanismo documental nativo: insertar
	#     un Address Template con un país válido; frappe rellena `template` e `is_default` en validate().
	if not frappe.db.exists("Address Template", {"is_default": 1}):
		country = (
			"Mexico" if frappe.db.exists("Country", "Mexico") else frappe.db.get_value("Country", {}, "name")
		)
		if country:
			frappe.get_doc({"doctype": "Address Template", "country": country}).insert(
				ignore_permissions=True
			)

	# --- 8) Addenda Types que reclaman tus pruebas (Link a "Addenda Type") ---
	try:
		for add_type in ("TEST_AUTOMOTIVE", "TEST_RETAIL", "TEST_GENERIC"):
			if not frappe.db.exists("Addenda Type", add_type):
				frappe.get_doc({"doctype": "Addenda Type", "name": add_type, "description": add_type}).insert(
					ignore_permissions=True
				)
	except Exception as e:
		log(f"Addenda Types failed (non-critical): {e}")  # Skip if can't create

	# --- 9) Impuesto SAT — catálogo requerido por Link en Regla Impuesto CFDI Recibido ---
	for imp in (
		{"name": "001", "code": "001", "description": "ISR", "vigencia_desde": "2010-01-01"},
		{"name": "002", "code": "002", "description": "IVA", "vigencia_desde": "2010-01-01"},
		{"name": "003", "code": "003", "description": "IEPS", "vigencia_desde": "2010-01-01"},
	):
		if not frappe.db.exists("Impuesto SAT", imp["name"]):
			frappe.get_doc({"doctype": "Impuesto SAT", **imp}).insert(ignore_permissions=True)

	# --- 10) Tasa IVA SAT — tasas IVA para wizard CFDI Recibidos ---
	for tiva in (
		{
			"name": "IVA_NACIONAL",
			"clave": "IVA_NACIONAL",
			"descripcion": "IVA Nacional 16%",
			"tasa_cuota": 0.16,
			"activo": 1,
		},
		{
			"name": "IVA_FRONTERA",
			"clave": "IVA_FRONTERA",
			"descripcion": "IVA Frontera 8%",
			"tasa_cuota": 0.08,
			"activo": 1,
		},
		{
			"name": "IVA_TASA_CERO",
			"clave": "IVA_TASA_CERO",
			"descripcion": "IVA Tasa Cero 0%",
			"tasa_cuota": 0.0,
			"activo": 1,
		},
	):
		if not frappe.db.exists("Tasa IVA SAT", tiva["name"]):
			frappe.get_doc({"doctype": "Tasa IVA SAT", **tiva}).insert(ignore_permissions=True)

	# --- 11) Defaults suaves para evitar warnings de "lugar expedición" en branch factories ---
	#     (Si tus factories no los setean, al menos deja un postal general válido)
	frappe.db.set_default("country", "Mexico")
	frappe.db.commit()

	# --- 12) Ejercicios fiscales requeridos por los datos de prueba ---
	#     Los tests fijan fechas de 2025-2026; el bootstrap nativo de ERPNext solo crea el ejercicio del
	#     año en curso, así que al cambiar de año (p. ej. 2027) esas fechas quedan sin Fiscal Year activo
	#     (FiscalYearError). Se siembra una ventana fija (2025-2026, fechas hardcodeadas de los tests) +
	#     móvil (año anterior/actual/siguiente) que se adelanta al rollover anual. Los ejercicios se crean
	#     SIN company (globales) para que `get_fiscal_year` los resuelva con cualquier company — incluida
	#     la que cada test cree en su propio setUpClass después del seed (erpnext.accounts.utils
	#     _get_fiscal_years devuelve los FY sin company para todas). Idempotente, solo entorno de test.
	from frappe.utils import getdate

	cur_year = getdate().year
	fiscal_years = sorted({2025, 2026, cur_year - 1, cur_year, cur_year + 1})
	companies = [c.name for c in frappe.get_all("Company", fields=["name"])]
	for y in fiscal_years:
		fy_name = str(y)
		if frappe.db.exists("Fiscal Year", fy_name):
			continue
		payload = {
			"doctype": "Fiscal Year",
			"year": fy_name,
			"year_start_date": f"{y}-01-01",
			"year_end_date": f"{y}-12-31",
		}
		try:
			frappe.get_doc(dict(payload)).insert(ignore_permissions=True)
		except frappe.NameError:
			# Solapamiento con un Fiscal Year global preexistente (p. ej. los registros `_Test Fiscal
			# Year` que cargan otras suites sin --lightmode): validate_overlap nativo solo bloquea
			# cuando AMBOS ejercicios son globales, así que acotar el nuevo por company lo evita. No
			# ocurre en CI (DB limpio con --lightmode, sin registros _Test).
			doc = frappe.get_doc(dict(payload))
			for co in companies:
				doc.append("companies", {"company": co})
			doc.insert(ignore_permissions=True)
	frappe.db.commit()

	# Reporte rápido
	report = {
		"impuesto_sat": [i for i in ("001", "002", "003") if frappe.db.exists("Impuesto SAT", i)],
		"tasa_iva_sat": [
			t
			for t in ("IVA_NACIONAL", "IVA_FRONTERA", "IVA_TASA_CERO")
			if frappe.db.exists("Tasa IVA SAT", t)
		],
		"warehouse_types": [
			wt
			for wt in ("Stores", "Work In Progress", "Finished Goods", "Transit")
			if frappe.db.exists("Warehouse Type", wt)
		],
		"uoms": [u for u in ("Nos", "Unit", "Piece") if frappe.db.exists("UOM", u)],
		"customer_groups": [
			g for g in ("All Customer Groups", "Individual") if frappe.db.exists("Customer Group", g)
		],
		"territories": [
			t for t in ("All Territories", "Rest Of The World") if frappe.db.exists("Territory", t)
		],
		"item_groups": [g for g in ("All Item Groups", "Products") if frappe.db.exists("Item Group", g)],
		"price_lists": [
			p
			for p in ("Standard Selling (INR)", "Standard Selling (MXN)")
			if frappe.db.exists("Price List", p)
		],
		"items_created": [i for i in ("Test Item Default", "_Test Item") if frappe.db.exists("Item", i)],
		"addenda_types": [
			a
			for a in ("TEST_AUTOMOTIVE", "TEST_RETAIL", "TEST_GENERIC")
			if frappe.db.exists("Addenda Type", a)
		],
		"fiscal_years": [str(y) for y in fiscal_years if frappe.db.exists("Fiscal Year", str(y))],
	}
	print("CI_PRE_REPORT", report)
