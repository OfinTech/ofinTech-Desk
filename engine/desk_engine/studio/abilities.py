"""Agent Studio: abilities, the things an agent may be allowed to call.

An ability is a tool of the registry and nothing else. This module adds no tool, wraps none and changes none: it
is a view. What each ability is (what it reads or does, the role it needs, whether it waits for a person, whether it
reaches outside, how long it may take) is read from the tool itself, so the catalog cannot say something the tool
does not do. The only thing written here by hand is a title in plain words, in the four languages of the
interface, because a tool's own name and description are written for a model and not for an accountant.

A workspace's admin can switch an ability off for every agent of the workspace. The default is on, as it is for
built-in skills.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..agent.tools import Tool
from ..db import now
from ..egress import tool_sends_out
from ..errors import NotFound

if TYPE_CHECKING:
    from ..app import Engine

LANGUAGES = ("en", "ar", "es", "fr")

# Tools that are never an ability. They are the assistant's own plumbing (loading tool groups, reading a skill),
# or they reach past the agent's own task (starting other automation, the people's memory).
NOT_ABILITY_CATEGORIES = frozenset({"meta", "skills", "memory", "workflows"})

# What kind of thing an ability does, worked out from the tool (see ``kind``).
CALCULATE, READ, READ_OUTSIDE, CREATE, WRITE = "calculate", "read", "read_outside", "create", "write"

GROUPS: dict[str, dict[str, str]] = {
    "accounting": {"en": "Accounting system", "ar": "النظام المحاسبي", "es": "Sistema contable",
                   "fr": "Logiciel comptable"},
    "analysis": {"en": "Analysis and close", "ar": "التحليل والإقفال", "es": "Análisis y cierre",
                 "fr": "Analyse et clôture"},
    "collaboration": {"en": "Colleagues", "ar": "الزملاء", "es": "Compañeros", "fr": "Collègues"},
    "costcentres": {"en": "Cost centres", "ar": "مراكز التكلفة", "es": "Centros de coste", "fr": "Centres de coût"},
    "data": {"en": "Datasets", "ar": "مجموعات البيانات", "es": "Conjuntos de datos", "fr": "Jeux de données"},
    "files": {"en": "Files", "ar": "الملفات", "es": "Archivos", "fr": "Fichiers"},
    "finance": {"en": "Ledger and calculations", "ar": "دفتر الأستاذ والحسابات", "es": "Libro mayor y cálculos",
                "fr": "Grand livre et calculs"},
    "google": {"en": "Gmail and Google Drive", "ar": "Gmail و Google Drive", "es": "Gmail y Google Drive",
               "fr": "Gmail et Google Drive"},
    "knowledge": {"en": "Documents and search", "ar": "المستندات والبحث", "es": "Documentos y búsqueda",
                  "fr": "Documents et recherche"},
}

TITLES: dict[str, dict[str, str]] = {
    # accounting system
    "accounting_report": {
        "en": "Read the profit and loss or the balance sheet from the accounting system",
        "ar": "قراءة قائمة الأرباح والخسائر أو الميزانية العمومية من النظام المحاسبي",
        "es": "Leer la cuenta de resultados o el balance del sistema contable",
        "fr": "Lire le compte de résultat ou le bilan dans le logiciel comptable"},
    "list_invoices": {
        "en": "Read customer invoices and supplier bills from the accounting system",
        "ar": "قراءة فواتير العملاء وفواتير الموردين من النظام المحاسبي",
        "es": "Leer las facturas de clientes y de proveedores del sistema contable",
        "fr": "Lire les factures clients et fournisseurs dans le logiciel comptable"},
    "sync_accounting": {
        "en": "Refresh the data synced from the accounting system",
        "ar": "تحديث البيانات المُزامَنة من النظام المحاسبي",
        "es": "Actualizar los datos sincronizados del sistema contable",
        "fr": "Actualiser les données synchronisées depuis le logiciel comptable"},
    # analysis and close
    "financial_kpis": {
        "en": "Read the KPI scorecard", "ar": "قراءة لوحة مؤشرات الأداء",
        "es": "Leer el cuadro de indicadores", "fr": "Lire le tableau des indicateurs"},
    "forecast_report": {
        "en": "Read a forecast and its assumptions", "ar": "قراءة التوقع المالي وافتراضاته",
        "es": "Leer una previsión y sus hipótesis", "fr": "Lire une prévision et ses hypothèses"},
    "kpi_detail": {
        "en": "Read one KPI in detail", "ar": "قراءة تفاصيل مؤشر واحد",
        "es": "Leer un indicador en detalle", "fr": "Lire un indicateur en détail"},
    "month_end_close": {
        "en": "Read where the month-end close stands", "ar": "قراءة حالة إقفال نهاية الشهر",
        "es": "Leer el estado del cierre mensual", "fr": "Lire l’état de la clôture mensuelle"},
    "prepare_month_end_close": {
        "en": "Prepare the month-end close: proposals only, nothing is posted",
        "ar": "تجهيز إقفال نهاية الشهر: مقترحات فقط، ولا يُرحَّل شيء",
        "es": "Preparar el cierre mensual: solo propuestas, no se contabiliza nada",
        "fr": "Préparer la clôture mensuelle : des propositions seulement, rien n’est comptabilisé"},
    "weekly_cash_forecast": {
        "en": "Read the thirteen-week cash forecast", "ar": "قراءة توقع السيولة النقدية لثلاثة عشر أسبوعاً",
        "es": "Leer la previsión de tesorería a trece semanas",
        "fr": "Lire la prévision de trésorerie à treize semaines"},
    # colleagues
    "message_colleague": {
        "en": "Send a message to a member of the workspace", "ar": "إرسال رسالة إلى أحد أعضاء مساحة العمل",
        "es": "Enviar un mensaje a un miembro del espacio de trabajo",
        "fr": "Envoyer un message à un membre de l’espace de travail"},
    # cost centres
    "cost_centre_lines": {
        "en": "Read the ledger lines behind a cost centre", "ar": "قراءة قيود دفتر الأستاذ الخاصة بمركز تكلفة",
        "es": "Leer los apuntes del libro mayor de un centro de coste",
        "fr": "Lire les écritures du grand livre d’un centre de coût"},
    "cost_centre_report": {
        "en": "Read a cost centre's cost, revenue and budget", "ar": "قراءة تكلفة مركز تكلفة وإيراده وموازنته",
        "es": "Leer el coste, los ingresos y el presupuesto de un centro de coste",
        "fr": "Lire les coûts, les produits et le budget d’un centre de coût"},
    "list_cost_centres": {
        "en": "List the cost centres", "ar": "عرض مراكز التكلفة",
        "es": "Listar los centros de coste", "fr": "Lister les centres de coût"},
    # datasets
    "create_dashboard": {
        "en": "Create a dashboard", "ar": "إنشاء لوحة تحكم", "es": "Crear un panel", "fr": "Créer un tableau de bord"},
    "describe_dataset": {
        "en": "Read the columns and the usual values of a dataset",
        "ar": "قراءة أعمدة مجموعة بيانات وقيمها المعتادة",
        "es": "Leer las columnas y los valores habituales de un conjunto de datos",
        "fr": "Lire les colonnes et les valeurs habituelles d’un jeu de données"},
    "list_datasets": {
        "en": "List the datasets", "ar": "عرض مجموعات البيانات",
        "es": "Listar los conjuntos de datos", "fr": "Lister les jeux de données"},
    "query_dataset": {
        "en": "Total and group the figures of a dataset", "ar": "جمع أرقام مجموعة بيانات وتبويبها",
        "es": "Sumar y agrupar las cifras de un conjunto de datos",
        "fr": "Totaliser et regrouper les chiffres d’un jeu de données"},
    # files
    "create_report": {
        "en": "Create a Word report with its Excel workbook", "ar": "إنشاء تقرير Word مع مصنف Excel مرافق له",
        "es": "Crear un informe de Word con su libro de Excel",
        "fr": "Créer un rapport Word avec son classeur Excel"},
    "create_workbook": {
        "en": "Create an Excel workbook whose figures can be traced",
        "ar": "إنشاء مصنف Excel يمكن تتبّع أرقامه إلى مصادرها",
        "es": "Crear un libro de Excel con cifras trazables", "fr": "Créer un classeur Excel aux chiffres traçables"},
    "edit_file": {
        "en": "Edit one of your Excel or Word files", "ar": "تعديل أحد ملفاتك من Excel أو Word",
        "es": "Editar uno de sus archivos de Excel o Word", "fr": "Modifier l’un de vos fichiers Excel ou Word"},
    "get_file_review": {
        "en": "Read the review findings of a file", "ar": "قراءة ملاحظات المراجعة على ملف",
        "es": "Leer las observaciones de la revisión de un archivo",
        "fr": "Lire les remarques de la révision d’un fichier"},
    "inspect_file": {
        "en": "Read one of your Excel or Word files", "ar": "قراءة أحد ملفاتك من Excel أو Word",
        "es": "Leer uno de sus archivos de Excel o Word", "fr": "Lire l’un de vos fichiers Excel ou Word"},
    "open_file_for_editing": {
        "en": "Make a copy of a document that can be edited", "ar": "إنشاء نسخة قابلة للتعديل من مستند",
        "es": "Crear una copia editable de un documento", "fr": "Créer une copie modifiable d’un document"},
    # ledger and calculations
    "account_activity": {
        "en": "Read what was posted on one account", "ar": "قراءة حركة حساب واحد",
        "es": "Leer los movimientos de una cuenta", "fr": "Lire les mouvements d’un compte"},
    "ageing_report": {
        "en": "Read what customers owe and what is owed to suppliers, by age",
        "ar": "قراءة أعمار الذمم المدينة والذمم الدائنة",
        "es": "Leer la antigüedad de los saldos de clientes y de proveedores",
        "fr": "Lire la balance âgée des clients et des fournisseurs"},
    "bank_reconciliation": {
        "en": "Compare a bank statement with the ledger", "ar": "مطابقة كشف الحساب البنكي مع دفتر الأستاذ",
        "es": "Conciliar un extracto bancario con el libro mayor",
        "fr": "Rapprocher un relevé bancaire du grand livre"},
    "calc_arithmetic": {
        "en": "Do exact arithmetic", "ar": "إجراء عمليات حسابية دقيقة",
        "es": "Hacer operaciones aritméticas exactas", "fr": "Faire des calculs arithmétiques exacts"},
    "calc_breakeven": {
        "en": "Calculate the break-even point", "ar": "حساب نقطة التعادل",
        "es": "Calcular el punto de equilibrio", "fr": "Calculer le seuil de rentabilité"},
    "calc_currency_convert": {
        "en": "Convert amounts with a rate you give", "ar": "تحويل المبالغ بسعر صرف تحدده أنت",
        "es": "Convertir importes con un tipo de cambio que usted indica",
        "fr": "Convertir des montants avec un taux que vous donnez"},
    "calc_depreciation": {
        "en": "Calculate a depreciation schedule", "ar": "حساب جدول الإهلاك",
        "es": "Calcular un cuadro de amortización", "fr": "Calculer un plan d’amortissement"},
    "calc_financial_ratios": {
        "en": "Calculate financial ratios", "ar": "حساب النسب المالية",
        "es": "Calcular ratios financieros", "fr": "Calculer des ratios financiers"},
    "calc_growth": {
        "en": "Calculate growth rates", "ar": "حساب معدلات النمو",
        "es": "Calcular tasas de crecimiento", "fr": "Calculer des taux de croissance"},
    "calc_loan_schedule": {
        "en": "Calculate a loan's payment schedule", "ar": "حساب جدول سداد قرض",
        "es": "Calcular el cuadro de pagos de un préstamo", "fr": "Calculer l’échéancier d’un prêt"},
    "calc_npv_irr": {
        "en": "Calculate net present value and internal rate of return",
        "ar": "حساب صافي القيمة الحالية ومعدل العائد الداخلي",
        "es": "Calcular el valor actual neto y la tasa interna de retorno",
        "fr": "Calculer la valeur actuelle nette et le taux de rendement interne"},
    "calc_sales_tax": {
        "en": "Split an amount into net, tax and gross", "ar": "تفكيك مبلغ إلى الصافي والضريبة والإجمالي",
        "es": "Desglosar un importe en base, impuesto y total",
        "fr": "Décomposer un montant en hors taxe, taxe et toutes taxes comprises"},
    "calc_variance": {
        "en": "Calculate the variance between budget and actual", "ar": "حساب الانحراف بين الموازنة والفعلي",
        "es": "Calcular la desviación entre el presupuesto y lo real",
        "fr": "Calculer l’écart entre le budget et le réel"},
    "calc_what_if": {
        "en": "Calculate what a profit becomes after a change", "ar": "حساب ما يصير إليه الربح بعد تغيير",
        "es": "Calcular en qué queda un beneficio tras un cambio",
        "fr": "Calculer ce que devient un résultat après un changement"},
    "calc_xnpv_xirr": {
        "en": "Calculate net present value and rate of return on dated cash flows",
        "ar": "حساب صافي القيمة الحالية ومعدل العائد لتدفقات نقدية مؤرخة",
        "es": "Calcular el valor actual neto y la tasa de retorno con flujos fechados",
        "fr": "Calculer la valeur actuelle nette et le taux de rendement sur des flux datés"},
    "cash_runway": {
        "en": "Read how long the cash lasts", "ar": "قراءة مدى كفاية السيولة النقدية",
        "es": "Leer cuánto dura la tesorería", "fr": "Lire combien de temps dure la trésorerie"},
    "customer_contacts": {
        "en": "Read the saved contact details of customers", "ar": "قراءة بيانات الاتصال المحفوظة للعملاء",
        "es": "Leer los datos de contacto guardados de los clientes",
        "fr": "Lire les coordonnées enregistrées des clients"},
    "financial_statements": {
        "en": "Read the monthly financial statements", "ar": "قراءة القوائم المالية الشهرية",
        "es": "Leer los estados financieros mensuales", "fr": "Lire les états financiers mensuels"},
    "ledger_anomalies": {
        "en": "Read postings that break the usual pattern", "ar": "قراءة القيود الخارجة عن النمط المعتاد",
        "es": "Leer los apuntes que se salen de lo habitual", "fr": "Lire les écritures qui sortent de l’habitude"},
    "ledger_entries": {
        "en": "Read entries of the general ledger", "ar": "قراءة قيود دفتر الأستاذ العام",
        "es": "Leer asientos del libro mayor", "fr": "Lire des écritures du grand livre"},
    "profit_drivers": {
        "en": "Read what explains a month's profit", "ar": "قراءة ما يفسّر ربح الشهر",
        "es": "Leer qué explica el beneficio de un mes", "fr": "Lire ce qui explique le résultat d’un mois"},
    # Gmail and Google Drive
    "drive_add_document": {
        "en": "Add a file from Google Drive to the documents", "ar": "إضافة ملف من Google Drive إلى المستندات",
        "es": "Añadir un archivo de Google Drive a los documentos",
        "fr": "Ajouter un fichier de Google Drive aux documents"},
    "drive_find_spreadsheets": {
        "en": "Find spreadsheets in Google Drive", "ar": "البحث عن جداول البيانات في Google Drive",
        "es": "Buscar hojas de cálculo en Google Drive", "fr": "Chercher des feuilles de calcul dans Google Drive"},
    "drive_import_spreadsheet": {
        "en": "Import a spreadsheet from Google Drive as a dataset",
        "ar": "استيراد جدول بيانات من Google Drive كمجموعة بيانات",
        "es": "Importar una hoja de cálculo de Google Drive como conjunto de datos",
        "fr": "Importer une feuille de calcul de Google Drive comme jeu de données"},
    "gmail_create_draft": {
        "en": "Prepare a Gmail draft for you to send", "ar": "تجهيز مسودة في Gmail لترسلها أنت",
        "es": "Preparar un borrador de Gmail para que lo envíes tú",
        "fr": "Préparer un brouillon Gmail que vous enverrez vous-même"},
    "gmail_import_attachment": {
        "en": "Import an e-mail attachment as a dataset", "ar": "استيراد مرفق بريد إلكتروني كمجموعة بيانات",
        "es": "Importar un adjunto de correo como conjunto de datos",
        "fr": "Importer une pièce jointe comme jeu de données"},
    "gmail_read": {
        "en": "Read one e-mail", "ar": "قراءة رسالة بريد إلكتروني واحدة",
        "es": "Leer un correo", "fr": "Lire un e-mail"},
    "gmail_save_to_documents": {
        "en": "Save an e-mail or its attachment to the documents",
        "ar": "حفظ رسالة بريد إلكتروني أو مرفقها في المستندات",
        "es": "Guardar un correo o su adjunto en los documentos",
        "fr": "Enregistrer un e-mail ou sa pièce jointe dans les documents"},
    "gmail_search": {
        "en": "Search Gmail", "ar": "البحث في Gmail", "es": "Buscar en Gmail", "fr": "Chercher dans Gmail"},
    "gmail_send": {
        "en": "Send an e-mail from Gmail", "ar": "إرسال بريد إلكتروني من Gmail",
        "es": "Enviar un correo desde Gmail", "fr": "Envoyer un e-mail depuis Gmail"},
    # documents and search
    "check_invoice": {
        "en": "Check an invoice's figures against its own text", "ar": "التحقق من أرقام فاتورة مقابل نصها",
        "es": "Comprobar las cifras de una factura con su propio texto",
        "fr": "Vérifier les chiffres d’une facture avec son propre texte"},
    "list_documents": {
        "en": "List the documents", "ar": "عرض المستندات", "es": "Listar los documentos", "fr": "Lister les documents"},
    "read_document": {
        "en": "Read one document", "ar": "قراءة مستند واحد", "es": "Leer un documento", "fr": "Lire un document"},
    "search_documents": {
        "en": "Search the documents", "ar": "البحث في المستندات",
        "es": "Buscar en los documentos", "fr": "Chercher dans les documents"},
    # for an agent this search reads no conversation and no personal memory (agent/knowledge_tools.py)
    "search_workspace": {
        "en": "Search the workspace's saved memory, files and datasets",
        "ar": "البحث في ذاكرة مساحة العمل المحفوظة وملفاتها ومجموعات بياناتها",
        "es": "Buscar en la memoria guardada, los archivos y los conjuntos de datos del espacio de trabajo",
        "fr": "Chercher dans la mémoire enregistrée, les fichiers et les jeux de données de l’espace de travail"},
}


def language(lang: str | None) -> str:
    return lang if lang in LANGUAGES else "en"


def ability_tools(engine: Engine) -> dict[str, Tool]:
    """The tools an agent may be given, by name: built-in tools of the registry, never one from an outside server."""
    return {t.name: t for t in engine.tools.static_tools() if t.category not in NOT_ABILITY_CATEGORIES}


def kind(tool: Tool) -> str:
    """What an ability does, from the tool's own declarations and from nothing else."""
    if tool.needs_approval():
        return WRITE                      # changes or sends something, and waits for a person's approval first
    if tool.pure:
        return CALCULATE                  # arithmetic in code: no data of the workspace, no network
    if tool_sends_out(tool):
        return READ_OUTSIDE               # reads from a connected outside account
    if tool.min_role != "viewer":
        return CREATE                     # makes or refreshes a record of the workspace, with no approval
    return READ


