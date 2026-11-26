"""Воспроизводимая симуляция A/B-теста формата наставничества."""

from math import erfc, hypot, sqrt
from random import Random
from statistics import NormalDist


def wilson(successes, size, z):
    rate = successes / size
    scale = 1 + z**2 / size
    center = (rate + z**2 / (2 * size)) / scale
    radius = z * sqrt(rate * (1 - rate) / size + z**2 / (4 * size**2)) / scale
    return center - radius, center + radius


def compare(success_a, total_a, success_b, total_b):
    if min(total_a, total_b) <= 0 or not (0 <= success_a <= total_a and 0 <= success_b <= total_b):
        raise ValueError("Для каждой группы нужны допустимые числа участников и успехов")
    a, b = success_a / total_a, success_b / total_b
    difference = b - a
    z = NormalDist().inv_cdf(0.975)
    lower_a, upper_a = wilson(success_a, total_a, z)
    lower_b, upper_b = wilson(success_b, total_b, z)
    pooled = (success_a + success_b) / (total_a + total_b)
    se = sqrt(pooled * (1 - pooled) * (1 / total_a + 1 / total_b))
    return {
        "difference": difference,
        "ci_low": difference - hypot(b - lower_b, upper_a - a),
        "ci_high": difference + hypot(upper_b - b, a - lower_a),
        "p_value": erfc(abs(difference) / (se * sqrt(2))) if se else 1.0,
    }


def simulate(seed=20261126, group_size=600, rate_a=0.60, rate_b=0.68):
    if group_size < 1 or not 0 <= rate_a <= 1 or not 0 <= rate_b <= 1:
        raise ValueError("Нужны положительный размер группы и вероятности от 0 до 1")
    rng = Random(seed)
    labels = ["A"] * group_size + ["B"] * group_size
    rng.shuffle(labels)
    input_rates = {"A": rate_a, "B": rate_b}
    participants = [
        {"id": i, "variant": label, "completed_30d": int(rng.random() < input_rates[label])}
        for i, label in enumerate(labels, 1)
    ]
    groups = []
    for label, name in (("A", "Стандартное наставничество"), ("B", "Наставничество с чек-листом")):
        completed = sum(row["completed_30d"] for row in participants if row["variant"] == label)
        groups.append({"variant": label, "name": name, "size": group_size,
                       "completed": completed, "conversion": completed / group_size})
    a, b = groups
    return groups, participants, compare(a["completed"], a["size"], b["completed"], b["size"])
