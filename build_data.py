"""Build the dashboard's monthly snapshots from a pinned public course checkout."""
import argparse
import json
import subprocess
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent
SOURCE = "e57bbbec463a40942c7ad6dae4d04f18b0e16ad8"
FINAL = "2025-12"
EXPECTED = {
    "search/build_skill": (284, 151, 133, 6),
    "partner/build_skill": (300, 239, 60, 9),
    "search/save_time": (187, 256, -69, None),
    "partner/save_time": (215, 297, -82, None),
}
TIMESTAMPS = {
    "transactions": "occurred_at",
    "people": "greatest(record_created_at, attributes_recorded_at)",
    "subscription_periods": "renewal_due_at",
    "acquisition_attribution": "credited_at",
    "campaign_spend": "spend_date",
}


def read(connection, sql):
    result = connection.execute(sql)
    columns = [column[0] for column in result.description]
    return [dict(zip(columns, row)) for row in result.fetchall()]


def segment(row):
    return f"{row['channel']}/{row['primary_need']}"


def attach(database, name, file):
    database.from_csv_auto(str(file), all_varchar=False).create_view(name, replace=True)


def completed_tests(database):
    rows = read(database, """
        SELECT channel, primary_need, strftime(test_month, '%Y-%m') AS wave,
               strftime(followup_end_at, '%Y-%m-%d') AS closed,
               incremental_buyers AS added_buyers, credited_cac, icac,
               icac_ci_lower AS low, icac_ci_upper AS high
        FROM channel_cac_current
    """)
    return {segment(row): row for row in rows}


def payback(path, cost):
    if cost is None:
        return None
    return next((point["payment"] for point in path if point["cumulative"] >= cost), None)


