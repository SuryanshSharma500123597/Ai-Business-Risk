import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../analysis/assess_screen.dart';
import 'rules.dart';

/// One month at a time on a phone: pick the month, fill what is known, review, then save.
class FinancialsScreen extends StatefulWidget {
  const FinancialsScreen({super.key, required this.company});

  final CompanyDetail company;

  @override
  State<FinancialsScreen> createState() => _FinancialsScreenState();
}

class _FinancialsScreenState extends State<FinancialsScreen> {
  late String _first;
  late int _count;
  int _selected = 0;
  final Map<String, Map<String, String>> _values = {};
  EntryCheck? _review;
  List<String> _problems = const [];
  Set<String> _badCells = const {};
  bool _confirmed = false;
  String? _saveError;
  FinancialsAdded? _saved;
  bool _reading = false;
  String? _uploadError;
  String? _uploadNote;

  Future<void> _upload() async {
    final repo = AppScope.of(context).repo;
    final picked = await FilePicker.pickFile(
      type: FileType.custom,
      allowedExtensions: const ['csv', 'xlsx'],
    );
    if (picked == null || !mounted) return;
    setState(() {
      _reading = true;
      _uploadError = null;
      _uploadNote = null;
    });
    try {
      final result = await repo.extractDocument(
        widget.company.id,
        await picked.readAsBytes(),
        picked.name,
      );
      final months = [for (final m in result['months'] as List) '$m'];
      final values = result['values'] as Map;
      var filled = 0;
      final next = <String, Map<String, String>>{};
      for (final m in months) {
        next[m] = {};
        final fields = values[m];
        if (fields is Map) {
          fields.forEach((k, v) {
            next[m]!['$k'] = '$v';
            filled++;
          });
        }
      }
      final warnings = [for (final w in result['warnings'] as List) '$w'];
      if (!mounted) return;
      setState(() {
        _first = months.first;
        _count = months.length;
        _selected = 0;
        _values
          ..clear()
          ..addAll(next);
        _problems = const [];
        _badCells = const {};
        _uploadNote =
            '${picked.name}: $filled figure(s) read. Check them month by month.'
            '${warnings.isEmpty ? '' : '\n${warnings.join('\n')}'}';
      });
    } catch (error) {
      if (mounted) setState(() => _uploadError = describeError(error));
    } finally {
      if (mounted) setState(() => _reading = false);
    }
  }

  @override
  void initState() {
    super.initState();
    final range = defaultRange(widget.company.periods, DateTime.now());
    _first = range.first;
    _count = range.count;
  }

  List<String> get _months => monthRange(_first, _count);
  bool get _dirty =>
      _saved == null &&
      _values.values.any((m) => m.values.any((v) => v.isNotEmpty));

  void _check() {
    final check = checkEntry(
      _months,
      _values,
      widget.company.periods,
      DateTime.now(),
    );
    setState(() {
      _problems = check.errors;
      _badCells = check.badCells;
      _review = check.errors.isEmpty ? check : null;
      _confirmed = false;
      _saveError = null;
    });
  }

  Future<void> _save() async {
    final result = await AppScope.of(context).repo
        .addFinancials(widget.company.id, {
          'periods': _review!.periods,
          'currency': widget.company.currency,
          'unit': 'units',
        });
    if (mounted) setState(() => _saved = result);
  }

  /// Saves the reviewed figures, then starts an assessment with the default settings.
  Future<void> _saveAndRun() async {
    final repo = AppScope.of(context).repo;
    final navigator = Navigator.of(context);
    final result = await repo.addFinancials(widget.company.id, {
      'periods': _review!.periods,
      'currency': widget.company.currency,
      'unit': 'units',
    });
    if (mounted) setState(() => _saved = result);
    final id = await repo.startAnalysis(widget.company.id, {
      'include_ml': false,
      'scenario': {'mode': 'none'},
    });
    await navigator.pushReplacement(
      MaterialPageRoute(
        builder: (_) =>
            RunScreen(analysisId: id, companyName: widget.company.name),
      ),
    );
  }

  void _onSaveError(Object error) {
    var text = describeError(error);
    if (error is ApiException) {
      final problems = error.fieldProblems;
      if (problems.isNotEmpty) {
        text = '${error.message}\n${problems.take(8).join('\n')}';
      }
    }
    setState(() => _saveError = text);
  }

