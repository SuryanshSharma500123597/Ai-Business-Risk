"""Plain definitions of the risk engine's metrics, used as evidence for the AI explanation.

Each sentence describes what the calculator in ``backend/risk_engine/metrics`` computes. The text
carries no figure and no threshold on purpose: digits here would widen the set of numbers the
explanation check accepts. Nothing here takes part in any calculation or score.
"""

from __future__ import annotations

from backend.risk_engine.registry import build_default_registry

DEFINITIONS: dict[str, str] = {
    # financial strength
    "gross_margin": "Gross profit as a share of revenue.",
    "operating_margin": "Earnings before interest and tax as a share of revenue.",
    "net_margin": "Net income as a share of revenue.",
    "roa": "Net income over a year divided by total assets.",
    "roe": "Net income over a year divided by shareholders' equity.",
    "debt_to_equity": (
        "Total debt divided by shareholders' equity. Without a total debt figure it is built "
        "from short-term and long-term debt, and is left out unless both are entered."
    ),
    "debt_to_ebitda": (
        "Total debt divided by a year's earnings before interest, tax, depreciation and "
        "amortisation. Without a total debt figure it is built from short-term and long-term "
        "debt, and is left out unless both are entered."
    ),
    "interest_coverage": (
        "Earnings before interest and tax divided by interest expense. A fixed placeholder is "
        "used when there is no interest expense."
    ),
    "dscr": (
        "A year's earnings before interest, tax, depreciation and amortisation divided by a "
        "year's interest expense plus short-term debt. It is left out when either was not "
        "entered, and a fixed placeholder is used when there is nothing to service."
    ),
    # liquidity
    "current_ratio": "Current assets divided by current liabilities.",
    "quick_ratio": (
        "Current assets without inventory, divided by current liabilities. It is left out when "
        "inventory was not entered."
    ),
    "cash_ratio": "Cash alone divided by current liabilities.",
    "cash_runway_months": (
        "How many months the cash balance would last at the average operating cash flow of the "
        "most recent periods, when that average is negative. It is left out when recent "
        "operating cash flow was not entered."
    ),
    "st_obligation_coverage": (
        "Cash alone divided by short-term debt, or by current liabilities when no short-term debt "
        "is reported. Receivables, inventory and other assets are not counted."
    ),
    # market
    "rate_sensitivity": (
        "The extra yearly interest from a one percentage point rise on floating-rate debt, as a "
        "share of a year's earnings before interest, tax, depreciation and amortisation."
    ),
    "fx_exposure_score": (
        "An index built from the share of imported costs and of foreign revenue, reduced by a "
        "fixed assumed ability to pass price changes on."
    ),
    "commodity_exposure_score": (
        "An index built from the share of costs exposed to commodity prices, reduced by a "
        "fixed assumed ability to pass price changes on."
    ),
    "revenue_volatility": (
        "How much revenue growth varies from one period to the next, expressed per year "
        "according to the length of the periods."
    ),
    "equity_volatility": "How much the share price's daily returns vary, annualised.",
    "beta": "How strongly the share's returns move with the market's returns.",
    "var_95": "A daily loss that past returns exceeded only on the worst few days.",
    "es_95": "The average daily loss on the worst few days of past returns.",
    # credit
    "dso": (
        "Receivables compared with a year's revenue, expressed in days: how long customers take "
        "to pay. A fixed placeholder is used when revenue is not positive."
    ),
    "receivables_concentration": "How much of the customer base rests on a few large customers.",
    "receivable_trend": (
        "The direction and speed of change in days sales outstanding over the latest year of "
        "monthly data, expressed per year."
    ),
    "altman_z_distance": (
        "A weighted combination of balance sheet and earnings ratios used to indicate "
        "financial distress. Net income stands in for retained earnings, and missing net "
        "income, equity or revenue is counted as zero."
    ),
    "merton_dd": "How far estimated asset value stands above debt, allowing for volatility.",
    # operational
    "dio": (
        "Inventory compared with a year's cost of goods sold, expressed in days: how long stock "
        "is held."
    ),
    "dpo": (
        "Payables compared with a year's cost of goods sold, expressed in days: how long the "
        "company takes to pay suppliers."
    ),
    "ccc": (
        "Days sales outstanding plus days inventory outstanding minus days payables outstanding: "
        "how long cash is tied up in operations."
    ),
    "supplier_concentration": "How much of purchasing rests on a few large suppliers.",
    "opex_rigidity": (
        "The share of operating expenses treated as fixed. This is currently a fixed default "
        "assumption, the same for every company, and not a measurement."
    ),
    "single_source_flags": "The number of suppliers that each give a dominant share of purchases.",
    # concentration
    "hhi": (
        "A concentration index over customers, suppliers, products and regions, averaged over "
        "those reported."
    ),
    "cr1": "The largest single share among customers, suppliers, products or regions, averaged.",
    "cr3": (
        "The combined share of the largest few customers, suppliers, products or regions, averaged."
    ),
    # macro
    "inflation_passthrough": "The change in gross margin compared with consumer price inflation.",
    "rate_environment": "How far the current interest rate stands above its recent typical level.",
    "fx_volatility": "How much daily exchange rates vary, annualised.",
    "gdp_sensitivity": (
        "An assumed response of the company's sector to changes in economic output, multiplied by "
        "an assumed variability of that output."
    ),
}