def snapshot(database, month, cutoff):
    database.execute(f"CREATE OR REPLACE VIEW lab_settings AS SELECT TIMESTAMP '{cutoff}' AS data_as_of")
    for name, field in TIMESTAMPS.items():
        database.execute(f"CREATE OR REPLACE VIEW {name} AS SELECT * FROM raw_{name} WHERE {field} < TIMESTAMP '{cutoff}'")
    database.execute(f"""
        CREATE OR REPLACE VIEW channel_holdouts AS
        SELECT * FROM holdouts WHERE followup_end_at <= TIMESTAMP '{cutoff}'
    """)
    database.execute((ROOT / "course_views.sql").read_text())
    retention = read(database, """
        SELECT strftime(cohort_month, '%Y-%m') AS cohort, age_month + 1 AS payment,
               n_retained, n_acquired FROM cohort_totals ORDER BY cohort, payment
    """)
    mix = read(database, """
        SELECT channel, primary_need, n_acquired, cac
        FROM cohort_acquisition_costs
        WHERE cohort_month = (SELECT max(cohort_month) FROM acquired_customers)
        ORDER BY channel, primary_need
    """)
    company = read(database, """
        SELECT strftime(t.calendar_month, '%Y-%m') AS month, t.n_retained,
               t.net_revenue::DOUBLE AS net_revenue, t.contribution::DOUBLE AS contribution,
               t.acquisition_spend / c.n_acquired AS historical_cac, c.n_acquired
        FROM company_totals t JOIN cohort_totals c
            ON c.cohort_month = t.calendar_month AND c.age_month = 0
        ORDER BY t.calendar_month
    """)
    tests = completed_tests(database)
    # Use the latest common cohort with six receipts. For the first five
    # snapshots, use the oldest available cohort and label its shorter history.
    benchmark = read(database, """
        SELECT strftime(cohort_month, '%Y-%m') AS month
        FROM cohort_age_summary
        WHERE age_month = 5 AND channel IN ('search', 'partner')
          AND primary_need IN ('build_skill', 'save_time')
        GROUP BY cohort_month HAVING count(*) = 4 ORDER BY cohort_month DESC LIMIT 1
    """)
    cohort = benchmark[0]["month"] if benchmark else "2024-01"
    cells = read(database, f"""
        SELECT a.channel, a.primary_need, a.age_month + 1 AS payment, a.n_acquired,
               a.contribution::DOUBLE / a.n_acquired AS contribution, c.cac
        FROM cohort_age_summary a LEFT JOIN cohort_acquisition_costs c
          USING (cohort_month, channel, primary_need)
        WHERE a.cohort_month = DATE '{cohort}-01' AND a.age_month < 12
        ORDER BY a.channel, a.primary_need, a.age_month
    """)
    economics = {}
    for row in cells:
        key = segment(row)
        cell = economics.setdefault(key, {
            "customers": row["n_acquired"], "cac": row["cac"], "path": [], "observed_discounted": 0.0
        })
        previous = cell["path"][-1]["cumulative"] if cell["path"] else 0
        cell["observed_discounted"] += row["contribution"] / 1.01 ** row["payment"]
        cell["path"].append({"payment": row["payment"], "cumulative": previous + row["contribution"], "forecast": False})
    if month == FINAL:
        for row in read(database, f"""
            SELECT * FROM valuation WHERE cohort_month = DATE '{cohort}-01'
        """):
            cell = economics[segment(row)]
            cell["first_year"] = row["ltv_before_cac_mean"]
            cell["forecast_share"] = row["forecast_share"]
        for point in read(database, f"""
            SELECT * FROM forecast WHERE cohort_month = DATE '{cohort}-01'
              AND age_month < 12 AND NOT observed
            ORDER BY age_month
        """):
            cell = economics[segment(point)]
            cell["path"].append({"payment": point["age_month"] + 1,
                                 "cumulative": point["cash_after_cac_mean"] + cell["cac"], "forecast": True})
    for key, cell in economics.items():
        test = tests.get(key, {})
        cell["historical_payback"] = payback(cell["path"], cell["cac"])
        cell["incremental_payback"] = payback(cell["path"], test.get("icac"))
        if len(cell["path"]) == 12 and "first_year" not in cell:
            cell["first_year"] = cell["observed_discounted"]
    search = economics.get("search/build_skill", {})
    test = tests.get("search/build_skill", {})
    evidence = search.get("first_year", search.get("observed_discounted", 0))
    supports = bool(test.get("high") is not None and evidence > test["high"] and search.get("incremental_payback") is not None)
    return {"month": month, "cutoff": cutoff, "retention": retention, "mix": mix,
            "company": company, "benchmark": cohort, "economics": economics,
            "tests": tests, "supports_expansion": supports}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=Path)
    args = parser.parse_args()
    upstream = args.upstream.resolve()
    sha = subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip()
    if sha != SOURCE:
        parser.error(f"Checkout {SOURCE} first")
    db = duckdb.connect()
    for name in TIMESTAMPS:
        attach(db, f"raw_{name}", upstream / "data" / f"{name}.csv")
    attach(db, "holdouts", upstream / "data/channel_holdouts.csv")
    tables = upstream / "examples/reference/tables"
    attach(db, "valuation", tables / "cohort_valuation_by_segment.csv")
    attach(db, "forecast", tables / "segment_forecast_curves.csv")
    months = [f"{year}-{month:02d}" for year in (2024, 2025) for month in range(1, 13)] + ["2026-01"]
    snapshots = [snapshot(db, month, next_month + "-01") for month, next_month in zip(months, months[1:])]
    final = snapshots[-1]
    for key, expected in EXPECTED.items():
        cell, test = final["economics"][key], final["tests"][key]
        actual = (round(cell["first_year"]), round(test["icac"]),
                  round(cell["first_year"] - test["icac"]), cell["incremental_payback"])
        assert actual == expected, (key, actual, expected)
    (ROOT / "data/snapshots.json").write_text(json.dumps(snapshots, sort_keys=True, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
