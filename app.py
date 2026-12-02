import calendar
import json
from pathlib import Path

import altair as alt
import pandas as pd
from matplotlib import colormaps
from matplotlib.colors import to_hex
import streamlit as st

st.set_page_config(page_title="Studio North | Monthly review", layout="wide")
ROOT = Path(__file__).resolve().parent
CELLS = {
    "search/build_skill": "Search · Build skill",
    "partner/build_skill": "Partner · Build skill",
    "search/save_time": "Search · Save time",
    "partner/save_time": "Partner · Save time",
}
PALETTE = ["#087e78", "#69b8a9", "#345a9c", "#92aadb"]


@st.cache_data
def load_snapshots():
    return {s["month"]: s for s in json.loads((ROOT / "data/snapshots.json").read_text())}


def month_name(month):
    year, index = month.split("-")
    return f"{calendar.month_name[int(index)]} {year}"


def money(value, decimals=0):
    if value is None:
        return "—"
    return f"${value:,.{decimals}f}" if value >= 0 else f"-${abs(value):,.{decimals}f}"


def forecast_available(cell):
    return cell.get("forecast_share", 0) > 0


def payback(cell, field, available):
    if not available:
        return "—"
    payment = cell[field]
    if payment:
        return f"{payment} ({'forecast' if cell['path'][payment - 1]['forecast'] else 'observed'})"
    return "Beyond 12" if len(cell["path"]) == 12 else "Not yet observed"


data = load_snapshots()
months = list(data)


def step(direction):
    st.session_state.month = months[months.index(st.session_state.month) + direction]


st.title("Studio North")
st.caption("Team16 · Monthly customer economics")
if "month" not in st.session_state:
    st.session_state.month = "2025-11"
selected_index = months.index(st.session_state.month)
previous, select, advance = st.columns([1, 4, 1], vertical_alignment="bottom")
previous.button("← Previous", disabled=selected_index == 0, on_click=step, args=(-1,), width="stretch")
month = select.selectbox("Review month", months, key="month", format_func=month_name)
advance.button("Next →", disabled=selected_index == len(months) - 1, on_click=step, args=(1,), width="stretch")
view = data[month]
latest = view["company"][-1]
st.caption(f"Month-end snapshot · Operating records before {view['cutoff']}. Holdout results enter when follow-up closes, including at the cutoff boundary.")
kpis = st.columns(4)
for slot, (title, value) in zip(kpis, [
    ("Net revenue", money(latest["net_revenue"])),
    ("Contribution", money(latest["contribution"])),
    ("Retained members", f"{latest['n_retained']:,}"),
    ("Historical CAC", money(latest["historical_cac"], 2)),
]):
    slot.metric(title, value)

