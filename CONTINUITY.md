# CONTINUITY.md — facturacion_mexico

**Fecha:** 2026-12-23
**Rama activa:** `feat/fm-user-read-settings`
**Tarea actual:** Permisos de **solo lectura** para el rol `Facturacion Mexico User` sobre
`Facturacion Mexico Company Settings`, `Selling Settings` y `Branch`. En `/ship pr` hacia `main` con
bump **v1.11.1** (PATCH). Sin merge (lo hace el usuario).

---

## Recuperación rápida

Estoy trabajando en:
Conceder `read` (solo lectura) al rol **`Facturacion Mexico User`** sobre la configuración/catálogos que
necesita consultar: `Facturacion Mexico Company Settings` (DocType propio), `Selling Settings` y `Branch`
(nativos de ERPNext). Derivado del análisis de usuarios/perfiles de Actiglobal.

Objetivo inmediato:
`/ship pr` hacia `main` con bump **v1.11.1** (PATCH). Sin merge (lo hace el usuario).

Criterio de avance:
PR verde (CI); tras merge: `/sync-check` + `/ship release` v1.11.1. Despliegue: `bench migrate` (crea el
Custom DocPerm y aplica el perm del DocType propio). Staging/producción por el procedimiento habitual del
servidor (no desde este equipo).

---

## Estado actual (implementado en la rama)

- **`facturacion_fiscal/doctype/facturacion_mexico_company_settings/*.json`:** +perm `Facturacion Mexico
  User` `read=1` en el bloque `permissions` del DocType **propio**.
- **`fixtures/custom_docperm.json` (nuevo):** Custom DocPerm `read=1` (resto `0`) sobre `Selling Settings`
  y `Branch` (nativos). Custom DocPerm, no DocPerm → sobrevive al `reload_doc` de ERPNext en upgrades.
- **`hooks.py`:** declara el fixture `Custom DocPerm` (parent∈{Selling Settings, Branch}, role=FM User).
- **`CHANGELOG.md`:** entrada bajo `[Unreleased]`.
- **`__init__.py`:** bump `1.11.0 → 1.11.1` (PATCH).

Validado en `facturacion-v16.dev`: `bench migrate` limpio; prueba funcional con usuario operativo
(`has_permission`): `read=True`, `write/create/delete=False` en los 3 DocTypes. Sin sobrescribir los
Custom DocPerm preexistentes de Branch (HR User/Manager/ESS intactos). ruff OK.

---

## Decisiones vigentes no evidentes en el código

- **Credenciales PAC no expuestas por el `read`:** `api_key`/`test_api_key` de Company Settings son campos
  `Password` (cifrados en `__Auth`; la lectura devuelve solo el dummy `*****`). El valor real exige
  `get_password()` server-side, ajeno al permiso `read`. Por eso no se cambió ningún `permlevel`.
- **Custom DocPerm (no DocPerm)** sobre DocTypes nativos: elección deliberada por robustez ante upgrades
  de ERPNext (el `reload_doc` del DocType nativo no borra los Custom DocPerm).

### Fuera de alcance
- Asignación del rol a usuarios/perfiles (decisión de negocio). `Facturacion Mexico User` ya forma parte
  del perfil `Billing CFDI`.

---

## No commitear
- `facturacion_mexico/one_offs/*` · `docs/audit/*` · `utils/masters/*` · `scripts/*` locales ·
  `working_docs/private/` · inventario privado (vive fuera del repo).
