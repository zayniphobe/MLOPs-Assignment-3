import argparse
import json
from datetime import date, datetime, timedelta, timezone
from math import log, sqrt
from pathlib import Path
from statistics import linear_regression, mean
from urllib.request import urlopen

from app.forecast import forecast

CANDLES_URL = (
    "https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity=86400"
)
ARTIFACT = Path(__file__).resolve().parents[1] / "app" / "models" / "btc.json"
VALIDATION_DAYS = 7


def fit(closes: list[float]) -> tuple[float, float]:
    logs = [log(close) for close in closes]
    returns = [current - previous for previous, current in zip(logs, logs[1:])]
    slope, intercept = linear_regression(returns[:-1], returns[1:])
    return intercept, slope


def train(candles: list, today: date) -> dict:
    by_date = {}
    for timestamp, _, _, _, close, _ in candles:
        day = datetime.fromtimestamp(timestamp, timezone.utc).date()
        if day < today:
            by_date[day] = close

    dates = sorted(by_date)
    if len(dates) < 30 or any(
        current - previous != timedelta(days=1)
        for previous, current in zip(dates, dates[1:])
    ):
        raise ValueError("Expected at least 30 consecutive completed daily candles")

    closes = [by_date[day] for day in dates]
    training, actual = closes[:-VALIDATION_DAYS], closes[-VALIDATION_DAYS:]
    predicted = forecast(training, *fit(training), VALIDATION_DAYS)
    errors = [estimate - close for estimate, close in zip(predicted, actual)]
    intercept, slope = fit(closes)

    return {
        "version": f"btc-ar1-{dates[-1]}",
        "source": "Coinbase Exchange BTC-USD",
        "first_date": dates[0].isoformat(),
        "last_date": dates[-1].isoformat(),
        "training_count": len(closes),
        "recent_closes": closes[-2:],
        "intercept": intercept,
        "slope": slope,
        "validation": {
            "start_date": dates[-VALIDATION_DAYS].isoformat(),
            "end_date": dates[-1].isoformat(),
            "mae": round(mean(abs(error) for error in errors), 2),
            "rmse": round(sqrt(mean(error**2 for error in errors)), 2),
            "mape": round(
                100 * mean(abs(error) / close for error, close in zip(errors, actual)),
                2,
            ),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candles", type=Path, help="read saved Coinbase candles")
    parser.add_argument("--output", type=Path, default=ARTIFACT)
    args = parser.parse_args()

    if args.candles:
        candles = json.loads(args.candles.read_text())
    else:
        with urlopen(CANDLES_URL, timeout=20) as response:
            candles = json.load(response)

    artifact = train(candles, datetime.now(timezone.utc).date())
    args.output.write_text(json.dumps(artifact, indent=2) + "\n")
    print(json.dumps(artifact, indent=2))


if __name__ == "__main__":
    main()
