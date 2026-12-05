// Manual monthly periods: field list and the checks run before anything is sent. A port of
// frontend/src/lib/financials.ts, which mirrors the backend rules. The backend stays the
// authority and checks every submission again. Nothing here fills a blank or rescales a number.

import 'package:intl/intl.dart';

import '../../data/models.dart';

const fieldGroups = <String, Map<String, String>>{
  'Income statement': {
    'revenue': 'Revenue',
    'cogs': 'Cost of goods sold',
    'gross_profit': 'Gross profit',
    'opex': 'Operating expenses',
    'ebitda': 'EBITDA',
    'da': 'Depreciation and amortisation',
    'ebit': 'EBIT',
    'interest_expense': 'Interest expense',
    'tax': 'Tax',
    'net_income': 'Net income',
  },
  'Balance sheet': {
    'cash': 'Cash',
    'receivables': 'Receivables',
    'inventory': 'Inventory',
    'payables': 'Payables',
    'current_assets': 'Current assets',
    'current_liabilities': 'Current liabilities',
    'total_assets': 'Total assets',
    'total_liabilities': 'Total liabilities',
    'equity': 'Equity',
    'total_debt': 'Total debt',
    'st_debt': 'Short-term debt',
    'lt_debt': 'Long-term debt',
  },
  'Cash flow': {
    'capex': 'Capital expenditure',
    'ocf': 'Operating cash flow',
    'fcf': 'Free cash flow',
    'dividends': 'Dividends',
  },
};

final fieldLabels = <String, String>{
  for (final group in fieldGroups.values) ...group,
};

String fieldLabel(String key) => fieldLabels[key] ?? key;

/// The nine concepts of the 70% coverage gate, judged on the latest period.
const requiredFields = [
  'revenue',
  'cogs',
  'cash',
  'current_assets',
  'current_liabilities',
  'total_assets',
  'total_liabilities',
  'equity',
  'interest_expense',
];

const _nonNegative = {
  'revenue',
  'cash',
  'receivables',
  'inventory',
  'payables',
  'current_assets',
  'current_liabilities',
  'total_assets',
  'total_liabilities',
  'total_debt',
  'st_debt',
  'lt_debt',
};

const coverageGatePct = 70;
const stressMonths = 12;
const maxMonths = 120;

/// A month as "2025-01".
String monthKey(int year, int month) =>
    '$year-${month.toString().padLeft(2, '0')}';

String addMonths(String month, int count) {
  final parts = month.split('-').map(int.parse).toList();
  final index = parts[0] * 12 + parts[1] - 1 + count;
  return monthKey(index ~/ 12, index % 12 + 1);
}

List<String> monthRange(String first, int count) => [
  for (var i = 0; i < count; i++) addMonths(first, i),
];

String _day(DateTime date) => DateFormat('yyyy-MM-dd').format(date);

({String start, String end}) monthBounds(String month) {
  final parts = month.split('-').map(int.parse).toList();
  return (start: '$month-01', end: _day(DateTime(parts[0], parts[1] + 1, 0)));
}

String monthLabel(String month) {
  final parts = month.split('-').map(int.parse).toList();
  return DateFormat('MMM yyyy').format(DateTime(parts[0], parts[1]));
}

/// The month after the latest stored period, or twelve finished months for an empty company.
({String first, int count}) defaultRange(List<Period> stored, DateTime today) {
  if (stored.isNotEmpty) {
    final latest = ([for (final p in stored) p.end]..sort()).last;
    return (first: addMonths(latest.substring(0, 7), 1), count: 1);
  }
  return (
    first: addMonths(monthKey(today.year, today.month), -stressMonths),
    count: stressMonths,
  );
}

/// A number as typed (commas and spaces allowed), null when blank, NaN when not a number.
double? parseAmount(String text) {
  final cleaned = text.replaceAll(RegExp(r'[,\s]'), '');
  if (cleaned.isEmpty) return null;
  if (!RegExp(r'^-?(\d+(\.\d*)?|\.\d+)$').hasMatch(cleaned)) return double.nan;
  final value = double.parse(cleaned);
  return value.isFinite ? value : double.nan;
}

bool _close(double a, double b) =>
    (a - b).abs() <=
    0.005 * [a.abs(), b.abs(), 1.0].reduce((x, y) => x > y ? x : y);

