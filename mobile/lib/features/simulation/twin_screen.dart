import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'stress_screen.dart';

/// The digital twin: the company's unchanged simulation and hypothetical changes to it.
/// Nothing here is saved.
class TwinScreen extends StatelessWidget {
  const TwinScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Digital twin')),
      body: Loader<TwinOptions>(
        load: () => repo.twinOptions(analysisId),
        builder: (context, options, _) => [
          Text(
            'A deterministic monthly simulation of this company from its stored figures. Results '
            'are simulated, not forecasts of what will happen. Amounts are in ${options.currency}.',
            style: context.type.bodySmall,
          ),
          Section(
            title: 'Unchanged simulation',
            subtitle: '${options.horizon} months with no changes',
            children: [
              for (final entry in options.summary.entries)
                FigureRow(
                  summaryLabel(entry.key),
                  fmtIndicator(entry.value, entry.key),
                ),
              const Divider(),
              Text(
                options.breaches.isEmpty
                    ? 'No warning rule is breached.'
                    : 'Warning rules breached: ${options.breaches.map(ruleLabel).join(', ')}.',
              ),
              const SizedBox(height: 8),
              OutlinedButton(
                onPressed: () =>
                    push(context, StressScreen(analysisId: analysisId)),
                child: const Text('Month-by-month paths (stress testing)'),
              ),
            ],
          ),
          _WhatIf(analysisId: analysisId, options: options),
        ],
      ),
    );
  }
}

class _WhatIf extends StatefulWidget {
  const _WhatIf({required this.analysisId, required this.options});

  final String analysisId;
  final TwinOptions options;

  @override
  State<_WhatIf> createState() => _WhatIfState();
}

class _WhatIfState extends State<_WhatIf> {
  final Map<String, String> _values = {};
  late String _horizon = '${widget.options.horizon}';
  late String _ramp = '${widget.options.ramp}';
  WhatIfResult? _result;
  Intervention? _intervention;
  String? _error;

  ({int horizon, int ramp})? _timing() {
    final horizon = int.tryParse(_horizon);
    final ramp = int.tryParse(_ramp);
    final o = widget.options;
    if (horizon == null || horizon < o.minHorizon || horizon > o.maxHorizon) {
      setState(
        () => _error =
            'Months simulated must be ${o.minHorizon} to ${o.maxHorizon}.',
      );
      return null;
    }
    if (ramp == null || ramp < 0 || ramp > horizon) {
      setState(
        () => _error = 'Phase-in months must be 0 to the months simulated.',
      );
      return null;
    }
    return (horizon: horizon, ramp: ramp);
  }

  Future<void> _compare() async {
    final changes = <String, double>{};
    for (final lever in widget.options.levers) {
      final text = (_values[lever.field] ?? '').trim();
      if (text.isEmpty) continue;
      final value = double.tryParse(text);
      if (value == null || value < lever.min || value > lever.max) {
        setState(
          () => _error =
              '${lever.label} must be between ${fmtNumber(lever.min)} and '
              '${fmtNumber(lever.max)}.',
        );
        return;
      }
      if (value != 0) changes[lever.field] = value;
    }
    if (changes.isEmpty) {
      setState(() => _error = 'Enter at least one change.');
      return;
    }
    final timing = _timing();
    if (timing == null) return;
    setState(() {
      _error = null;
      _intervention = null;
    });
    final result = await AppScope.of(context).repo.whatIf(widget.analysisId, {
      'changes': changes,
      'horizon_months': timing.horizon,
      'ramp_months': timing.ramp,
    });
    if (mounted) setState(() => _result = result);
  }

  Future<void> _search() async {
    final timing = _timing();
    if (timing == null) return;
    setState(() {
      _error = null;
      _result = null;
    });
    final result = await AppScope.of(context).repo
        .minimumIntervention(widget.analysisId, {
          'goal': {'type': 'clear_breaches'},
          'levers': [for (final l in widget.options.levers) l.field],
          'horizon_months': timing.horizon,
          'ramp_months': timing.ramp,
        });
    if (mounted) setState(() => _intervention = result);
  }

  void _fail(Object error) => setState(() => _error = describeError(error));

  @override
  Widget build(BuildContext context) {
    const number = TextInputType.numberWithOptions(decimal: true, signed: true);
    final intervention = _intervention;
    return Section(
      title: 'What-if (hypothetical)',
      subtitle: 'Compare the unchanged simulation with your changes',
      children: [
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: [
            Row(
              spacing: 12,
              children: [
                Expanded(
                  child: TextFormField(
                    initialValue: _horizon,
                    keyboardType: number,
                    decoration: const InputDecoration(
                      labelText: 'Months simulated',
                    ),
                    onChanged: (v) => _horizon = v,
                  ),
                ),
                Expanded(
                  child: TextFormField(
                    initialValue: _ramp,
                    keyboardType: number,
                    decoration: const InputDecoration(
                      labelText: 'Phase-in months',
                    ),
                    onChanged: (v) => _ramp = v,
                  ),
                ),
              ],
            ),
            for (final lever in widget.options.levers)
              TextFormField(
                key: Key('lever-${lever.field}'),
                initialValue: _values[lever.field],
                keyboardType: number,
                decoration: InputDecoration(
                  labelText: '${lever.label} (${lever.unit})',
                  helperText:
                      '${lever.meaning} ${fmtNumber(lever.min)} to ${fmtNumber(lever.max)}.',
                ),
                onChanged: (v) => _values[lever.field] = v,
              ),
            if (_error != null) Notice(tone: NoticeTone.error, text: _error!),
            BusyButton(
              label: 'Compare with baseline',
              onPressed: _compare,
              onError: _fail,
            ),
            BusyButton(
              label: 'Find the smallest change that clears warnings',
              outlined: true,
              onPressed: _search,
              onError: _fail,
            ),
            if (intervention != null) ...[
              Text(switch (intervention.status) {
                'found' => 'Smallest change found',
                'already_met' => 'No change needed',
                _ => 'No feasible change',
              }, style: context.type.titleSmall),
              Text(intervention.explanation),
              Text(intervention.methodNote, style: context.type.bodySmall),
              if (intervention.comparison != null)
                _Comparison(intervention.comparison!),
            ],
            if (_result != null) _Comparison(_result!),
          ],
        ),
      ],
    );
  }
}

class _Comparison extends StatelessWidget {
  const _Comparison(this.result);

  final WhatIfResult result;

  static const _status = {
    'breached': 'breached',
    'not_breached': 'not breached',
    'unevaluable': 'cannot be evaluated',
  };

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Notice(tone: NoticeTone.warn, text: result.label),
      const SizedBox(height: 8),
      Text(
        'Changes: ${result.changes.map((c) => '${c.label} ${fmtNumber(c.value)} ${c.unit}').join('; ')} '
        '· ${result.horizon ?? missing} months',
      ),
      for (final i in result.indicators)
        FigureRow(
          indicatorLabel(i.metric),
          '${fmtIndicator(i.baseline, i.metric)} → ${fmtIndicator(i.simulated, i.metric)}',
          note:
              '${i.scope == 'trough' ? 'lowest point' : 'last month'}, baseline to simulated',
        ),
      const Divider(),
      for (final w in result.warnings)
        FigureRow(
          ruleLabel(w.rule),
          _status[w.simulated] ?? w.simulated,
          note: 'baseline: ${_status[w.baseline] ?? w.baseline}',
        ),
      Text(result.scoreNote, style: context.type.bodySmall),
    ],
  );
}
