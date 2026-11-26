"""Расчёт кадровых показателей, рисков и метрик резерва."""

from collections import Counter
from statistics import mean


READY = "Готов к назначению"
CONDITIONAL = "Условно готов"
PREPARE = "Требует подготовки"
ZONES = ("Критическая", "Внимание", "Зеленая")
RANK_COUNT = 8


def dot(values, weights):
    return sum(value * weight for value, weight in zip(values, weights, strict=True))


def divide(numerator, denominator):
    return numerator / denominator if denominator else None


def level(value, levels):
    return next((label for lower, label in reversed(levels) if value >= lower), None)


def calculate_reserve(data):
    settings = data["settings"]
    records = []
    for person in data["reserve"]:
        before = person["losses_before"]
        after = person["losses_after"]
        if before <= 0 or settings["loss_reduction"] <= 0:
            raise ValueError(f"{person['code']}: базовые потери и целевое снижение должны быть положительными")
        business = min(1, max(0, (before - after) / before / settings["loss_reduction"]))
        context = mean(person[key] for key in ("competence", "context", "congruence", "control"))
        training = dot(
            (person["learning"], person["transfer"], business),
            (settings["learning_weight"], settings["transfer_weight"], settings["effect_weight"]),
        )
        score = training * context
        threshold = settings["ready_threshold"]
        status = PREPARE
        if score >= threshold:
            status = READY
        elif score >= threshold - 0.08:
            status = CONDITIONAL
        effect = max(0, before - after) + max(0, person["extra_effect"])
        records.append(dict(person, business=business, context_index=context, training=training,
                            score=score, effect=effect, roi=divide(effect - person["cost"], person["cost"]),
                            status=status))

    if not records:
        raise ValueError("В выборке кадрового резерва нет участников")
    ready = sum(row["status"] == READY for row in records)
    costs = sum(row["cost"] for row in records)
    effects = sum(row["effect"] for row in records)
    spread = settings["reserve_population"] / len(records)
    linked_values = {
        "К-06": ready / len(records) * 100,
        "О-05": mean(row["mentor"] for row in records) / 5 * 100,
        "О-07": mean(row["plan_done"] for row in records) * 100,
        "Э-02": effects * spread / 1e6,
    }
    linked = []
    for item in data["linked_reported"]:
        actual = linked_values[item["code"]]
        difference = actual - item["reported"]
        status = "Подтверждено" if abs(difference) <= item["tolerance"] else "Расхождение, требует уточнения"
        linked.append(dict(item, actual=actual, difference=difference, status=status))
    return records, linked, {
        "sample": len(records), "population": settings["reserve_population"], "spread": spread,
        "ready": ready, "cost": costs, "effect": effects, "roi": divide(effects - costs, costs),
    }


def input_status(row, code_count, rank_count):
    actual, target = row["actual"], row["target"]
    checks = (
        (code_count > 1, "Дубликат кода"),
        (rank_count > 1, "Дубликат ранга"),
        (type(actual) not in (int, float) or type(target) not in (int, float), "Нет данных"),
        (target == 0, "Нулевая цель"),
        (type(target) in (int, float) and target < 0, "Отрицательная цель"),
        (type(actual) in (int, float) and actual < 0, "Отрицательный факт"),
        (row["direction"] not in ("Прямой", "Обратный"), "Некорректный тип"),
    )
    return next((message for condition, message in checks if condition), "OK")


def calculate_indicators(data, linked):
    settings = data["settings"]
    codes = Counter(row["code"] for row in data["indicators"])
    ranks = Counter((row["module"], row["rank"]) for row in data["indicators"])
    linked_values = {row["code"]: row["actual"] for row in linked}
    zones = list(zip((0, settings["attention"], settings["green"]), ZONES, strict=True))
    records = []
    for original in data["indicators"]:
        row = dict(original, actual=linked_values.get(original["code"], original["actual"]))
        rank = row["rank"]
        if type(rank) is not int or not 1 <= rank <= RANK_COUNT:
            raise ValueError(f"{row['code']}: ранг должен быть от 1 до {RANK_COUNT}")

        actual, target = row["actual"], row["target"]
        numeric = type(actual) in (int, float) and type(target) in (int, float)
        normalized = 0
        if numeric:
            numerator, denominator = (actual, target) if row["direction"] == "Прямой" else (target, actual)
            normalized = min(settings["cap"], max(0, divide(numerator, denominator) or 0))
        status = input_status(row, codes[row["code"]], ranks[(row["module"], rank)])
        anomaly = None if not numeric else ("Проверить источник" if normalized < 0.5 else "OK")
        weight = 2 * (RANK_COUNT - rank + 1) / (RANK_COUNT * (RANK_COUNT + 1))
        records.append(dict(row, weight=weight, normalized=normalized,
                            zone=level(normalized, zones), validation=status, anomaly=anomaly))
    return records


