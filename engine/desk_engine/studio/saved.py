"""Agent Studio: an agent from something the Desk already keeps.

A person has already told the Desk what they look at again and again, by saving it: a dashboard, a cost centre
with its budget, a forecast, a month-end close, the targets of their KPIs, a workflow that asks the assistant a
question on a timetable. This module reads those rows as they are saved and answers with a draft configuration for
an agent that looks at the same thing. The draft goes to the builder like a template or a draft proposed from a
sentence: nothing is saved and nothing is switched on until the person has read it and saved it themselves.

**Nothing about a person is read or recorded to make this possible.** What is offered is what somebody saved, by
its name. The module reads the saved rows named in ``listing``, the dataset a widget names, and what decides which
abilities the person who asks can use. It reads none of what the Desk keeps about what people did (the audit log,
sessions, conversations, runs, approvals, notifications, a form that was not saved), and works nothing out from
when or how often anybody did something. It has no table of its own, and writes no row and no audit entry.

**What is taken from a saved thing is not trusted.** Its name, a widget's title, a filter's value and a workflow's
question were written by a member of the workspace, perhaps another one, perhaps long ago. They go through the
checks a person's own words go through (``propose.from_fields``): cleaned of what cannot be seen, refused when they
hold a placeholder or something that looks like a secret, a card number or a bank identifier, and cut to no
length: a sentence that would not fit is left out and the draft says so, rather than say half of a query. A thing
whose own name is refused is not turned into an agent at all: every sentence of the draft would name it. The
abilities a draft ticks are read from the registry and are of the kinds that read or calculate; one that makes or
changes something is offered as a question, never ticked; one this person cannot use is named with the reason. A
timetable is one of the shapes the builder offers, or none. Whether a person reads the result first is not a field.

``tests/test_agent_studio_saved.py`` holds each of these.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from pydantic import ValidationError

from ..data.query import QuerySpec
from ..data.store import find_dataset
from ..db import loads
from ..errors import AppError, Invalid, NotFound
from . import propose, templates
from .abilities import TITLES, ability_tools, kind as kind_of, language, title as ability_title
from .config import DESCRIPTION_CHARS, INSTRUCTIONS_CHARS, NAME_CHARS, RESPONSIBILITY_CHARS, words
from .propose import JOB, WHEN

if TYPE_CHECKING:
    from ..app import Engine

KINDS = ("dashboard", "workflow", "cost_centre", "forecast", "kpis", "close")
LISTED = 50                  # of each kind, the newest
WIDGETS = 10                 # of a dashboard, the first widgets that can each be said in one sentence
VALUES = 12                  # of a filter's list of values; a longer list is not said in a sentence
KPI_TARGETS = "targets"      # the one thing of the kind "kpis": the KPIs of the workspace that have a target
CLOSE_TEMPLATE = "month_end_close"

# What a draft from a saved thing can ask beyond what any draft asks (``propose.QUESTION_CODES``). The interface
# has a sentence for each in its four languages (ui/src/lib/studio.ts).
QUESTION_CODES = ("saved_left_out", "saved_words_not_taken", "saved_timetable_not_taken")

L = dict[str, str]


def _t(en: str, ar: str, es: str, fr: str) -> L:
    return {"en": en, "ar": ar, "es": es, "fr": fr}


# -- words every draft of this module shares ---------------------------------------------------------------------------
_CURRENCY = _t(
    "Amounts are in the workspace's currency. Never add amounts of different currencies together; report each "
    "currency on its own.",
    "المبالغ بعملة مساحة العمل. لا تجمع مبالغ بعملات مختلفة، واذكر كل عملة على حدة.",
    "Los importes están en la moneda del espacio de trabajo. No sumes nunca importes de monedas distintas; informa "
    "de cada moneda por separado.",
    "Les montants sont dans la devise de l’espace de travail. N’additionnez jamais des montants de devises "
    "différentes ; présentez chaque devise séparément.")
_DATA = templates._DATA                                                  # noqa: SLF001 -- the one rule every draft ends with
_REPORTS = _t(
    "You report. You do not change anything in the workspace.",
    "أنت تُعدّ تقريراً فقط. لا تغيّر شيئاً في مساحة العمل.",
    "Tú informas. No cambias nada en el espacio de trabajo.",
    "Vous rendez compte. Vous ne modifiez rien dans l’espace de travail.")

# -- a dashboard: what each widget asks of its dataset, in words --------------------------------------------------------
_AGG: dict[str, L] = {
    "sum": _t("the sum of “{c}”", "مجموع «{c}»", "la suma de «{c}»", "la somme de « {c} »"),
    "avg": _t("the average of “{c}”", "متوسط «{c}»", "la media de «{c}»", "la moyenne de « {c} »"),
    "min": _t("the lowest “{c}”", "أدنى قيمة في «{c}»", "el valor más bajo de «{c}»", "la plus petite valeur de « {c} »"),
    "max": _t("the highest “{c}”", "أعلى قيمة في «{c}»", "el valor más alto de «{c}»", "la plus grande valeur de « {c} »"),
    "count": _t("the number of rows that have “{c}”", "عدد الصفوف التي فيها «{c}»", "el número de filas que tienen «{c}»",
                "le nombre de lignes qui ont « {c} »"),
    "count_distinct": _t("the number of different values of “{c}”", "عدد القيم المختلفة في «{c}»",
                         "el número de valores distintos de «{c}»", "le nombre de valeurs différentes de « {c} »"),
}
_ROWS = _t("the number of rows", "عدد الصفوف", "el número de filas", "le nombre de lignes")
_BY = _t("for each “{c}”", "لكل قيمة في «{c}»", "para cada «{c}»", "pour chaque « {c} »")
_BY_GRAIN: dict[str, L] = {
    "day": _t("for each day of “{c}”", "لكل يوم في «{c}»", "para cada día de «{c}»", "pour chaque jour de « {c} »"),
    "week": _t("for each week of “{c}”", "لكل أسبوع في «{c}»", "para cada semana de «{c}»", "pour chaque semaine de « {c} »"),
    "month": _t("for each month of “{c}”", "لكل شهر في «{c}»", "para cada mes de «{c}»", "pour chaque mois de « {c} »"),
    "quarter": _t("for each quarter of “{c}”", "لكل ربع سنة في «{c}»", "para cada trimestre de «{c}»",
                  "pour chaque trimestre de « {c} »"),
    "year": _t("for each year of “{c}”", "لكل سنة في «{c}»", "para cada año de «{c}»", "pour chaque année de « {c} »"),
    "fiscal_year": _t("for each fiscal year of “{c}”", "لكل سنة مالية في «{c}»", "para cada ejercicio de «{c}»",
                      "pour chaque exercice de « {c} »"),
}
_FILTER: dict[str, L] = {
    "eq": _t("“{c}” is {v}", "«{c}» يساوي {v}", "«{c}» es {v}", "« {c} » est {v}"),
    "ne": _t("“{c}” is not {v}", "«{c}» لا يساوي {v}", "«{c}» no es {v}", "« {c} » n’est pas {v}"),
    "in": _t("“{c}” is one of {v}", "«{c}» من بين {v}", "«{c}» es uno de {v}", "« {c} » est l’un de {v}"),
    "not_in": _t("“{c}” is none of {v}", "«{c}» ليس من بين {v}", "«{c}» no es ninguno de {v}", "« {c} » n’est aucun de {v}"),
    "gt": _t("“{c}” is more than {v}", "«{c}» أكبر من {v}", "«{c}» es mayor que {v}", "« {c} » est supérieur à {v}"),
    "gte": _t("“{c}” is at least {v}", "«{c}» لا يقل عن {v}", "«{c}» es al menos {v}", "« {c} » est au moins {v}"),
    "lt": _t("“{c}” is less than {v}", "«{c}» أقل من {v}", "«{c}» es menor que {v}", "« {c} » est inférieur à {v}"),
    "lte": _t("“{c}” is at most {v}", "«{c}» لا يزيد على {v}", "«{c}» es como máximo {v}", "« {c} » est au plus {v}"),
    "contains": _t("“{c}” contains {v}", "«{c}» يحتوي على {v}", "«{c}» contiene {v}", "« {c} » contient {v}"),
    "between": _t("“{c}” is between {a} and {b}", "«{c}» بين {a} و{b}", "«{c}» está entre {a} y {b}",
                  "« {c} » est entre {a} et {b}"),
    "is_null": _t("“{c}” is empty", "«{c}» فارغ", "«{c}» está vacío", "« {c} » est vide"),
    "not_null": _t("“{c}” is not empty", "«{c}» غير فارغ", "«{c}» no está vacío", "« {c} » n’est pas vide"),
    "last_n_months": _t("“{c}” is within the last {v} months the data holds", "«{c}» ضمن آخر {v} من الأشهر التي في البيانات",
                        "«{c}» está en los últimos {v} meses que tienen los datos",
                        "« {c} » est dans les {v} derniers mois que contiennent les données"),
    "this_fiscal_year": _t("“{c}” is in the fiscal year of the latest date the data holds",
                           "«{c}» في السنة المالية لآخر تاريخ في البيانات",
                           "«{c}» está en el ejercicio de la última fecha que tienen los datos",
                           "« {c} » est dans l’exercice de la dernière date que contiennent les données"),
}
_QUOTED = _t("“{v}”", "«{v}»", "«{v}»", "« {v} »")
_AND = _t(" and ", " و", " y ", " et ")
_COMMA = _t(", ", "، ", ", ", ", ")
_WHERE = _t(", only where ", "، فقط حيث ", ", solo donde ", ", uniquement lorsque ")
_SORT: dict[str, L] = {
    "desc": _t(", highest “{c}” first", "، الأعلى في «{c}» أولاً", ", primero el «{c}» más alto", ", le « {c} » le plus élevé d’abord"),
    "asc": _t(", lowest “{c}” first", "، الأدنى في «{c}» أولاً", ", primero el «{c}» más bajo", ", le « {c} » le plus bas d’abord"),
}
_FIRST = _t(", the first {n} only", "، أول {n} فقط", ", solo los primeros {n}", ", les {n} premiers seulement")
_WIDGET = _t("Report “{title}”: {what}, from the dataset “{dataset}”{where}{order}.",
             "اعرض «{title}»: {what}، من مجموعة البيانات «{dataset}»{where}{order}.",
             "Informa de «{title}»: {what}, del conjunto de datos «{dataset}»{where}{order}.",
             "Présentez « {title} » : {what}, à partir du jeu de données « {dataset} »{where}{order}.")
_DASHBOARD = {
    "description": _t(
        "Reports the figures the dashboard “{name}” shows, worked out again from the data each time it runs.",
        "يعرض الأرقام التي تظهرها لوحة التحكم «{name}»، محسوبة من البيانات من جديد في كل تشغيل.",
        "Informa de las cifras que muestra el panel «{name}», calculadas de nuevo a partir de los datos en cada ejecución.",
        "Présente les chiffres qu’affiche le tableau de bord « {name} », recalculés à partir des données à chaque exécution."),
    "instructions": (
        _t("Work each figure out with a query of the dataset its line names, with the same measure, grouping and "
           "filters. Do not estimate, and do not reuse a figure from an earlier run.",
           "احسب كل رقم باستعلام على مجموعة البيانات المذكورة في سطره، بالمقياس والتجميع والتصفية نفسها. لا تقدّر، ولا تُعد "
           "استخدام رقم من تشغيل سابق.",
           "Calcula cada cifra con una consulta al conjunto de datos que nombra su línea, con la misma medida, la misma "
           "agrupación y los mismos filtros. No estimes ni reutilices una cifra de una ejecución anterior.",
           "Calculez chaque chiffre par une requête sur le jeu de données que nomme sa ligne, avec la même mesure, le même "
           "regroupement et les mêmes filtres. N’estimez pas et ne reprenez pas un chiffre d’une exécution précédente."),
        _t("If a dataset or a column is no longer there, say so for that line and report the others.",
           "إذا لم تعد مجموعة بيانات أو عمود موجوداً فاذكر ذلك لذلك السطر واعرض بقية الأسطر.",
           "Si un conjunto de datos o una columna ya no existe, dilo para esa línea e informa de las demás.",
           "Si un jeu de données ou une colonne n’existe plus, dites-le pour cette ligne et présentez les autres."),
        _CURRENCY),
}

# -- a cost centre --------------------------------------------------------------------------------------------------------
_COST_CENTRE = {
    "description": _t(
        "Follows what the cost centre “{name}” has cost, against its budget where it has one, from the general ledger.",
        "يتابع ما كلّفه مركز التكلفة «{name}»، مقابل موازنته إن وُجدت، من دفتر الأستاذ العام.",
        "Sigue lo que ha costado el centro de coste «{name}», frente a su presupuesto si lo tiene, a partir del libro mayor.",
        "Suit ce qu’a coûté le centre de coût « {name} », par rapport à son budget s’il en a un, à partir du grand livre."),
    "cost": _t("Report what “{name}” has cost to date.", "اعرض ما كلّفه «{name}» حتى تاريخه.",
               "Informa de lo que ha costado «{name}» hasta la fecha.", "Présentez ce qu’a coûté « {name} » à ce jour."),
    "budget": _t("Report the budget of “{name}”, the share of it that is used, and the date it runs out at the current pace.",
                 "اعرض موازنة «{name}» والنسبة المستخدمة منها والتاريخ الذي تنفد فيه بالوتيرة الحالية.",
                 "Informa del presupuesto de «{name}», de la parte utilizada y de la fecha en que se agota al ritmo actual.",
                 "Présentez le budget de « {name} », la part utilisée et la date à laquelle il sera épuisé au rythme actuel."),
    "lines": _t("List the largest cost lines picked up for “{name}”, with their dates and descriptions.",
                "اذكر أكبر بنود التكلفة المحتسبة على «{name}» مع تواريخها وأوصافها.",
                "Enumera las mayores líneas de coste recogidas para «{name}», con sus fechas y descripciones.",
                "Listez les plus grosses lignes de coût retenues pour « {name} », avec leurs dates et leurs libellés."),
    "paid": _t("Say how much of the cost was paid from the bank and how much is still unpaid.",
               "بيّن كم دُفع من التكلفة من البنك وكم لم يُدفع بعد.",
               "Indica cuánto del coste se pagó desde el banco y cuánto sigue sin pagar.",
               "Indiquez quelle part du coût a été payée par la banque et quelle part reste impayée."),
    "instructions": (
        _t("The cost centre is “{name}”. Take every figure from its own report. Do not add lines up yourself when the "
           "report gives the total.",
           "مركز التكلفة هو «{name}». خذ كل رقم من تقريره. لا تجمع البنود بنفسك إذا كان التقرير يعطي الإجمالي.",
           "El centro de coste es «{name}». Toma cada cifra de su propio informe. No sumes líneas por tu cuenta cuando el "
           "informe da el total.",
           "Le centre de coût est « {name} ». Prenez chaque chiffre dans son propre rapport. N’additionnez pas vous-même "
           "les lignes quand le rapport donne le total."),
        _CURRENCY),
}

# -- a forecast -----------------------------------------------------------------------------------------------------------
_FORECAST = {
    "description": _t(
        "Compares what the books show with the forecast “{name}”.",
        "يقارن ما تظهره الدفاتر بالتوقعات «{name}».",
        "Compara lo que muestran los libros con la previsión «{name}».",
        "Compare ce que montrent les comptes avec la prévision « {name} »."),
    "responsibilities": (
        _t("Report revenue, net profit and cash for the latest month the books hold, against the forecast “{name}”.",
           "اعرض الإيرادات وصافي الربح والنقد لآخر شهر في الدفاتر مقابل التوقعات «{name}».",
           "Informa de los ingresos, el beneficio neto y la tesorería del último mes que tienen los libros, frente a la "
           "previsión «{name}».",
           "Présentez le chiffre d’affaires, le résultat net et la trésorerie du dernier mois des comptes, par rapport à la "
           "prévision « {name} »."),
        _t("Name the lines that are furthest from the forecast, with the difference.",
           "اذكر البنود الأبعد عن التوقعات مع مقدار الفرق.",
           "Nombra las líneas que más se alejan de la previsión, con la diferencia.",
           "Citez les lignes les plus éloignées de la prévision, avec l’écart."),
        _t("Say which month the forecast shows the lowest cash in, and how long the cash lasts as the books stand.",
           "بيّن الشهر الذي تظهر فيه التوقعات أدنى رصيد نقدي، وكم يكفي النقد بحسب الدفاتر الآن.",
           "Indica en qué mes la previsión muestra la tesorería más baja y cuánto dura la tesorería según los libros.",
           "Indiquez le mois où la prévision montre la trésorerie la plus basse, et combien de temps la trésorerie tient "
           "d’après les comptes.")),
    "instructions": (
        _t("The forecast is “{name}”. Take the forecast's figures from the forecast and the actual figures from the "
           "statements, and say for each figure which of the two it is.",
           "التوقعات هي «{name}». خذ أرقام التوقعات من التوقعات والأرقام الفعلية من القوائم المالية، وبيّن لكل رقم من أيهما هو.",
           "La previsión es «{name}». Toma las cifras previstas de la previsión y las reales de los estados financieros, e "
           "indica para cada cifra de cuál de las dos se trata.",
           "La prévision est « {name} ». Prenez les chiffres prévus dans la prévision et les chiffres réels dans les états "
           "financiers, et dites pour chaque chiffre duquel des deux il s’agit."),
        _t("A forecast is somebody's assumption. Do not call a difference from it an error.",
           "التوقعات افتراض وضعه شخص. لا تصف الفرق عنها بأنه خطأ.",
           "Una previsión es la hipótesis de alguien. No llames error a una diferencia respecto a ella.",
           "Une prévision est l’hypothèse de quelqu’un. Ne qualifiez pas d’erreur un écart par rapport à elle."),
        _CURRENCY),
}

# -- the KPIs that have a target ------------------------------------------------------------------------------------------
_KPIS = {
    "name": _t("KPIs against their targets", "مؤشرات الأداء مقابل مستهدفاتها", "KPI frente a sus objetivos",
               "Indicateurs par rapport à leurs objectifs"),
    "description": _t(
        "Reports the KPIs that have a target or a warning level, and which of them are off it.",
        "يعرض مؤشرات الأداء التي لها مستهدف أو حد تنبيه، وأيها خارج عنه.",
        "Informa de los KPI que tienen un objetivo o un nivel de aviso, y de cuáles se han desviado.",
        "Présente les indicateurs qui ont un objectif ou un seuil d’alerte, et ceux qui s’en écartent."),
    "responsibilities": (
        _t("Report every KPI that has a target or a warning level, for the latest month, with its target beside it.",
           "اعرض كل مؤشر أداء له مستهدف أو حد تنبيه لآخر شهر، ومستهدفه بجانبه.",
           "Informa de cada KPI que tiene un objetivo o un nivel de aviso, para el último mes, con su objetivo al lado.",
           "Présentez chaque indicateur qui a un objectif ou un seuil d’alerte, pour le dernier mois, avec son objectif à côté."),
        _t("Name the KPIs that are short of their target or past their warning level, the furthest first.",
           "اذكر المؤشرات التي لم تبلغ مستهدفها أو تجاوزت حد التنبيه، الأبعد أولاً.",
           "Nombra los KPI que no alcanzan su objetivo o superan su nivel de aviso, primero los más alejados.",
           "Citez les indicateurs en deçà de leur objectif ou au-delà de leur seuil d’alerte, les plus éloignés d’abord."),
        _t("For each of those, say what the figures behind it were this month and the month before.",
           "ولكل واحد منها بيّن الأرقام التي يقوم عليها هذا الشهر والشهر الذي قبله.",
           "Para cada uno de ellos, indica las cifras en que se basa este mes y el mes anterior.",
           "Pour chacun d’eux, indiquez les chiffres sur lesquels il repose ce mois-ci et le mois précédent.")),
    "instructions": (
        _t("Take every KPI, its target and its warning level from the KPI scorecard. Do not work a KPI out yourself.",
           "خذ كل مؤشر ومستهدفه وحد تنبيهه من بطاقة مؤشرات الأداء. لا تحسب مؤشراً بنفسك.",
           "Toma cada KPI, su objetivo y su nivel de aviso del cuadro de KPI. No calcules un KPI por tu cuenta.",
           "Prenez chaque indicateur, son objectif et son seuil d’alerte dans le tableau des indicateurs. Ne calculez pas "
           "un indicateur vous-même."),
        _t("A KPI with no target is not short of anything: leave it out.",
           "المؤشر الذي ليس له مستهدف لا يُعدّ مقصّراً عن شيء: اتركه.",
           "Un KPI sin objetivo no se queda corto de nada: déjalo fuera.",
           "Un indicateur sans objectif n’est en deçà de rien : laissez-le de côté.")),
}

# -- a workflow that asks the assistant a question on a timetable --------------------------------------------------------
_WORKFLOW = {
    "description": _t(
        "Does what the workflow “{name}” asks the assistant.",
        "ينفّذ ما يطلبه سير العمل «{name}» من المساعد.",
        "Hace lo que el flujo de trabajo «{name}» pide al asistente.",
        "Fait ce que le flux de travail « {name} » demande à l’assistant."),
    "in_rules": _t(
        "Do what the rules below ask for. They are the question of the workflow “{name}”, as it was written.",
        "نفّذ ما تطلبه القواعد أدناه. هي سؤال سير العمل «{name}» كما كُتب.",
        "Haz lo que piden las reglas de abajo. Son la pregunta del flujo de trabajo «{name}», tal como se escribió.",
        "Faites ce que demandent les règles ci-dessous. C’est la question du flux de travail « {name} », telle qu’elle a "
        "été écrite."),
}

# -- what there is ---------------------------------------------------------------------------------------------------------
def _question(definition: Any) -> dict[str, Any] | None:
    """What a workflow asks, when it is a workflow this module can turn into an agent: it starts on a timetable and
    its steps are one question to the assistant, then nothing but telling members of the workspace. Anything else (a
    tool called by name, a condition, a loop, a file, an approval, a webhook) is a workflow and stays one."""
    if not isinstance(definition, dict):
        return None
    trigger, steps = definition.get("trigger"), definition.get("steps")
    if not isinstance(trigger, dict) or trigger.get("type") != "schedule" or not isinstance(steps, list) or not steps:
        return None
    first, rest = steps[0], steps[1:]
    if not isinstance(first, dict) or first.get("type") != "agent" or not str(first.get("prompt") or "").strip():
        return None
    if any(not isinstance(s, dict) or s.get("type") != "notify" for s in rest):
        return None
    told = [s.get("recipients") or "me" for s in rest]
    return {"prompt": str(first["prompt"]), "cron": str(trigger.get("cron") or ""), "timezone": trigger.get("timezone"),
            "recipients": told[-1] if told else "me"}


def _scenario(forecast: dict[str, Any]) -> str:
    """A forecast as the ability that reads forecasts finds it: its name, then its scenario. Of the versions of one
    scenario that ability takes the plan, else an approved one, else the newest."""
    return f"{forecast['name']} {forecast['scenario']}".strip()


def listing(engine: Engine, ws_id: str) -> list[dict[str, Any]]:
    """What a draft can be made from in this workspace: every one of them something a member saved, by its name,
    the newest of each kind first. Every member can already read each of them on its own page."""
    db = engine.db
    out: list[dict[str, Any]] = []
    for d in db.all("SELECT id, name, widgets, updated_at FROM dashboards WHERE workspace_id = ? ORDER BY updated_at DESC, "
                    "id LIMIT ?", (ws_id, LISTED)):
        widgets = loads(d["widgets"], []) or []
        if widgets:
            out.append({"kind": "dashboard", "id": d["id"], "name": d["name"], "count": len(widgets),
                        "updated_at": d["updated_at"]})
    for w in db.all("SELECT id, name, definition, updated_at FROM workflows WHERE workspace_id = ? AND agent_id IS NULL "
                    "ORDER BY updated_at DESC, id LIMIT ?", (ws_id, LISTED)):
        if _question(loads(w["definition"], None)) is not None:
            out.append({"kind": "workflow", "id": w["id"], "name": w["name"], "count": None, "updated_at": w["updated_at"]})
    for c in db.all("SELECT id, name, updated_at FROM cost_centres WHERE workspace_id = ? AND status = 'active' ORDER BY "
                    "updated_at DESC, id LIMIT ?", (ws_id, LISTED)):
        out.append({"kind": "cost_centre", "id": c["id"], "name": c["name"], "count": None, "updated_at": c["updated_at"]})
    # a forecast is offered once for each of its scenarios: the newest version that has not been put away
    for f in db.all("SELECT f.id, f.name, f.scenario, f.updated_at FROM forecasts f WHERE f.workspace_id = ? AND f.version = "
                    "(SELECT MAX(x.version) FROM forecasts x WHERE x.workspace_id = f.workspace_id AND x.group_id = f.group_id "
                    "AND x.scenario = f.scenario AND x.status != 'archived') "
                    "ORDER BY f.updated_at DESC, f.id LIMIT ?", (ws_id, LISTED)):
        out.append({"kind": "forecast", "id": f["id"], "name": _scenario(f), "count": None, "updated_at": f["updated_at"]})
    targets = db.one("SELECT COUNT(*) AS n, MAX(updated_at) AS at FROM kpi_settings WHERE workspace_id = ? AND enabled = 1 "
                     "AND (target IS NOT NULL OR warn IS NOT NULL)", (ws_id,))
    if targets and targets["n"]:
        out.append({"kind": "kpis", "id": KPI_TARGETS, "name": "", "count": targets["n"], "updated_at": targets["at"]})
    close = db.one("SELECT id, month, updated_at FROM close_runs WHERE workspace_id = ? ORDER BY month DESC, updated_at DESC "
                   "LIMIT 1", (ws_id,))
    if close:
        out.append({"kind": "close", "id": close["id"], "name": close["month"], "count": None, "updated_at": close["updated_at"]})
    return out


# -- a saved thing as the fields of a draft -------------------------------------------------------------------------------
class _Draft:
    """The fields of a draft as this module fills them in, and what it has to tell the person about them."""

    def __init__(self, kind: str, name: Any, lang: str) -> None:
        self.kind, self.lang = kind, lang
        self.questions: list[dict[str, Any]] = []
        named = propose._text(name, NAME_CHARS)                          # noqa: SLF001 -- a person's words, checked as such
        if named is None or named != " ".join(str(name).split()):
            # A placeholder, something that looks like a secret, a character nobody can see, or longer than a name
            # may be. Every sentence of the draft would name the thing, and an ability finds it by its name.
            raise Invalid("Its name cannot be used in an agent's words as it is. Rename it, and try again.",
                          code="saved_name_refused")
        self.name = named
        self.fields: dict[str, Any] = {"name": named, "recipients": "me"}

    def said(self, text: L, **more: Any) -> str:
        return text[self.lang].format(name=self.name, **more)

    def not_taken(self, what: str) -> None:
        self.questions.append({"code": "saved_words_not_taken", "step": JOB, "names": [what]})


def _value(value: Any, lang: str) -> str | None:
    """One value of a filter as it is said in a sentence, or nothing for a value that is not a plain one."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        # as a person would type it: no exponent, no digits that are not there
        return format(value, "f").rstrip("0").rstrip(".") if value == value and abs(value) < 1e15 else None
    if isinstance(value, str) and value.strip() and "\n" not in value and len(value) <= 80:
        return _QUOTED[lang].format(v=value.strip())
    return None


