"""本地复权行情快照：按内容命名、校验后读取，不覆盖旧快照。"""
import hashlib
import io
import json
from pathlib import Path
import tempfile
from zoneinfo import ZoneInfo

import pandas as pd

from quant_lab import config
from quant_lab.market_data.fetch import fetch_etf


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def dump(path, value):
    content = canonical(value).decode() + "\n"
    with path.open("x", encoding="utf-8") as f:
        f.write(content)


def freeze(root, *, refresh=False):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    cutoff = pd.Timestamp.now(tz=ZoneInfo("Asia/Shanghai")).tz_localize(None).normalize()
    blobs, items = {}, {}
    for t in config.TICKERS:
        df = fetch_etf(t, force_refresh=refresh)
        df = df.loc[df.index < cutoff]
        if df.empty or not df.index.is_unique or not df.index.is_monotonic_increasing:
            raise ValueError(f"{t}: 快照数据为空或日期异常")
        blobs[t] = df.to_csv(lineterminator="\n", float_format="%.15g").encode()
        items[t] = {"sha256": digest(blobs[t]), "rows": len(df),
                    "start": str(df.index[0].date()), "end": str(df.index[-1].date())}
    manifest = {"schema": 1, "provider": "AkShare/fund_etf_hist_em", "adjust": "hfq",
                "today_excluded": True, "files": items}
    sid = digest(canonical(manifest))
    target = root / sid
    if target.exists():
        read(target)
        return target
    with tempfile.TemporaryDirectory(prefix=".snapshot-", dir=root) as temp:
        staging = Path(temp) / sid
        staging.mkdir()
        for t, body in blobs.items():
            (staging / f"{t}.csv").write_bytes(body)
        dump(staging / "manifest.json", manifest)
        staging.rename(target)
    read(target)
    return target


def read(path):
    path = Path(path)
    meta = json.loads((path/"manifest.json").read_text(encoding="utf-8"))
    if (path.name != digest(canonical(meta)) or meta.get("schema") != 1
            or set(meta["files"]) != set(config.TICKERS) or meta.get("adjust") != "hfq"):
        raise ValueError("快照 ID、版本或标的校验失败")
    frames = {}
    for t, rec in meta["files"].items():
        body = (path/f"{t}.csv").read_bytes()
        if digest(body) != rec["sha256"]:
            raise ValueError(f"{t}: 数据散列不一致")
        frames[t] = pd.read_csv(io.BytesIO(body), parse_dates=["trade_date"], index_col="trade_date")
    return path.name, frames