def calculate_core(data, indicators):
    settings = data["settings"]
    statuses = Counter(row["validation"] for row in indicators)
    unconfirmed = sum(row["confirmed"] == "Нет" for row in indicators)
    filled = sum(type(row["actual"]) in (int, float) for row in indicators)
    k1, k2 = filled / len(indicators), statuses["OK"] / len(indicators)
    k3 = 1 - settings["confirmation_penalty"] * unconfirmed / len(indicators)
    quality = k1 * k2 * k3
    matrix = data["module_matrix"]
    strategic_weights = data["strategic_weights"]
    matrix_columns = list(zip(*matrix.values(), strict=True))
    modules = []
    for module, coefficients in matrix.items():
        rows = [row for row in indicators if row["module"] == module]
        score = sum(row["weight"] * row["normalized"] for row in rows)
        weight = dot(coefficients, strategic_weights)
        zones = Counter(row["zone"] for row in rows)
        modules.append({
            "name": module, "score": score, "level": level(score, data["efficiency_levels"]),
            "weight": weight, "contribution": score * weight,
            "green": zones["Зеленая"], "attention": zones["Внимание"], "critical": zones["Критическая"],
            "kpi_weights": sum(row["weight"] for row in rows),
        })
    scores = [row["score"] for row in modules]
    strategic = [
        {"code": f"I{i}", "score": result, "weight": weight, "contribution": result * weight,
         "level": level(result, data["efficiency_levels"])}
        for i, (result, weight) in enumerate(
            zip((dot(scores, col) for col in matrix_columns), strategic_weights, strict=True), 1
        )
    ]
    baseline = sum(row["contribution"] for row in strategic)
    total_score = baseline * quality
    second_path = sum(row["contribution"] for row in modules) * quality
    checks = {
        "Уникальность кодов и заполнение фактов и целей": statuses["Нет данных"] + statuses["Дубликат кода"],
        "Положительное целевое значение": statuses["Нулевая цель"] + statuses["Отрицательная цель"],
        "Корректность факта, типа и ранга": statuses["Отрицательный факт"] + statuses["Некорректный тип"] + statuses["Дубликат ранга"],
        "Нормирование в допустимом диапазоне": sum(not 0 <= row["normalized"] <= settings["cap"] for row in indicators),
        "Аномальное отклонение от цели": sum(row["anomaly"] == "Проверить источник" for row in indicators),
        "Суммы весов внутри модулей": sum(abs(row["kpi_weights"] - 1) > 1e-6 for row in modules),
        "Суммы коэффициентов по столбцам матрицы": sum(abs(sum(col) - 1) > 1e-6 for col in matrix_columns),
        "Сумма весов стратегических индексов": int(abs(sum(strategic_weights) - 1) > 1e-6),
    }
    status = "На доработку" if any(checks.values()) else ("Принято" if quality >= 0.98 else "Принято с замечаниями")
    return modules, strategic, {
        "k1": k1, "k2": k2, "k3": k3, "quality": quality, "checks": checks, "status": status,
        "unconfirmed": unconfirmed, "baseline": baseline, "score": total_score,
        "level": level(total_score, data["efficiency_levels"]),
        "score_via_modules": second_path, "gap": max(0, settings["target"] - total_score),
        "matrix_column_sums": [sum(col) for col in matrix_columns],
        "sum_module_weights": sum(row["weight"] for row in modules),
        "sum_strategic_weights": sum(strategic_weights),
    }