def _filter(f: Any, column: str, lang: str) -> str | None:
    op, value = f.op, f.value
    if op in ("is_null", "not_null", "this_fiscal_year"):
        return _FILTER[op][lang].format(c=column)
    if op == "last_n_months":
        months = 12 if value is None else value
        return _FILTER[op][lang].format(c=column, v=months) if isinstance(months, int) and not isinstance(months, bool) \
            and 0 < months <= 600 else None
    if op == "between":
        ends = [_value(v, lang) for v in value] if isinstance(value, list) and len(value) == 2 else [None]
        return _FILTER[op][lang].format(c=column, a=ends[0], b=ends[1]) if all(ends) else None
    if op in ("in", "not_in"):
        values = value if isinstance(value, list) else [value]
        said = [_value(v, lang) for v in values]
        if not said or len(said) > VALUES or not all(said):
            return None
        return _FILTER[op][lang].format(c=column, v=_COMMA[lang].join(s for s in said if s))
    one = _value(value, lang)
    return _FILTER[op][lang].format(c=column, v=one) if one is not None and op in _FILTER else None


def widget_sentence(engine: Engine, ws_id: str, widget: Any, lang: str) -> str | None:
    """What a widget asks of its dataset, as one sentence a person can read and change, or nothing when it cannot be
    said whole: a query this Desk cannot read, a dataset or a column that is gone, a filter whose value is not a
    plain one or is a list too long to say, more than one order, or a sentence longer than a responsibility may be.
    Half a query is never said. A column is called what its dataset calls it."""
    if not isinstance(widget, dict):
        return None
    title = propose._text(widget.get("title"), 120)                      # noqa: SLF001
    try:
        spec = QuerySpec.model_validate(widget.get("query"))
        dataset = find_dataset(engine, ws_id, spec.dataset)
    except (ValidationError, AppError):
        return None
    if title is None or not spec.measures or len(spec.sort) > 1:
        return None
    columns = dataset.get("columns") or []
    by_name = {str(c.get("name", "")).lower(): c for c in columns} | {str(c.get("key")): c for c in columns}

    def col(name: str | None) -> str | None:
        found = by_name.get(str(name).lower()) or by_name.get(str(name))
        return str(found["name"]) if found else None

    measures = [_ROWS[lang] if m.column is None and m.agg == "count" else
                _AGG[m.agg][lang].format(c=col(m.column)) if col(m.column) else None for m in spec.measures]
    groups = [(_BY_GRAIN[g.grain] if g.grain else _BY)[lang].format(c=col(g.column)) if col(g.column) else None
              for g in spec.group_by]
    filters = [_filter(f, col(f.column) or "", lang) if col(f.column) else None for f in spec.filters]
    if not all(measures) or not all(groups) or not all(filters):
        return None
    what = _AND[lang].join(m for m in measures if m) + ("".join(" " + g for g in groups if g))
    # an order is by a column or by what a measure is called; it is said as the widget says it
    order = "".join(_SORT[s.dir][lang].format(c=col(s.by) or s.by) for s in spec.sort)
    if spec.limit != QuerySpec.model_fields["limit"].default:
        order += _FIRST[lang].format(n=spec.limit)
    sentence = _WIDGET[lang].format(title=title, what=what, dataset=dataset["name"],
                                    where=_WHERE[lang] + _AND[lang].join(f for f in filters if f) if filters else "",
                                    order=order)
    return sentence if len(sentence) <= RESPONSIBILITY_CHARS else None