#: Wording for runs made before registry 3.0.0, which counted some absent amounts as zero.
ZERO_FILL_DEFINITIONS: dict[str, str] = {
    "debt_to_equity": (
        "Total debt divided by shareholders' equity. Without a total debt figure it is built "
        "from short-term and long-term debt, counting a missing one as zero."
    ),
    "debt_to_ebitda": (
        "Total debt divided by a year's earnings before interest, tax, depreciation and "
        "amortisation. Without a total debt figure it is built from short-term and long-term "
        "debt, counting a missing one as zero."
    ),
    "dscr": (
        "A year's earnings before interest, tax, depreciation and amortisation divided by a "
        "year's interest expense plus short-term debt. A missing amount is counted as zero, and "
        "a fixed placeholder is used when there is nothing to service."
    ),
    "quick_ratio": (
        "Current assets without inventory, divided by current liabilities. Missing inventory "
        "is counted as zero."
    ),
    "cash_runway_months": (
        "How many months the cash balance would last at the recent rate of negative operating "
        "cash flow. Missing operating cash flow is counted as zero, which reads as an "
        "unconstrained runway."
    ),
}

#: What the same indicators computed before registry 2.0.0, kept for explaining stored runs.
PERIOD_DEFINITIONS: dict[str, str] = {
    "roa": "Net income of the latest period divided by total assets.",
    "roe": "Net income of the latest period divided by shareholders' equity.",
    "debt_to_ebitda": (
        "Total debt divided by the latest period's earnings before interest, tax, depreciation "
        "and amortisation. Without a total debt figure it is built from short-term and "
        "long-term debt, counting a missing one as zero."
    ),
    "dscr": (
        "The latest period's earnings before interest, tax, depreciation and amortisation "
        "divided by interest expense plus short-term debt. A missing amount is counted as "
        "zero, and a fixed placeholder is used when there is nothing to service."
    ),
    "rate_sensitivity": (
        "The extra interest from a one percentage point rise on floating-rate debt, as a share of "
        "the latest period's earnings before interest, tax, depreciation and amortisation."
    ),
    "revenue_volatility": (
        "How much revenue growth varies from one period to the next, annualised on the "
        "assumption that the periods are months."
    ),
    "cash_runway_months": (
        "How long the cash balance would last at the recent rate of negative operating cash "
        "flow. Missing operating cash flow is counted as zero, which reads as an unconstrained "
        "runway."
    ),
    "dso": (
        "Receivables compared with one period's revenue, expressed in days: how long customers "
        "take to pay. A fixed placeholder is used when revenue is not positive."
    ),
    "receivable_trend": (
        "The direction and speed of change in days sales outstanding over the periods, "
        "expressed per year on the assumption that the periods are months."
    ),
    "dio": (
        "Inventory compared with one period's cost of goods sold, expressed in days: how long "
        "stock is held."
    ),
    "dpo": (
        "Payables compared with one period's cost of goods sold, expressed in days: how long the "
        "company takes to pay suppliers."
    ),
}

_REGISTRY = build_default_registry()


def definition(metric_id: str, *, period_flows: bool = False, zero_fill: bool = False) -> str:
    """``period_flows``: a run before registry 2.0.0. ``zero_fill``: a run before 3.0.0."""
    if period_flows and metric_id in PERIOD_DEFINITIONS:
        return PERIOD_DEFINITIONS[metric_id]
    if (period_flows or zero_fill) and metric_id in ZERO_FILL_DEFINITIONS:
        return ZERO_FILL_DEFINITIONS[metric_id]
    return DEFINITIONS.get(metric_id, "")


def scoring_direction(metric_id: str) -> str:
    """Which way the engine's own anchor points score the value, without stating any anchor."""
    metric = _REGISTRY.get(metric_id)
    if metric is None:
        return ""
    scores = [score for _, score in sorted(metric.anchors)]
    if scores == sorted(scores):
        return "a higher value is scored as riskier"
    if scores == sorted(scores, reverse=True):
        return "a higher value is scored as safer"
    return "both unusually low and unusually high values are scored as riskier"
