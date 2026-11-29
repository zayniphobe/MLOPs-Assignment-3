from collections.abc import Sequence
from math import exp, log


def forecast(
    closes: Sequence[float], intercept: float, slope: float, days: int
) -> list[float]:
    log_close = log(closes[-1])
    daily_return = log_close - log(closes[-2])
    predictions = []

    for _ in range(days):
        daily_return = intercept + slope * daily_return
        log_close += daily_return
        predictions.append(exp(log_close))

    return predictions