def _dashboard(engine: Engine, workspace: dict[str, Any], item_id: str, lang: str) -> _Draft:
    row = engine.db.one("SELECT name, widgets FROM dashboards WHERE id = ? AND workspace_id = ?", (item_id, workspace["id"]))
    if row is None:
        raise NotFound("Dashboard not found.")
    draft = _Draft("dashboard", row["name"], lang)
    widgets = loads(row["widgets"], []) or []
    said, left_out = [], []
    for widget in widgets:
        sentence = widget_sentence(engine, workspace["id"], widget, lang) if len(said) < WIDGETS else None
        # a sentence that would be refused as a person's words (a filter's value that looks like a secret, a title
        # that holds a placeholder) is not said
        kept = propose._text(sentence, RESPONSIBILITY_CHARS) if sentence is not None else None   # noqa: SLF001
        if kept is not None:
            said.append(kept)
        else:
            left_out.append(str(widget.get("title") or "") if isinstance(widget, dict) else "")
    if left_out:
        draft.questions.append({"code": "saved_left_out", "step": JOB, "count": len(left_out),
                                "names": [t for t in (propose._text(n, 80) for n in left_out[:20]) if t]})  # noqa: SLF001
    draft.fields |= {"description": draft.said(_DASHBOARD["description"]), "responsibilities": said,
                     "instructions": "\n".join([*(t[lang] for t in _DASHBOARD["instructions"]), _DATA[lang], _REPORTS[lang]]),
                     "abilities": ["query_dataset", "describe_dataset"], "schedule": {"every": "week", "weekday": 1, "hour": 8}}
    return draft


