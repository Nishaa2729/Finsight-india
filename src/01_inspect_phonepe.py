import json
from pathlib import Path

BASE = Path("data/raw/phonepe_pulse/data")


def list_subdirs(path: Path) -> list[str]:
    if not path.exists():
        return ["[MISSING]"]
    return sorted(p.name for p in path.iterdir() if p.is_dir())


def year_quarter_range(path: Path) -> tuple[str, list[Path]]:
    if not path.exists():
        return "MISSING", []
    pairs = []
    files = []
    for ydir in sorted(path.iterdir()):
        if ydir.is_dir() and ydir.name.isdigit() and len(ydir.name) == 4:
            for qfile in sorted(ydir.glob("*.json")):
                if qfile.stem.isdigit():
                    pairs.append((int(ydir.name), int(qfile.stem)))
                    files.append(qfile)
    if not pairs:
        return "NO JSON FILES", []
    pairs.sort()
    start = f"{pairs[0][0]} Q{pairs[0][1]}"
    end = f"{pairs[-1][0]} Q{pairs[-1][1]}"
    return f"{start} -> {end} ({len(pairs)} quarters)", files


def compact_preview(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: compact_preview(v) for k, v in list(obj.items())[:2]}
    if isinstance(obj, list):
        return [compact_preview(item) for item in obj[:2]]
    return obj


def show_sample(label: str, path: Path) -> None:
    print(f"\n[{label}]")
    if not path or not path.exists():
        print("  File not found:", path)
        return
    print("  Sample file:", path.as_posix())
    with path.open("r", encoding="utf-8") as f:
        payload = json.load(f)
    data = payload.get("data")
    print("  Top keys:", list(payload.keys()))
    if isinstance(data, dict):
        print("  data keys:", list(data.keys()))
        for k, v in data.items():
            print(f"    {k}: {json.dumps(compact_preview(v), ensure_ascii=True)}")
    else:
        print("  data preview:", json.dumps(compact_preview(data), ensure_ascii=True))


def main() -> None:
    if not BASE.exists():
        raise FileNotFoundError(f"Missing folder: {BASE}")

    print("=== FOLDER LAYOUT ===")
    print("data/:", list_subdirs(BASE))
    print("aggregated/:", list_subdirs(BASE / "aggregated"))
    print("map/:", list_subdirs(BASE / "map"))
    print("top/:", list_subdirs(BASE / "top"))

    print("\n=== QUARTER COVERAGE (COUNTRY LEVEL) ===")
    checks = {
        "agg_tx": BASE / "aggregated/transaction/country/india",
        "agg_user": BASE / "aggregated/user/country/india",
        "agg_merchant": BASE / "aggregated/merchant/country/india",
        "map_tx_hover": BASE / "map/transaction/hover/country/india",
        "map_user_hover": BASE / "map/user/hover/country/india",
        "map_merchant_hover": BASE / "map/merchant/hover/country/india",
    }
    country_files = {}
    for name, folder in checks.items():
        summary, files = year_quarter_range(folder)
        country_files[name] = files
        print(f"  {name:<20}: {summary}")

    state_root = BASE / "aggregated/transaction/country/india/state"
    states = list_subdirs(state_root)
    print(f"\n=== STATES ({len(states)}) ===")
    print("  First 5:", states[:5])
    print("  Last 5 :", states[-5:])

    categories = set()
    latest_state_tx = None
    if states and states[0] != "[MISSING]":
        for st in states:
            _, st_files = year_quarter_range(state_root / st)
            for fpath in st_files:
                with fpath.open("r", encoding="utf-8") as f:
                    obj = json.load(f)
                tx_list = (obj.get("data") or {}).get("transactionData") or []
                for item in tx_list:
                    if item.get("name"):
                        categories.add(item["name"])
        _, st_files = year_quarter_range(state_root / states[0])
        if st_files:
            latest_state_tx = st_files[-1]

    print("\n=== DISTINCT TRANSACTION CATEGORIES ===")
    print(" ", sorted(categories))

    print("\n=== SAMPLE JSON STRUCTURES ===")
    sample_state = states[0] if states and states[0] != "[MISSING]" else None
    show_sample("state_tx (aggregated)", latest_state_tx)

    if sample_state:
        _, dist_files = year_quarter_range(
            BASE / f"map/transaction/hover/country/india/state/{sample_state}"
        )
        show_sample("district_tx (map hover)", dist_files[-1] if dist_files else None)

        _, dist_merch_files = year_quarter_range(
            BASE / f"map/merchant/hover/country/india/state/{sample_state}"
        )
        show_sample("district_merchant (map hover)", dist_merch_files[-1] if dist_merch_files else None)

    u_files = country_files.get("map_user_hover", [])
    show_sample("state_user (map hover)", u_files[-1] if u_files else None)

    m_files = country_files.get("map_merchant_hover", [])
    show_sample("state_merchant (map hover)", m_files[-1] if m_files else None)


if __name__ == "__main__":
    main()