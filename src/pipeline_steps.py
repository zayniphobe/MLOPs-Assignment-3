import argparse
import json
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import isfinite, log
from pathlib import Path
from statistics import mean, pstdev

from src.etl_fetch import HISTORY_DAYS, fetch_candles, read_json, write_json
from src.train_forecast import train


def prepare_features(raw_path: Path, feature_path: Path) -> None:
    raw = read_json(raw_path)
    as_of = date.fromisoformat(raw["as_of"])
    start = as_of - timedelta(days=HISTORY_DAYS)
    rows = {}
    for timestamp, low, high, opening, close, volume in raw["candles"]:
        day = datetime.fromtimestamp(timestamp, timezone.utc).date()
        if start <= day < as_of and all(
            isinstance(number, (int, float)) and isfinite(number) and number > 0
            for number in (low, high, opening, close, volume)
        ):
            rows[day] = (timestamp, low, high, opening, close, volume)

    days = sorted(rows)
    if (
        len(days) < 31
        or days[-1] != as_of - timedelta(days=1)
        or any(b - a != timedelta(days=1) for a, b in zip(days, days[1:]))
    ):
        raise ValueError("Expected at least 31 consecutive closes through yesterday")

    model_rows = [rows[day] for day in days]
    closes = [row[4] for row in model_rows]
    returns = [log(b) - log(a) for a, b in zip(closes, closes[1:])]
    features = [
        {
            "date": day.isoformat(),
            "log_return": returns[index - 1] if index else None,
            "ma7": mean(closes[index - 6 : index + 1]) if index >= 6 else None,
            "ma30": mean(closes[index - 29 : index + 1]) if index >= 29 else None,
            "volatility7": pstdev(returns[index - 7 : index]) if index >= 7 else None,
            "target_close": closes[index + 1] if index + 1 < len(closes) else None,
        }
        for index, day in enumerate(days)
    ]
    write_json(
        feature_path,
        {"as_of": raw["as_of"], "candles": model_rows, "features": features},
    )
    print(f"prepared {len(features)} daily feature rows through {days[-1]}")


def train_candidate(feature_path: Path, model_path: Path, max_mape: float) -> dict:
    if not isfinite(max_mape) or max_mape <= 0:
        raise ValueError("max_mape must be positive and finite")
    data = read_json(feature_path)
    model = train(data["candles"], date.fromisoformat(data["as_of"]))
    digest = sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()
    model["version"] += f"-{digest[:10]}"
    metrics = model["validation"]
    print(
        f"{model['version']} | MAE {metrics['mae']} | RMSE {metrics['rmse']} "
        f"| MAPE {metrics['mape']}% (maximum {max_mape}%)"
    )
    if metrics["mape"] > max_mape:
        raise ValueError("validation failed, keeping the current API model")

    write_json(model_path, model)
    return model


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--executor-input", type=json.loads)
    commands = parser.add_subparsers(dest="step", required=True)
    fetch = commands.add_parser("fetch")
    fetch.add_argument("output", type=Path)
    fetch.add_argument("--as-of", type=date.fromisoformat)
    features = commands.add_parser("features")
    features.add_argument("raw", type=Path)
    features.add_argument("output", type=Path)
    candidate = commands.add_parser("train")
    candidate.add_argument("features", type=Path)
    candidate.add_argument("output", type=Path)
    candidate.add_argument("--max-mape", type=float, default=15)
    args = parser.parse_args()

    model = None
    if args.step == "fetch":
        fetch_candles(args.output, args.as_of or datetime.now(timezone.utc).date())
    elif args.step == "features":
        prepare_features(args.raw, args.output)
    else:
        model = train_candidate(args.features, args.output, args.max_mape)

    if args.executor_input:
        outputs = args.executor_input["outputs"]
        artifacts = outputs["artifacts"]
        if model:
            artifacts["model"]["artifacts"][0]["metadata"] = {
                "version": model["version"],
                **model["validation"],
            }
        write_json(Path(outputs["outputFile"]), {"artifacts": artifacts})


if __name__ == "__main__":
    main()