def _cost_centre(engine: Engine, workspace: dict[str, Any], item_id: str, lang: str) -> _Draft:
    row = engine.db.one("SELECT c.id, c.name, c.budget_amount, (SELECT COUNT(*) FROM cost_centre_budget_lines b WHERE "
                        "b.cost_centre_id = c.id) AS budget_lines FROM cost_centres c WHERE c.id = ? AND c.workspace_id = ?",
                        (item_id, workspace["id"]))
    if row is None:
        raise NotFound("Cost centre not found.")
    draft = _Draft("cost_centre", row["name"], lang)
    budgeted = row["budget_amount"] is not None or bool(row["budget_lines"])
    duties = [_COST_CENTRE["cost"], *([_COST_CENTRE["budget"]] if budgeted else []), _COST_CENTRE["lines"], _COST_CENTRE["paid"]]
    draft.fields |= {"description": draft.said(_COST_CENTRE["description"]), "responsibilities": [draft.said(d) for d in duties],
                     "instructions": "\n".join([*(draft.said(t) for t in _COST_CENTRE["instructions"]), _DATA[lang], _REPORTS[lang]]),
                     "abilities": ["cost_centre_report", "cost_centre_lines"],
                     "schedule": {"every": "month", "month_day": 3, "hour": 8}}
    return draft