decision, retention, mix = st.tabs(["Acquisition decision", "Retention triangle", "Segment mix & revenue"])
with decision:
    if view["supports_expansion"]:
        first = next(month_name(m) for m in months[:selected_index + 1] if data[m]["supports_expansion"])
        st.success(f"Search · Build skill supports a measured expansion with a randomized holdout. First supported in {first}.")
    elif not view["tests"]:
        st.info("Keep testing. No acquisition holdout has completed by this cutoff.")
    else:
        st.info("Keep testing. The available Search · Build skill value and payback evidence does not yet meet the expansion rule.")
    focus = view["economics"].get("search/build_skill", {})
    focus_test = view["tests"].get("search/build_skill")
    if focus_test:
        value = focus.get("first_year", focus["observed_discounted"])
        value_label = "first-year LTV, observed + forecast" if forecast_available(focus) else "observed discounted contribution"
        evidence = f"Search · Build skill • {money(value)} {value_label} • {money(focus_test['icac'])} iCAC"
        if focus_test["high"] is not None:
            evidence += f" (upper 95% bound {money(focus_test['high'])})"
        if focus["incremental_payback"] is not None:
            evidence += f" • Payback at payment {focus['incremental_payback']}"
        st.markdown(evidence)
    st.subheader("Contribution value and acquisition cost")
    st.caption(f"Operating benchmark: {month_name(view['benchmark'])} joiners · Dollars per acquired customer · First-year value discounts twelve receipts at 1% per month.")
    rows = []
    for key, label in CELLS.items():
        cell = view["economics"].get(key)
        if cell is None:
            continue
        test = view["tests"].get(key, {})
        value = cell.get("first_year")
        cost = test.get("icac")
        rows.append({
            "Segment": label,
            "Observed discounted": money(cell["observed_discounted"]),
            "First-year LTV": money(value),
            "Forecast share": f"{cell['forecast_share']:.0%}" if "forecast_share" in cell else "—",
            "Historical CAC": money(cell["cac"]),
            "Historical payback": payback(cell, "historical_payback", cell["cac"] is not None),
            "Credited CAC": money(test.get("credited_cac")),
            "iCAC": money(cost),
            "iCAC 95% interval": f"{money(test['low'])}–{money(test['high']) if test['high'] is not None else 'unbounded'}" if test else "—",
            "Value less iCAC": money(value - cost if value is not None and cost is not None else None),
            "iCAC payback": payback(cell, "incremental_payback", cost is not None),
            "Holdout closed": test.get("closed", "—"),
        })
    st.dataframe(
        rows, hide_index=True, width="stretch",
        column_order=[
            "Segment", "Observed discounted", "First-year LTV", "iCAC", "iCAC payback",
            "Value less iCAC", "iCAC 95% interval", "Forecast share", "Holdout closed",
            "Historical CAC", "Historical payback", "Credited CAC",
        ],
    )
    st.caption("Payback is the first payment whose undiscounted cumulative contribution covers the named CAC. Before December 2025 the view uses observed history exclusively. A dash marks an unavailable value.")
    st.subheader("Cumulative contribution vs. cost")
    selected = st.selectbox("Campaign segment", list(CELLS), format_func=CELLS.get)
    cell = view["economics"].get(selected)
    if cell:
        observed = [p for p in cell["path"] if not p["forecast"]]
        forecast = [p for p in cell["path"] if p["forecast"]]
        series = [dict(p, status="Observed") for p in observed]
        if forecast:
            series.extend(dict(p, status="Forecast") for p in [observed[-1], *forecast])
        line = alt.Chart(pd.DataFrame(series)).mark_line(point=True, strokeWidth=3).encode(
            x=alt.X("payment:Q", title="Monthly payment", scale=alt.Scale(domain=[1, 12]), axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("cumulative:Q", title="Contribution per customer ($)"),
            color=alt.Color("status:N", title=None, scale=alt.Scale(domain=["Observed", "Forecast"] if forecast else ["Observed"], range=["#087e78", "#476ab0"])),
            strokeDash=alt.StrokeDash("status:N", legend=None, scale=alt.Scale(domain=["Observed", "Forecast"], range=[[1, 0], [6, 4]])),
            tooltip=["status:N", "payment:Q", alt.Tooltip("cumulative:Q", format="$.2f")],
        )
        costs = [{"Cost": label, "Amount": value} for label, value in [
            ("Historical CAC", cell["cac"]), ("iCAC", view["tests"].get(selected, {}).get("icac"))
        ] if value is not None]
        if costs:
            lines = alt.Chart(pd.DataFrame(costs)).mark_rule(strokeWidth=2).encode(
                y="Amount:Q", color=alt.Color("Cost:N", title=None, scale=alt.Scale(range=["#687482", "#ce5928"])),
                tooltip=["Cost:N", alt.Tooltip("Amount:Q", format="$.2f")],
            )
            line = alt.layer(line, lines).resolve_scale(color="independent")
        st.altair_chart(line.properties(height=310), width="stretch")
    with st.expander("How the expansion rule works"):
        st.write("Consider a measured Search · Build skill expansion when available discounted contribution per customer exceeds the upper bound of the latest completed iCAC interval and the contribution path shows payback. The report assumes incremental buyers follow the matching operating cohort. Review later acquisition waves and early contribution before committing more budget.")

with retention:
    st.subheader("Observed cohort retention")
    st.caption("Joining month sets the cohort. Payment 1 is the joining month. Blank cells represent payments beyond this cutoff.")
    records = pd.DataFrame(view["retention"])
    records["Retained"] = records.n_retained / records.n_acquired
    pivot = records.pivot(index="cohort", columns="payment", values="Retained").reindex(columns=range(1, 25))
    labels = pivot.map(lambda value: f"{value:.0%}" if pd.notna(value) else "")
    gradient = colormaps["YlGnBu"]

    def retention_style(_labels):
        return pivot.map(lambda value: (
            f"background-color:{to_hex(gradient(value))};color:{'#ffffff' if value >= 0.65 else '#162936'}"
            if pd.notna(value) else ""
        ))

    st.dataframe(
        labels.style.apply(retention_style, axis=None),
        height=min(850, 43 + len(pivot) * 35), width="stretch",
    )

with mix:
    left, right = st.columns([1, 1.25])
    with left:
        st.subheader(f"New-member mix · {month_name(month)}")
        total = sum(row["n_acquired"] for row in view["mix"])
        mix_records = [
            {"Segment": CELLS.get(key, key), "Customers": row["n_acquired"],
             "Share": row["n_acquired"] / total, "Historical CAC": money(row["cac"], 2)}
            for row in view["mix"]
            for key in [f"{row['channel']}/{row['primary_need']}"]
        ]
        mix_frame = pd.DataFrame(mix_records)
        st.altair_chart(alt.Chart(mix_frame).mark_bar(cornerRadiusEnd=4).encode(
            x=alt.X("Share:Q", axis=alt.Axis(format="%"), scale=alt.Scale(domain=[0, 1])),
            y=alt.Y("Segment:N", title=None, sort=list(CELLS.values())),
            color=alt.Color("Segment:N", legend=None, scale=alt.Scale(domain=list(CELLS.values()), range=PALETTE)),
            tooltip=["Segment", "Customers", alt.Tooltip("Share:Q", format=".1%")],
        ).properties(height=175), width="stretch")
        st.dataframe(mix_frame, hide_index=True, column_config={"Share": st.column_config.NumberColumn(format="percent")}, width="stretch")
    with right:
        st.subheader("Observed monthly revenue and contribution")
        trend = pd.DataFrame(view["company"]).rename(columns={"net_revenue": "Net revenue", "contribution": "Contribution"})
        trend = trend.melt(id_vars=["month"], value_vars=["Net revenue", "Contribution"], var_name="Metric", value_name="Amount")
        st.altair_chart(alt.Chart(trend).mark_line(point=True, strokeWidth=3).encode(
            x=alt.X("month:T", title=None, axis=alt.Axis(format="%b %Y")),
            y=alt.Y("Amount:Q", title="Dollars", axis=alt.Axis(format="$,.0f")),
            color=alt.Color("Metric:N", title=None, scale=alt.Scale(range=["#087e78", "#476ab0"])),
            tooltip=[alt.Tooltip("month:T", format="%B %Y"), "Metric", alt.Tooltip("Amount:Q", format="$.2f")],
        ).properties(height=345), width="stretch")
