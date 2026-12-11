import json


def pct(v) -> str:
    return "  n/a" if v is None else f"{v * 100:5.1f}%"


def bar(v, width: int = 20) -> str:
    if v is None:
        return " " * width
    filled = round(v * width)
    return "#" * filled + "." * (width - filled)


def table(summary: dict, by: str = "endpoints") -> str:
    rows = summary.get(by, {})
    name_w = max([len(k) for k in rows] + [8])
    lines = [f"{'name':<{name_w}}  {'parity':>6}  {'':20}  match  acc  miss  flaky  err"]
    for name, c in rows.items():
        lines.append(
            f"{name:<{name_w}}  {pct(c['parity'])}  {bar(c['parity'])}  "
            f"{c.get('match', 0):5}  {c.get('accepted', 0):3}  {c.get('mismatch', 0):4}  "
            f"{c.get('flaky', 0):5}  {c.get('error', 0):3}"
        )
    t = summary.get("totals", {})
    lines.append(
        f"\noverall {pct(summary.get('parity'))}  "
        f"({t.get('match', 0)} match, {t.get('accepted', 0)} accepted, "
        f"{t.get('mismatch', 0)} mismatch, "
        f"{t.get('flaky', 0)} flaky, {t.get('error', 0)} error)"
    )
    return "\n".join(lines)


def markdown_table(summary: dict, by: str = "endpoints") -> str:
    rows = summary.get(by, {})
    lines = [
        "| name | parity | match | acc | miss | flaky | err |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, c in rows.items():
        lines.append(
            f"| `{name}` | {pct(c['parity']).strip()} | {c.get('match', 0)} | "
            f"{c.get('accepted', 0)} | {c.get('mismatch', 0)} | "
            f"{c.get('flaky', 0)} | {c.get('error', 0)} |"
        )
    t = summary.get("totals", {})
    lines.append(
        f"\n**overall** {pct(summary.get('parity')).strip()} "
        f"({t.get('match', 0)} match, {t.get('accepted', 0)} accepted, "
        f"{t.get('mismatch', 0)} mismatch, "
        f"{t.get('flaky', 0)} flaky, {t.get('error', 0)} error)"
    )
    return "\n".join(lines)


def json_report(summary: dict) -> str:
    return json.dumps(summary, indent=2)


def mismatch_text(row: dict, limit: int = 8) -> str:
    out = [f"#{row['request_id']} {row['method']} {row['url']}"]
    for d in row["diffs"][:limit]:
        out.append(f"  {d['kind']:<8} {d['path']}: {d['old']!r} -> {d['new']!r}")
    if len(row["diffs"]) > limit:
        out.append(f"  ... {len(row['diffs']) - limit} more")
    return "\n".join(out)