def _forecast(engine: Engine, workspace: dict[str, Any], item_id: str, lang: str) -> _Draft:
    row = engine.db.one("SELECT name, scenario FROM forecasts WHERE id = ? AND workspace_id = ?", (item_id, workspace["id"]))
    if row is None:
        raise NotFound("Forecast not found.")
    draft = _Draft("forecast", _scenario(row), lang)
    draft.fields |= {"description": draft.said(_FORECAST["description"]),
                     "responsibilities": [draft.said(d) for d in _FORECAST["responsibilities"]],
                     "instructions": "\n".join([*(draft.said(t) for t in _FORECAST["instructions"]), _DATA[lang], _REPORTS[lang]]),
                     "abilities": ["forecast_report", "financial_statements", "cash_runway"],
                     "schedule": {"every": "month", "month_day": 5, "hour": 8}}
    return draft


def _kpis(engine: Engine, workspace: dict[str, Any], item_id: str, lang: str) -> _Draft:
    has = engine.db.scalar("SELECT COUNT(*) FROM kpi_settings WHERE workspace_id = ? AND enabled = 1 AND (target IS NOT NULL "
                           "OR warn IS NOT NULL)", (workspace["id"],))
    if item_id != KPI_TARGETS or not has:
        raise NotFound("No KPI of this workspace has a target.")
    draft = _Draft("kpis", _KPIS["name"][lang], lang)
    draft.name = ""                                 # there is one such thing in a workspace, and it has no name of its own
    draft.fields |= {"description": _KPIS["description"][lang], "responsibilities": [d[lang] for d in _KPIS["responsibilities"]],
                     "instructions": "\n".join([*(t[lang] for t in _KPIS["instructions"]), _DATA[lang], _REPORTS[lang]]),
                     "abilities": ["financial_kpis", "kpi_detail"], "schedule": {"every": "month", "month_day": 5, "hour": 8}}
    return draft


