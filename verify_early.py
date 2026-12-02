"""Independently reconstruct two months from raw, cutoff-scoped records."""
import argparse
import csv
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def verify(source, month, cutoff, completed_arms):
    def records(name):
        with (source / "data" / f"{name}.csv").open(newline="") as handle:
            yield from csv.DictReader(handle)

    acquisitions = {}
    ledger = []
    zero = Decimal(0)
    for row in records("transactions"):
        date = row["occurred_at"]
        if date[:10] >= cutoff:
            continue
        gross, discount, refund, cost = (
            Decimal(row[name]) for name in ("gross_amount", "discount_amount", "refund_amount", "variable_cost")
        )
        person = row["person_id"]
        if row["transaction_type"] == "payment" and gross > discount:
            acquisitions[person] = min(date[:7], acquisitions.get(person, date[:7]))
        if date.startswith(month):
            ledger.append((person, gross - discount - refund, cost))

    people = {r["person_id"]: r["primary_need"] for r in records("people")
              if max(r["record_created_at"], r["attributes_recorded_at"])[:10] < cutoff}
    attribution = {r["person_id"]: r["credited_campaign_id"] for r in records("acquisition_attribution")
                   if r["credited_at"][:10] < cutoff}
    acquisitions = {p: m for p, m in acquisitions.items() if p in people and p in attribution}
    spend = [r for r in records("campaign_spend") if r["spend_date"] < cutoff]
    channels = {r["campaign_id"]: r["channel"] for r in spend}
    mix = Counter((channels[attribution[p]], people[p]) for p, m in acquisitions.items() if m == month)
    paid = {(r["person_id"], r["period_start"][:7]) for r in records("subscription_periods")
            if r["renewal_outcome"] == "paid" and r["renewal_due_at"][:10] < cutoff}
    retained = Counter((acquisitions[p], m) for p, m in paid if p in acquisitions and m >= acquisitions[p])
    sizes = Counter(acquisitions.values())
    month_revenue = sum((net for p, net, _ in ledger if p in acquisitions), zero)
    month_contribution = sum((net - cost for p, net, cost in ledger if p in acquisitions), zero)
    month_spend = sum((Decimal(r["media_spend"]) + Decimal(r["other_acquisition_spend"]) for r in spend
                       if r["spend_date"].startswith(month)), zero)

    snapshot = next(s for s in json.loads((ROOT / "data/snapshots.json").read_text()) if s["month"] == month)
    kpi = snapshot["company"][-1]
    cohort_count = len(sizes)
    assert len(snapshot["retention"]) == cohort_count * (cohort_count + 1) // 2
    for row in snapshot["retention"]:
        year, cohort_month = map(int, row["cohort"].split("-"))
        calendar_index = year * 12 + cohort_month - 1 + row["payment"] - 1
        y, m = divmod(calendar_index, 12)
        assert row["n_acquired"] == sizes[row["cohort"]]
        assert row["n_retained"] == retained[row["cohort"], f"{y}-{m+1:02d}"]
    assert mix == {(r["channel"], r["primary_need"]): r["n_acquired"] for r in snapshot["mix"]}
    assert kpi["net_revenue"] == float(month_revenue)
    assert kpi["contribution"] == float(month_contribution)
    assert kpi["n_retained"] == sum(n for (_, m), n in retained.items() if m == month)
    assert abs(kpi["historical_cac"] - float(month_spend / sizes[month])) < 1e-8
    holdouts = [r for r in records("channel_holdouts") if r["followup_end_at"].replace("T", " ") <= cutoff + " 00:00:00"]
    assert len(holdouts) == completed_arms
    assert len(snapshot["tests"]) == completed_arms // 2
    for r in holdouts:
        key = f"{r['channel']}/{r['primary_need']}"
        result = snapshot["tests"][key]
        assert r["assigned_at"].startswith(result["wave"])
        if r["arm"] == "treatment":
            control = next(c for c in holdouts if c["test_id"] == r["test_id"] and c["arm"] == "control")
            buyers = int(r["n_buyers"]) - int(control["n_buyers"])
            assert result["added_buyers"] == buyers
            assert result["icac"] == 11000 / buyers
    assert not any(p["forecast"] for cell in snapshot["economics"].values() for p in cell["path"])
    print(f"{month} verified: {len(snapshot['retention'])} retention cells, {sum(mix.values())} new members, "
          f"{kpi['n_retained']} retained, revenue ${month_revenue:,.2f}, contribution ${month_contribution:,.2f}, "
          f"historical CAC ${kpi['historical_cac']:,.2f}, {len(snapshot['tests'])} completed holdouts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=Path)
    upstream = parser.parse_args().upstream
    verify(upstream, "2024-06", "2024-07-01", 0)
    verify(upstream, "2025-07", "2025-08-01", 8)
