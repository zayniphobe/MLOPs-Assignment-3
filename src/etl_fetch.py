import json
import os
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode
from urllib.request import Request, urlopen

CANDLES_ENDPOINT = "https://api.exchange.coinbase.com/products/BTC-USD/candles"
HISTORY_DAYS = 180


def read_json(path: Path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as file:
        staged = Path(file.name)
        try:
            json.dump(data, file, indent=2, allow_nan=False)
            file.write("\n")
            file.close()
            staged.chmod(0o644)
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def fetch_candles(output: Path, as_of: date) -> None:
    start = datetime.combine(as_of - timedelta(days=HISTORY_DAYS), time(), timezone.utc)
    end = datetime.combine(as_of, time(), timezone.utc)
    query = urlencode(
        {"granularity": 86400, "start": start.isoformat(), "end": end.isoformat()}
    )
    request = Request(
        f"{CANDLES_ENDPOINT}?{query}",
        headers={"User-Agent": "btc-forecast-coursework/1"},
    )
    fixture = os.environ.get("BTC_CANDLES_FILE")
    if fixture:
        candles = read_json(Path(fixture))
    else:
        with urlopen(request, timeout=30) as response:
            candles = json.load(response)
    if not isinstance(candles, list) or not candles:
        raise ValueError("Coinbase returned no daily candles")
    write_json(output, {"as_of": as_of.isoformat(), "candles": candles})
    print(f"saved {len(candles)} raw candles to {output}")