_CRON = re.compile(r"^(\d{1,2}) (\d{1,2}) (\*|\d{1,2}) \* (\*|[0-6]|1-5|0-4)$")


def timetable_shape(cron: str) -> dict[str, Any] | None:
    """A workflow's own timetable as one of the shapes the builder offers, or nothing. It is taken only when the
    shape says exactly the same times: a timetable is never moved to the nearest one that fits."""
    plain = " ".join(str(cron).split())
    m = _CRON.match(plain)
    if not m:
        return None
    at = {"hour": int(m[2]), "minute": int(m[1])}
    dom, dow = m[3], m[4]
    if dom == "*":
        shape = {"*": {"every": "day"}, "1-5": {"every": "mon_fri"}, "0-4": {"every": "sun_thu"}}.get(dow) or \
            {"every": "week", "weekday": int(dow)}
    elif dow == "*":
        shape = {"every": "month", "month_day": int(dom)}
    else:
        return None
    shape |= at
    made = propose._cron(shape.get("every"), shape.get("weekday"), shape.get("month_day"), shape["hour"], shape["minute"])  # noqa: SLF001
    return shape if made == plain else None


def _workflow(engine: Engine, workspace: dict[str, Any], item_id: str, lang: str) -> _Draft:
    row = engine.db.one("SELECT name, description, definition FROM workflows WHERE id = ? AND workspace_id = ? AND agent_id "
                        "IS NULL", (item_id, workspace["id"]))
    asked = _question(loads(row["definition"], None)) if row else None
    if row is None or asked is None:
        raise NotFound("No workflow of this workspace asks the assistant one question on a timetable under that id.")
    draft = _Draft("workflow", row["name"], lang)
    described = propose._text(row["description"], DESCRIPTION_CHARS)       # noqa: SLF001
    draft.fields["description"] = described or draft.said(_WORKFLOW["description"])
    prompt = asked["prompt"].strip()
    try:
        one_line, as_written = words(prompt), words(prompt, lines=True)
    except ValueError:
        one_line = as_written = None             # it holds a placeholder, or something that looks like a secret
    if one_line and len(one_line) <= RESPONSIBILITY_CHARS:
        draft.fields |= {"responsibilities": [one_line], "instructions": _DATA[lang]}
    elif as_written and len(as_written) <= INSTRUCTIONS_CHARS:
        with_rule = f"{as_written}\n{_DATA[lang]}"
        draft.fields |= {"responsibilities": [draft.said(_WORKFLOW["in_rules"])],
                         "instructions": with_rule if len(with_rule) <= INSTRUCTIONS_CHARS else as_written}
    else:
        # not carried: the person writes what the agent does. A question is never cut to fit.
        draft.not_taken("question")
        draft.fields |= {"responsibilities": [], "instructions": ""}
    # which abilities the question needs is guessed from its words, by the plain rules a sentence is read with
    catalog = {name: TITLES.get(name, {}) | {"en": ability_title(name, "en")} for name in ability_tools(engine)}
    guessed = propose.rules_fields((one_line or "")[:propose.SENTENCE_CHARS], lang, catalog) if one_line else {}
    draft.fields["abilities"] = [a for a in guessed.get("abilities") or [] if isinstance(a, str)]
    shape = timetable_shape(asked["cron"])
    own_zone = asked["timezone"] and asked["timezone"] != workspace.get("timezone")
    if shape is not None and not own_zone:
        draft.fields["schedule"] = shape
    else:
        draft.questions.append({"code": "saved_timetable_not_taken", "step": WHEN})
    if asked["recipients"] in propose.RECIPIENTS:
        draft.fields["recipients"] = asked["recipients"]
    return draft