  Future<void> _pickFirst() async {
    final now = DateTime.now();
    final parts = _first.split('-').map(int.parse).toList();
    var year = parts[0];
    var month = parts[1];
    final picked = await showDialog<String>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, update) => AlertDialog(
          title: const Text('First month'),
          content: Row(
            children: [
              Expanded(
                child: DropdownButtonFormField<int>(
                  initialValue: month,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Month'),
                  items: [
                    for (var m = 1; m <= 12; m++)
                      DropdownMenuItem(
                        value: m,
                        child: Text(
                          monthLabel(monthKey(2000, m)).split(' ').first,
                        ),
                      ),
                  ],
                  onChanged: (v) => update(() => month = v!),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: DropdownButtonFormField<int>(
                  initialValue: year,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Year'),
                  items: [
                    for (var y = now.year; y >= now.year - 15; y--)
                      DropdownMenuItem(value: y, child: Text('$y')),
                  ],
                  onChanged: (v) => update(() => year = v!),
                ),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, monthKey(year, month)),
              child: const Text('Use'),
            ),
          ],
        ),
      ),
    );
    if (picked != null) {
      setState(() {
        _first = picked;
        _selected = 0;
      });
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_dirty,
    onPopInvokedWithResult: (didPop, _) async {
      if (didPop) return;
      final navigator = Navigator.of(context);
      final discard = await confirmDialog(
        context,
        title: 'Discard the typed figures?',
        message: 'They have not been saved.',
        action: 'Discard',
        destructive: true,
      );
      if (discard) {
        setState(_values.clear);
        WidgetsBinding.instance.addPostFrameCallback((_) => navigator.pop());
      }
    },
    child: Scaffold(
      appBar: AppBar(title: const Text('Financial data')),
      body: _saved != null
          ? _savedView(context, _saved!)
          : _review != null
          ? _reviewView(context, _review!)
          : _entryView(context),
    ),
  );

  Widget _entryView(BuildContext context) {
    final months = _months;
    final month = months[_selected.clamp(0, months.length - 1)];
    final filled =
        _values[month]?.values.where((v) => v.trim().isNotEmpty).length ?? 0;
    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(widget.company.name, style: context.type.titleMedium),
          Text(
            'Whole ${widget.company.currency} amounts, not thousands or lakhs. Leave a box empty '
            'when you do not have the figure. Fields marked * count towards the required data of '
            'the latest month. Assets must equal liabilities plus equity. Stored periods cannot be '
            'edited or removed afterwards.',
            style: context.type.bodySmall,
          ),
          FilledButton.tonalIcon(
            onPressed: _reading ? null : _upload,
            icon: _reading
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.upload_file),
            label: Text(_reading ? 'Reading file…' : 'Upload CSV or Excel file'),
          ),
          Text(
            'Months across the top (for example 2025-01), one line item per row, whole '
            '${widget.company.currency} amounts. Nothing is saved until you review it.',
            style: context.type.bodySmall,
          ),
          if (_uploadError != null)
            Text(_uploadError!, style: TextStyle(color: context.colors.error)),
          if (_uploadNote != null) Text(_uploadNote!),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              OutlinedButton.icon(
                onPressed: _pickFirst,
                icon: const Icon(Icons.calendar_month),
                label: Text('From ${monthLabel(_first)}'),
              ),
              IconButton.outlined(
                tooltip: 'Remove last month',
                onPressed: _count <= 1
                    ? null
                    : () => setState(() {
                        _count--;
                        if (_selected >= _count) _selected = _count - 1;
                      }),
                icon: const Icon(Icons.remove),
              ),
              Text('$_count month(s)', style: context.type.labelLarge),
              IconButton.outlined(
                tooltip: 'Add month',
                onPressed: _count >= maxMonths
                    ? null
                    : () => setState(() => _count++),
                icon: const Icon(Icons.add),
              ),
            ],
          ),
          SizedBox(
            height: 48,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              itemCount: months.length,
              separatorBuilder: (_, _) => const SizedBox(width: 8),
              itemBuilder: (context, i) {
                final bad = _badCells.any((c) => c.startsWith('${months[i]}:'));
                final has =
                    _values[months[i]]?.values.any(
                      (v) => v.trim().isNotEmpty,
                    ) ??
                    false;
                return ChoiceChip(
                  avatar: bad
                      ? Icon(Icons.error, color: context.colors.error, size: 18)
                      : (has ? const Icon(Icons.edit, size: 16) : null),
                  showCheckmark: false,
                  label: Text(monthLabel(months[i])),
                  selected: i == _selected,
                  onSelected: (_) => setState(() => _selected = i),
                );
              },
            ),
          ),
          Text(
            '${monthLabel(month)}: $filled field(s) filled',
            style: context.type.titleSmall,
          ),
          for (final group in fieldGroups.entries)
            Section(
              title: group.key,
              children: [
                for (final field in group.value.entries)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 10),
                    child: TextFormField(
                      key: Key('$month:${field.key}'),
                      initialValue: _values[month]?[field.key] ?? '',
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                        signed: true,
                      ),
                      textInputAction: TextInputAction.next,
                      decoration: InputDecoration(
                        labelText:
                            '${field.value}${requiredFields.contains(field.key) ? ' *' : ''}',
                        errorText: _badCells.contains('$month:${field.key}')
                            ? 'Check this value'
                            : null,
                      ),
                      onChanged: (v) {
                        final wasClean = !_dirty;
                        (_values[month] ??= {})[field.key] = v;
                        if (wasClean) setState(() {});
                      },
                    ),
                  ),
              ],
            ),
          if (_problems.isNotEmpty)
            Notice(
              tone: NoticeTone.error,
              title: 'Fix these before continuing',
              text:
                  '${_problems.take(10).join('\n')}'
                  '${_problems.length > 10 ? '\n…and ${_problems.length - 10} more.' : ''}',
            ),
          FilledButton(onPressed: _check, child: const Text('Review figures')),
          const SizedBox(height: 24),
        ],
      ),
    );
  }

  Widget _reviewView(BuildContext context, EntryCheck review) {
    final used = [
      for (final key in fieldLabels.keys)
        if (review.periods.any((p) => p.containsKey(key))) key,
    ];
    return PageBody(
      children: [
        Text('Review before saving', style: context.type.titleMedium),
        Text(
          'Amounts are in ${widget.company.currency}. A dash means "not recorded"; it is not saved '
          'as zero.',
          style: context.type.bodySmall,
        ),
        if (review.notes.isNotEmpty)
          Notice(
            tone: NoticeTone.warn,
            title: 'Note',
            text: review.notes.join('\n'),
          ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: DataTable(
            columnSpacing: 20,
            columns: [
              const DataColumn(label: Text('Field')),
              for (final m in _months)
                DataColumn(label: Text(monthLabel(m)), numeric: true),
            ],
            rows: [
              for (final key in used)
                DataRow(
                  cells: [
                    DataCell(Text(fieldLabel(key))),
                    for (final p in review.periods)
                      DataCell(
                        Text(
                          p.containsKey(key)
                              ? fmtNumber(p[key] as num, 6)
                              : missing,
                        ),
                      ),
                  ],
                ),
            ],
          ),
        ),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          value: _confirmed,
          onChanged: (v) => setState(() => _confirmed = v ?? false),
          title: Text(
            'These amounts are in ${widget.company.currency}, in whole units '
            '(not thousands, lakhs or millions).',
          ),
        ),
        if (_saveError != null)
          Notice(
            tone: NoticeTone.error,
            title: 'Nothing was saved',
            text: _saveError!,
          ),
        BusyButton(
          label: 'Save ${review.periods.length} month(s)',
          onPressed: _confirmed ? _save : null,
          onError: _onSaveError,
        ),
        BusyButton(
          label: 'Save and run assessment',
          outlined: true,
          onPressed: _confirmed ? _saveAndRun : null,
          onError: _onSaveError,
        ),
        OutlinedButton(
          onPressed: () => setState(() => _review = null),
          child: const Text('Back to editing'),
        ),
      ],
    );
  }

  Widget _savedView(BuildContext context, FinancialsAdded saved) => PageBody(
    children: [
      MessageView(
        icon: Icons.check_circle_outline,
        title: 'Saved',
        message:
            '${saved.added} month(s) saved. The company now has ${saved.total} period(s).',
      ),
      if (saved.coverage.warnings.isNotEmpty)
        Notice(
          tone: NoticeTone.warn,
          title: 'Please check',
          text: saved.coverage.warnings.join('\n'),
        ),
      BusyButton(
        label: 'Run risk assessment now',
        onPressed: () async {
          final repo = AppScope.of(context).repo;
          final navigator = Navigator.of(context);
          final id = await repo.startAnalysis(widget.company.id, {
            'include_ml': false,
            'scenario': {'mode': 'none'},
          });
          await navigator.pushReplacement(
            MaterialPageRoute(
              builder: (_) => RunScreen(
                analysisId: id,
                companyName: widget.company.name,
              ),
            ),
          );
        },
      ),
      OutlinedButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Back to the company'),
      ),
    ],
  );
}