def calculate_sensitivity(data, indicators, modules, core):
    weights = {row["name"]: row["weight"] for row in modules}
    rows = []
    for item in indicators:
        module_weight = weights[item["module"]]
        elasticity = item["weight"] * module_weight * core["quality"]
        gap = max(0, data["settings"]["green"] - item["normalized"])
        rows.append(dict(code=item["code"], name=item["name"], module=item["module"],
                         normalized=item["normalized"], zone=item["zone"], weight=item["weight"],
                         module_weight=module_weight, elasticity=elasticity, uplift=gap * elasticity, rank=None))
    priorities = sorted((row for row in rows if row["uplift"] > 0),
                        key=lambda row: row["uplift"], reverse=True)
    total = sum(row["uplift"] for row in rows)
    accumulated = 0
    deadlines = dict(zip(ZONES, ("Немедленно", "Квартал", "План"), strict=True))
    for rank, row in enumerate(priorities, 1):
        accumulated += row["uplift"]
        row.update(rank=rank, share=row["uplift"] / total, cumulative=accumulated / total,
                   deadline=deadlines[row["zone"]])
    return rows, priorities, {
        "uplift": total, "score_if_green": min(1, core["score"] + total),
        "top_ten_share": priorities[min(len(priorities), 10) - 1]["cumulative"] if priorities else 0,
    }


def calculate_risks(data, modules, core):
    risks = []
    for row in data["risks"]:
        score = row["probability"] * row["impact"]
        weight = 1 / len(data["risks"])
        suppression = data["stress"][row["code"]]
        stressed = core["quality"] * sum(
            module["contribution"] * (1 - suppression[module["name"]]) for module in modules
        )
        difference = stressed - core["score"]
        expected = -difference * row["probability"]
        risks.append(dict(row, score=score, weight=weight, weighted=score * weight,
                          zone=level(score, data["risk_levels"]), stress_score=stressed,
                          difference=difference, expected_loss=expected,
                          stress_level=level(stressed, data["efficiency_levels"]),
                          max_suppression=max(suppression.values())))
    for rank, row in enumerate(sorted(risks, key=lambda row: row["score"], reverse=True), 1):
        row["rank"] = rank
    total_score = sum(row["weighted"] for row in risks)
    total_loss = sum(row["expected_loss"] for row in risks)
    for row in risks:
        row["loss_share"] = divide(row["expected_loss"], total_loss)
    return risks, {
        "score": total_score, "zone": level(total_score, data["risk_levels"]), "total_loss": total_loss,
        "score_after_losses": max(0, core["score"] - total_loss),
        "largest_drop": min(risks, key=lambda row: row["stress_score"])["code"],
        "largest_expected_loss": max(risks, key=lambda row: row["expected_loss"])["code"],
    }


def calculate_maturity(data, core, risk):
    criteria = [
        dict(row, component=key, contribution=row["score"] * row["weight"])
        for key, rows in data["maturity_criteria"].items() for row in rows
    ]
    components = {"ИЭ": core["score"]}
    for key in data["maturity_criteria"]:
        components[key] = sum(row["contribution"] for row in criteria if row["component"] == key)
    baseline = dot(components.values(), data["maturity_weights"])
    score = baseline * (1 - risk["score"])
    return criteria, {
        "components": components, "baseline": baseline, "score": score,
        "level": level(score, data["efficiency_levels"]),
    }


def calculate(data):
    if not data["indicators"] or not data["risks"]:
        raise ValueError("Нужны показатели и реестр рисков")
    reserve, linked, reserve_total = calculate_reserve(data)
    indicators = calculate_indicators(data, linked)
    modules, strategic, core = calculate_core(data, indicators)
    sensitivity, priorities, opportunity = calculate_sensitivity(data, indicators, modules, core)
    risks, risk = calculate_risks(data, modules, core)
    criteria, maturity = calculate_maturity(data, core, risk)
    return dict(reserve=reserve, linked=linked, reserve_total=reserve_total, indicators=indicators,
                modules=modules, strategic=strategic, core=core, sensitivity=sensitivity, priorities=priorities,
                opportunity=opportunity, risks=risks, risk=risk, criteria=criteria, maturity=maturity)