_BUILD = {"dashboard": _dashboard, "cost_centre": _cost_centre, "forecast": _forecast, "kpis": _kpis, "workflow": _workflow}


def draft(engine: Engine, workspace: dict[str, Any], user_id: str, kind: str, item_id: str, lang: str | None) -> dict[str, Any]:
    """A saved thing of this workspace as a draft for this person, with what it leaves for them to decide. Saves
    nothing, and writes nothing down. The answer has the shape of a draft proposed from a sentence (``propose.py``),
    so the builder opens it like one."""
    lang = language(lang)
    if kind == "close":
        row = engine.db.one("SELECT id, month FROM close_runs WHERE id = ? AND workspace_id = ?", (item_id, workspace["id"]))
        if row is None:
            raise NotFound("Close not found.")
        # the month-end close is one of the five templates: the same words, checked the same way
        out = templates.draft(engine, workspace, user_id, CLOSE_TEMPLATE, lang)
        return out | {"source": "saved", "from": {"kind": kind, "id": row["id"], "name": row["month"]}}
    if kind not in _BUILD:
        raise NotFound("Nothing of that kind can be turned into an agent.")
    built = _BUILD[kind](engine, workspace, item_id, lang)
    tools = ability_tools(engine)
    usable = engine.studio.live(workspace, user_id).abilities
    out = propose.from_fields(built.fields, "", usable, {name: kind_of(tool) for name, tool in tools.items()})
    out["questions"] += built.questions
    return out | {"source": "saved", "why_rules": None, "from": {"kind": kind, "id": item_id, "name": built.name}}
