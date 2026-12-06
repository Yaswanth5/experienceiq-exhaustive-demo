"""Every code word an event may contain. Anything else is refused.

Fixed lists, not patterns: a pattern would let a persona, scenario, or friction
code such as "p06" or "f03" slip through. Add words here as the site grows.
"""

ELEMENTS = frozenset({
    "nav.home", "nav.search", "nav.financials", "nav.help",
    "fin.tab.income_statement", "fin.tab.balance_sheet", "fin.tab.cash_flow",
    "fin.period.annual", "fin.period.quarterly",
    "fin.table", "fin.next", "notice.banner",
    "home.cta.financials", "home.search.submit", "home.search.result", "fin.download",
})  # fmt: skip

FILTERS = frozenset({"sector", "period"})
TABS = frozenset({"income_statement", "balance_sheet", "cash_flow"})
FIELDS = frozenset({"pass_rule"})
ERRORS = frozenset({"render_failed", "request_failed", "too_short", "no_file", "script_error"})
ROUTES = frozenset({"quote.get", "financials.get", "export.get"})
COMPONENTS = frozenset({"app", "chart", "financial_tabs", "financial_table"})
STATES = frozenset({"filters"})
GOALS = frozenset({"statement_opened", "period_changed", "periods_compared", "alert_saved"})
