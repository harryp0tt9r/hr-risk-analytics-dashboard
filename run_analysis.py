"""Пересчитать демонстрационную модель и собрать отчёты."""

import argparse
import csv
from html import escape
import json
from pathlib import Path

from ab_test import simulate
from model import calculate


ROOT = Path(__file__).resolve().parent


def decimal(value, places=3):
    return f"{value:.{places}f}".replace(".", ",")


def percent(value):
    return decimal(100 * value, 2) + "%" if value is not None else "—"


def money(value):
    return f"{value:,.0f}".replace(",", " ") + " ₽"


def table(headers, rows):
    head = "".join(f"<th scope='col'>{escape(str(value))}</th>" for value in headers)
    body = []
    for row in rows:
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in row)
        body.append(f"<tr>{cells}</tr>")
    return f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def bar(label, value):
    width = max(0, min(100, 100 * value))
    return (
        f"<div class='bar-row'><span>{escape(label)}</span>"
        f"<div class='track'><div style='width:{width:.2f}%' class='bar'></div></div>"
        f"<strong>{decimal(value)}</strong></div>"
    )


def blocks(report, groups, stats):
    core, risk, maturity = (report[key] for key in ("core", "risk", "maturity"))
    reserve = report["reserve_total"]
    top = report["priorities"][:10]
    modules = report["modules"]
    if top:
        opportunity = decimal(top[0]["uplift"], 5)
        priority = f"Наибольший прирост по модели даёт показатель «{top[0]['name']}» ({top[0]['code']}) — {opportunity}."
    else:
        priority = "Показатели достигли порога зелёной зоны."
    gap = decimal(core["gap"], 5)
    delta = decimal(stats["difference"] * 100, 2)
    interval = f'{decimal(stats["ci_low"] * 100, 2)} – {decimal(stats["ci_high"] * 100, 2)}'
    brief = (
        f"Индекс {decimal(core['score'], 4)}. Уровень — {core['level'].lower()}. "
        f"Разрыв до цели — {gap}. {priority} "
        f"Сильнее всего индекс падает при реализации риска {risk['largest_drop']}."
    )
    scores = (
        ("Индекс эффективности", decimal(core["score"], 4), core["level"]),
        ("Достоверность данных", decimal(core["quality"]), core["status"]),
        ("Кадровый риск", decimal(risk["score"]), risk["zone"]),
        ("Зрелость методики", decimal(maturity["score"]), maturity["level"]),
    )
    cards = "".join(
        f"<div class='card'><span>{name}</span><strong>{value}</strong><small>{label}</small></div>"
        for name, value, label in scores
    )
    module_chart = "".join(bar(row["name"], row["score"]) for row in modules)
    module_table = table(("Модуль", "Вес", "Зелёные", "Внимание", "Критические"), (
        (row["name"], decimal(row["weight"], 4), row["green"], row["attention"], row["critical"])
        for row in modules
    ))
    priority_table = table(("Место", "Код", "Показатель", "Прирост ИЭ", "Накоплено", "Срок"), (
        (row["rank"], row["code"], row["name"], decimal(row["uplift"], 5),
         percent(row["cumulative"]), row["deadline"]) for row in top
    ))
    risks_table = table(("Код", "Риск", "Вероятность", "ИЭ при реализации", "Ожидаемая потеря"), (
        (row["code"], row["name"], percent(row["probability"]), decimal(row["stress_score"], 4),
         decimal(row["expected_loss"], 4)) for row in report["risks"]
    ))
    reserve_table = table(("Код", "Резервист", "Индекс", "ROI", "Готовность"), (
        (row["code"], row["name"], decimal(row["score"]),
         percent(row["roi"]), row["status"])
        for row in report["reserve"]
    ))
    linked_table = table(("Код", "Отчётное", "Расчётное", "Разница", "Допуск", "Сверка"), (
        (row["code"], row["reported"], decimal(row["actual"], 2), decimal(row["difference"], 2),
         row["tolerance"], row["status"]) for row in report["linked"]
    ))
    quality_table = table(("Контроль", "Нарушений"), core["checks"].items())
    method_table = table(("Компонент", "Значение"), (
        (key, decimal(value, 4)) for key, value in maturity["components"].items()
    ))
    ab_table = table(("Группа", "Формат", "Участников", "Завершили план", "Доля"), (
        (row["variant"], row["name"], row["size"], row["completed"], percent(row["conversion"]))
        for row in groups
    ))
    return f"""
<h1>Кадровая аналитика на Python</h1>
<p class="subtitle">Стажировка аналитика · демонстрационные данные</p>
<nav aria-label="Разделы">
<a href="#modules">Модули</a><a href="#priorities">Приоритеты</a><a href="#risks">Стресс-тест</a>
<a href="#reserve">Резерв</a><a href="#quality">Качество</a><a href="#experiment">A/B-тест</a>
<a href="management-brief.md">Справка</a>
</nav>
<div class="cards">{cards}</div>
<section><h2>Главный вывод</h2><p>{escape(brief)}</p></section>
<section id="modules"><h2>Профиль функциональных модулей</h2>
<div class="profile">{module_chart}</div><details><summary>Веса и распределение по зонам</summary>{module_table}</details></section>
<section id="priorities"><h2>Приоритеты по чувствительности</h2>
<p>При переводе показателей в зелёную зону индекс по модели вырастет до
<strong>{decimal(report['opportunity']['score_if_green'], 4)}</strong>. Расчёт оценивает потенциал роста индекса.</p>
{priority_table}<p><a href="sensitivity.csv">Выгрузка чувствительности</a></p></section>
<section id="risks"><h2>Стресс-тест кадровых рисков</h2>
<p>Ожидаемые потери по отдельным рискам суммарно составляют {decimal(risk['total_loss'], 4)} пункта индекса.</p>
{risks_table}</section>
<section id="reserve"><h2>Кадровый резерв</h2>
<p>К назначению готовы <strong>{reserve['ready']} из {reserve['sample']}</strong>.
Расчётный эффект — {money(reserve['effect'])}, совокупный ROI — {percent(reserve['roi'])}.</p>
<details><summary>Участники демонстрационной выборки</summary>{reserve_table}</details>
<details><summary>Сверка показателей резерва с отчётными</summary>{linked_table}</details></section>
<section id="quality"><h2>Качество данных и зрелость методики</h2>
<p>Без первичного подтверждения — {core['unconfirmed']} показателя.
Разница двух способов расчёта ИЭ — {decimal(core['score_via_modules'] - core['score'], 8)}.</p>
{quality_table}<details><summary>Компоненты индекса зрелости</summary>{method_table}</details></section>
<section id="experiment"><h2>A/B-тест наставничества</h2>
<p>Симуляция. Метрика — доля участников, завершивших план развития за 30 дней.
Вероятности заданы в генераторе, 60% для A и 68% для B.</p>
{ab_table}<p>Эффект B − A <strong>{delta} п. п.</strong> · 95% ДИ Ньюкомба {interval} п. п. ·
двустороннее p-value {stats['p_value']:.3g}.</p></section>
"""


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f0f4f6;color:#243845;font:16px/1.5 system-ui,sans-serif}
main{width:min(1120px,100%);margin:auto;padding:30px 24px 48px}
h1,h2{color:#183649;line-height:1.15;margin:0 0 12px}
h1{font-size:clamp(28px,5vw,39px)}
h2{font-size:22px}
p{margin:8px 0}
a{color:#176370;text-underline-offset:3px}
.subtitle,small,.card span{color:#4b6170}
nav{display:flex;flex-wrap:wrap;gap:8px 18px;margin:15px 0 22px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card,section{background:white;border:1px solid #e0e8ec;border-radius:10px;padding:17px}
.card strong{display:block;color:#154e5c;font-size:30px}
section{margin-top:16px;scroll-margin-top:12px}
.scroll{overflow-x:auto;margin-top:12px}
table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid #dfe8ec}
th{background:#e8f0f3}
.profile{display:grid;gap:7px}
.bar-row{display:grid;grid-template-columns:minmax(105px,155px) 1fr 52px;align-items:center;gap:9px;font-size:14px}
.track{height:13px;border-radius:3px;background:#edf2f4;overflow:hidden}
.bar{height:100%;background:#286779}
summary{cursor:pointer;color:#176370;margin-top:10px}
@media print{body{background:white} main{padding:0} nav{display:none} section{break-inside:avoid}}
"""


def write_report(destination, report, groups, stats):
    content = blocks(report, groups, stats)
    html = (
        "<!doctype html><html lang='ru'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'><link rel='icon' href='data:,'>"
        "<title>Кадровая аналитика на Python</title>"
        f"<style>{STYLE}</style></head><body><main>{content}</main></body></html>\n"
    )
    (destination / "dashboard.html").write_text(html, encoding="utf-8")
    main = report["core"]
    brief = (
        "# Справка руководителю\n\n"
        "Портфельная версия на демонстрационных данных.\n\n"
        f"- Итоговый индекс **{decimal(main['score'], 4)}**. Целевой разрыв {decimal(main['gap'], 5)}.\n"
        f"- Достоверность данных **{decimal(main['quality'])}**. Статус «{main['status']}».\n"
        f"- Риск **{decimal(report['risk']['score'])}**. Наибольшее падение индекса при {report['risk']['largest_drop']}.\n"
        f"- К назначению готовы **{report['reserve_total']['ready']} из {report['reserve_total']['sample']}** участников.\n"
        "- [Подробнее в дашборде](dashboard.html)\n"
    )
    (destination / "management-brief.md").write_text(brief, encoding="utf-8")


def write_csv(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def terminal_report(report, groups, stats):
    core, risk, maturity = (report[key] for key in ("core", "risk", "maturity"))
    reserve = report["reserve_total"]
    lines = [
        "Кадровая аналитика на Python",
        "Стажировка аналитика · демонстрационные данные",
        "",
        "Сводка",
        f"  Индекс эффективности  {decimal(core['score'], 4)} · {core['level']}",
        f"  Достоверность данных   {decimal(core['quality'])} · {core['status']}",
        f"  Кадровый риск         {decimal(risk['score'])} · {risk['zone']}",
        f"  Зрелость методики      {decimal(maturity['score'])} · {maturity['level']}",
        "",
        "Профиль модулей",
    ]
    lines.extend(f"  {row['name']:18} {decimal(row['score'])}" for row in report["modules"])
    lines.extend(("", "Приоритеты по чувствительности"))
    for row in report["priorities"][:3]:
        lines.append(f"  {row['code']}  +{decimal(row['uplift'], 5)} · {row['name']}")
    if not report["priorities"]:
        lines.append("  Показатели достигли порога зелёной зоны.")

    lines.extend(("", "Стресс-тест · индекс при реализации риска"))
    lines.extend(
        f"  {row['code']}  {decimal(row['stress_score'], 4)} · {row['name']}"
        for row in report["risks"]
    )
    interval = f"{decimal(stats['ci_low'] * 100, 2)} – {decimal(stats['ci_high'] * 100, 2)}"
    lines.extend((
        "",
        "Кадровый резерв",
        f"  Готовы к назначению {reserve['ready']} из {reserve['sample']} участников",
        f"  Расчётный эффект {money(reserve['effect'])} · ROI {percent(reserve['roi'])}",
        "",
        "A/B-тест наставничества · симуляция",
        "  Метрика — доля завершивших план развития за 30 дней",
    ))
    lines.extend(
        f"  {row['variant']}  {row['completed']} из {row['size']} · {percent(row['conversion'])} · {row['name']}"
        for row in groups
    )
    lines.append(f"  B − A {decimal(stats['difference'] * 100, 2)} п. п. · 95% ДИ {interval} п. п.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/demo.json")
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    parser.add_argument("--cli", action="store_true", help="показать результаты в терминале")
    args = parser.parse_args()
    data = json.loads(args.data.read_text(encoding="utf-8"))
    report = calculate(data)
    groups, participants, stats = simulate()
    if args.cli:
        print(terminal_report(report, groups, stats))
        return

    args.output.mkdir(parents=True, exist_ok=True)
    for key in ("indicators", "modules", "strategic", "linked", "reserve", "sensitivity", "risks", "criteria"):
        write_csv(args.output / f"{key}.csv", report[key])
    write_csv(args.output / "ab-groups.csv", groups)
    write_csv(args.output / "ab-participants.csv", participants)
    result = {key: report[key] for key in ("core", "reserve_total", "risk", "opportunity", "maturity")}
    result["ab"] = stats
    (args.output / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_report(args.output, report, groups, stats)
    print(f"ИЭ {report['core']['score']:.6f}. Отчёты: {args.output}")


if __name__ == "__main__":
    main()