def title(name: str, lang: str | None) -> str:
    """The ability in plain words. A tool nobody has titled yet is shown by its own name, never hidden."""
    entry = TITLES.get(name)
    if entry is None:
        return name.replace("_", " ")
    return entry.get(language(lang)) or entry["en"]


def switched_off(engine: Engine, ws_id: str) -> frozenset[str]:
    """The abilities this workspace's admin has switched off for its agents."""
    return frozenset(r["name"] for r in engine.db.all(
        "SELECT name FROM agent_ability_settings WHERE workspace_id = ? AND enabled = 0", (ws_id,)))


def set_enabled(engine: Engine, ws_id: str, user_id: str, name: str, enabled: bool) -> None:
    if name not in ability_tools(engine):
        raise NotFound("There is no such ability.")
    with engine.db.tx() as c:
        c.execute("INSERT INTO agent_ability_settings (workspace_id, name, enabled, updated_by, updated_at) "
                  "VALUES (?,?,?,?,?) ON CONFLICT(workspace_id, name) DO UPDATE SET enabled = excluded.enabled, "
                  "updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                  (ws_id, name, int(enabled), user_id, now()))
    engine.audit(ws_id, user_id, "agent.ability.on" if enabled else "agent.ability.off", name, resource_type="ability")


def catalog(engine: Engine, ws_id: str, lang: str | None, usable: dict[str, str | None] | None = None) -> list[dict[str, Any]]:
    """Every ability, by group and name. ``usable`` is what stands in the way for one person right now (see
    ``Studio.live``); without it the entry says only what the ability is."""
    lang = language(lang)
    off = switched_off(engine, ws_id)
    out = []
    for name, tool in sorted(ability_tools(engine).items(), key=lambda item: (item[1].category, item[0])):
        group = GROUPS.get(tool.category, {})
        entry: dict[str, Any] = {
            "id": name, "title": title(name, lang), "group": tool.category,
            "group_title": group.get(lang) or group.get("en") or tool.category,
            "description": tool.description, "kind": kind(tool), "needs_approval": tool.needs_approval(),
            "sends_out": tool_sends_out(tool), "min_role": tool.min_role, "timeout_seconds": tool.timeout,
            "parameters": tool.parameters, "enabled": name not in off,
        }
        if usable is not None:
            entry["state"] = usable.get(name)
        out.append(entry)
    return out
