from dataclasses import dataclass
from fractions import Fraction
from math import ceil


HISTORY_WEEKS = 16
FORECAST_DAYS = 28
MIN_HISTORY_WEEKS = 8


@dataclass(frozen=True)
class DemandEstimate:
    weekly_units: Fraction
    method: str
    backtest_mae: Fraction


def average_rate(counts, weighted=False):
    window = counts[-8:]
    if not weighted:
        return Fraction(sum(window), len(window))
    weights = range(1, len(window) + 1)
    return Fraction(sum(value * weight for value, weight in zip(window, weights)), sum(weights))


def estimate_demand(counts):
    """Fit against complete weeks, scoring both methods at earlier forecast origins."""
    first_sale = next((index for index, units in enumerate(counts) if units), len(counts))
    observed = counts[first_sale:]
    if len(observed) < MIN_HISTORY_WEEKS or sum(units > 0 for units in observed) < 3:
        return None

    origins = range(len(observed) - 4, len(observed))
    errors = {
        weighted: sum(
            abs(average_rate(observed[:index], weighted) - observed[index]) for index in origins
        ) / len(origins)
        for weighted in (False, True)
    }
    weighted = min(errors, key=errors.get)
    return DemandEstimate(
        average_rate(observed, weighted),
        "Recency-weighted average" if weighted else "Moving average",
        errors[weighted],
    )


def restock_quantity(weekly_units, available, lead_days, buffer_days):
    target = ceil(weekly_units * (lead_days + buffer_days) / 7)
    return target, max(0, target - available)
