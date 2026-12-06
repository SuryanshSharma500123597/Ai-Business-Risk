import 'package:intl/intl.dart';

import '../data/models.dart';

const missing = '—';

String fmtNumber(num? value, [int digits = 2]) {
  if (value == null || !value.isFinite) return missing;
  final format = NumberFormat.decimalPattern('en_IN')
    ..minimumFractionDigits = 0
    ..maximumFractionDigits = digits;
  return format.format(value);
}

String fmtScore(double? value) =>
    value == null || !value.isFinite ? missing : value.toStringAsFixed(1);

/// A fraction (0.25) as a percentage.
String fmtFraction(double? value, [int digits = 1]) =>
    value == null || !value.isFinite
    ? missing
    : '${(value * 100).toStringAsFixed(digits)}%';

/// "12.4 Cr" / "3.2 L" style short form for chart labels and tiles.
String fmtCompact(double? value) {
  if (value == null || !value.isFinite) return missing;
  final abs = value.abs();
  if (abs >= 1e7) return '${fmtNumber(value / 1e7, 2)} Cr';
  if (abs >= 1e5) return '${fmtNumber(value / 1e5, 2)} L';
  return fmtNumber(value, 0);
}

final _timeWithoutZone = RegExp(
  r'^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$',
);

/// Server times are UTC; some arrive without a zone marker. A plain date is not a time.
DateTime? parseServerTime(String? value) {
  if (value == null) return null;
  return DateTime.tryParse(
    _timeWithoutZone.hasMatch(value) ? '${value}Z' : value,
  )?.toLocal();
}

String fmtDay(String? value) {
  final date = parseServerTime(value);
  return date == null
      ? (value ?? missing)
      : DateFormat('d MMM yyyy').format(date);
}

String fmtMoment(String? value) {
  final date = parseServerTime(value);
  return date == null
      ? (value ?? missing)
      : DateFormat('d MMM yyyy, HH:mm').format(date);
}

const _words = {
  'fx': 'FX',
  'saas': 'SaaS',
  'ebitda': 'EBITDA',
  'ebit': 'EBIT',
  'dscr': 'DSCR',
  'dso': 'DSO',
  'dio': 'DIO',
  'dpo': 'DPO',
  'ccc': 'CCC',
  'roa': 'ROA',
  'roe': 'ROE',
  'hhi': 'HHI',
  'var': 'VaR',
  'ar': 'AR',
  'cogs': 'COGS',
  'ml': 'ML',
};

/// "fx_shock" -> "FX shock".
String label(String value) {
  final words = value
      .replaceAll(RegExp(r'[_-]+'), ' ')
      .trim()
      .split(RegExp(r'\s+'));
  return [
    for (final (i, word) in words.indexed)
      _words[word.toLowerCase()] ??
          (i == 0 && word.isNotEmpty
              ? word[0].toUpperCase() + word.substring(1)
              : word),
  ].join(' ');
}

String sectorLabel(String sector) =>
    sector == 'services_saas' ? 'Services (SaaS)' : label(sector);

const _units = {
  'percent': '%',
  'ratio': 'ratio',
  'days': 'days',
  'months': 'months',
  'percentage_points': 'pp',
  'sigmas': 'σ',
  'days_per_year': 'days/yr',
  'index': 'index',
  'score': 'points',
  'count': '',
};

String unitLabel(String? unit) => unit == null ? '' : _units[unit] ?? unit;

String fmtWithUnit(double? value, String? unit, [int digits = 3]) {
  final text = fmtNumber(value, digits);
  if (text == missing) return 'Not available';
  final suffix = unitLabel(unit);
  if (suffix.isEmpty) return text;
  return suffix == '%' ? '$text%' : '$text $suffix';
}

const _rules = {
  'runway_below_6_months': 'Cash runway below 6 months',
  'dscr_below_1_2': 'Debt service coverage below 1.2',
  'interest_coverage_below_1_5': 'Interest coverage below 1.5',
  'cash_below_buffer': 'Cash below the minimum buffer',
  'funding_gap_occurred': 'Funding gap',
  'current_ratio_proxy_below_1': 'Current ratio below 1 (proxy)',
};

String ruleLabel(String rule) => _rules[rule] ?? label(rule);

const _indicators = {
  'revenue': 'Revenue',
  'ebitda': 'EBITDA',
  'net_income': 'Net income',
  'min_cash': 'Cash',
  'runway': 'Cash runway',
  'min_dscr': 'DSCR',
};

const _summaryLabels = {
  'min_cash': 'Lowest cash balance',
  'final_cash': 'Cash at the end',
  'final_ebitda': 'EBITDA in the last month',
  'final_debt': 'Debt at the end',
  'min_dscr': 'Lowest debt service coverage',
  'min_interest_coverage': 'Lowest interest coverage',
};

String summaryLabel(String key) => _summaryLabels[key] ?? indicatorLabel(key);

String indicatorLabel(String metric) => _indicators[metric] ?? label(metric);

/// The engine records 999 months of runway when no cash is being burnt.
String fmtIndicator(double? value, String metric) {
  if (metric.contains('runway') && value == 999) return 'No cash burn';
  if (value != null && value.abs() >= 1e5) return fmtCompact(value);
  return fmtNumber(value);
}

const _nodes = {
  'validate_data': 'Checking the company data',
  'supervisor': 'Planning the analysis',
  'supervisor_gate': 'Checking the plan',
  'financial': 'Financial specialist',
  'market': 'Market specialist',
  'operational': 'Operations specialist',
  'macro': 'Macroeconomic specialist',
  'ml_anomaly': 'Looking for anomalies',
  'aggregator': 'Combining the findings',
  'scenario_translator': 'Translating the scenario',
  'guardrail_scenario_bounds': 'Checking the scenario limits',
  'stress_engine': 'Running the stress test',
  'mitigation': 'Finding mitigations',
  'report': 'Writing the report',
  'numeric_verifier': 'Verifying every number',
  'finalize': 'Finishing up',
};

String nodeLabel(String node) => _nodes[node] ?? label(node);

/// The category word, or a plain statement that none is assigned.
String categoryText(String? severity, PossibleRange? range) {
  if (range != null && !range.determined) {
    return 'Not determined (${range.lowCategory} to ${range.highCategory})';
  }
  return severity == null ? 'Not available' : label(severity);
}

/// Null when nothing was left out, so no range needs to be shown.
String? rangeText(PossibleRange? range) => range == null || range.leftOut == 0
    ? null
    : 'Possible range ${fmtScore(range.low)} to ${fmtScore(range.high)}';