List<String> _identityProblems(Map<String, double> v) {
  final problems = <String>[];
  final ta = v['total_assets'],
      tl = v['total_liabilities'],
      equity = v['equity'];
  final gp = v['gross_profit'], revenue = v['revenue'], cogs = v['cogs'];
  final ca = v['current_assets'],
      cash = v['cash'],
      receivables = v['receivables'];
  final debt = v['total_debt'], st = v['st_debt'], lt = v['lt_debt'];
  if (ta != null && tl != null && equity != null && !_close(ta, tl + equity)) {
    problems.add('total assets must equal total liabilities plus equity');
  }
  if (gp != null &&
      revenue != null &&
      cogs != null &&
      !_close(gp, revenue - cogs)) {
    problems.add('gross profit must equal revenue minus cost of goods sold');
  }
  if (ca != null &&
      cash != null &&
      receivables != null &&
      (ca < cash || ca < receivables)) {
    problems.add('current assets cannot be less than cash or receivables');
  }
  if (debt != null && st != null && lt != null && !_close(debt, st + lt)) {
    problems.add('total debt must equal short-term plus long-term debt');
  }
  return problems;
}

class EntryCheck {
  EntryCheck(this.errors, this.notes, this.badCells, this.periods);

  /// Blocking: the backend would refuse the submission.
  final List<String> errors;

  /// Not blocking: what the entered data will not be able to do.
  final List<String> notes;

  /// Cells with a problem, as "month:field".
  final Set<String> badCells;
  final List<Json> periods;
}

/// [values] is month -> field -> typed text. A blank field is left out, never sent as zero.
EntryCheck checkEntry(
  List<String> months,
  Map<String, Map<String, String>> values,
  List<Period> stored,
  DateTime today,
) {
  final errors = <String>[];
  final notes = <String>[];
  final badCells = <String>{};
  final periods = <Json>[];

  if (months.isEmpty) errors.add('Choose the first month.');
  if (months.length > maxMonths) {
    errors.add('At most $maxMonths months can be saved at once.');
  }
  if (stored.any((p) => p.frequency != 'monthly')) {
    errors.add(
      'This company already holds periods that are not monthly; '
      'monthly periods cannot be mixed with them.',
    );
  }

  for (final month in months) {
    final name = monthLabel(month);
    final bounds = monthBounds(month);
    if (bounds.end.compareTo(_day(today)) > 0) {
      errors.add('$name has not finished yet.');
    }
    if (stored.any(
      (p) =>
          bounds.start.compareTo(p.end) <= 0 &&
          p.start.compareTo(bounds.end) <= 0,
    )) {
      errors.add('$name overlaps a period that is already stored.');
    }
    final parsed = <String, double>{};
    var broken = false;
    for (final entry in fieldLabels.entries) {
      final value = parseAmount(values[month]?[entry.key] ?? '');
      if (value == null) continue;
      if (value.isNaN) {
        errors.add('$name: ${entry.value} is not a number.');
      } else if (value < 0 && _nonNegative.contains(entry.key)) {
        errors.add('$name: ${entry.value} cannot be negative.');
      } else {
        parsed[entry.key] = value;
        continue;
      }
      broken = true;
      badCells.add('$month:${entry.key}');
    }
    if (!broken && parsed.isEmpty) {
      errors.add('$name has no values. Fill it in or remove it.');
    }
    errors.addAll([for (final p in _identityProblems(parsed)) '$name: $p.']);
    periods.add({
      'period_start': bounds.start,
      'period_end': bounds.end,
      'frequency': 'monthly',
      'source': 'manual',
      ...parsed,
    });
  }

  final latest = periods.isEmpty ? null : periods.last;
  final storedEnds = [for (final p in stored) p.end]..sort();
  final storedLatest = storedEnds.isEmpty ? '' : storedEnds.last;
  final isNewest =
      latest != null &&
      (latest['period_end'] as String).compareTo(storedLatest) > 0;
  if (isNewest) {
    final absent = [
      for (final key in requiredFields)
        if (!latest.containsKey(key)) key,
    ];
    final coverage =
        100 * (requiredFields.length - absent.length) / requiredFields.length;
    if (coverage < coverageGatePct) {
      errors.add(
        'The latest month needs more of the required values. '
        'Missing: ${absent.map(fieldLabel).join(', ')}.',
      );
    } else if (absent.isNotEmpty) {
      notes.add(
        'The latest month lacks ${absent.map(fieldLabel).join(', ')}. '
        'Metrics that need them will be unavailable.',
      );
    }
  }

  final total = stored.length + periods.length;
  if (total < stressMonths) {
    notes.add(
      'Stress testing needs at least $stressMonths monthly periods; this company would '
      'have $total. The risk profile still works.',
    );
  }
  final window = periods.length > stressMonths
      ? periods.sublist(periods.length - stressMonths)
      : periods;
  final gaps = [
    for (final key in const ['revenue', 'cogs', 'opex'])
      if (window.any((p) => !p.containsKey(key)))
        '${fieldLabel(key)} in every month',
    if (isNewest)
      for (final key in const ['cash', 'total_debt'])
        if (!latest.containsKey(key)) '${fieldLabel(key)} in the latest month',
  ];
  if (gaps.isNotEmpty) {
    notes.add('Stress testing also needs ${gaps.join(', ')}.');
  }

  return EntryCheck(errors, notes, badCells, periods);
}
