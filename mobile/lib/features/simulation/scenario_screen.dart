import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'stress_screen.dart';

typedef ShockField = ({
  String key,
  String name,
  String unit,
  double min,
  double? max,
});

/// Frozen scenario bounds (backend/simulation/scenarios.py); the server stays authoritative.
const shockFields = <ShockField>[
  (
    key: 'revenue_change_pct',
    name: 'Revenue change',
    unit: '%',
    min: -50,
    max: 50,
  ),
  (
    key: 'cogs_change_pct',
    name: 'Cost of goods sold change',
    unit: '%',
    min: -50,
    max: 50,
  ),
  (
    key: 'opex_change_pct',
    name: 'Operating expense change',
    unit: '%',
    min: -50,
    max: 50,
  ),
  (
    key: 'interest_rate_change_pp',
    name: 'Interest rate change',
    unit: 'pp',
    min: -5,
    max: 5,
  ),
  (key: 'fx_change_pct', name: 'FX change', unit: '%', min: -50, max: 50),
  (
    key: 'commodity_price_change_pct',
    name: 'Commodity price change',
    unit: '%',
    min: -50,
    max: 100,
  ),
  (
    key: 'supplier_disruption_pct',
    name: 'Supplier disruption',
    unit: '%',
    min: 0,
    max: 100,
  ),
  (
    key: 'capex_change_pct',
    name: 'Capex change',
    unit: '%',
    min: -100,
    max: 100,
  ),
  (
    key: 'ar_days_change',
    name: 'Receivable days change',
    unit: 'days',
    min: -30,
    max: 60,
  ),
  (
    key: 'one_off_cost',
    name: 'One-off cost',
    unit: 'currency',
    min: 0,
    max: null,
  ),
];

/// The typed form as scenario parameters, or the first problem with it.
({Json? params, String? error}) buildScenario(Map<String, String> values) {
  ({Json? params, String? error}) fail(String message) =>
      (params: null, error: message);
  final name = (values['name'] ?? '').trim();
  if (name.isEmpty) return fail('Give the scenario a name.');
  if (name.length > 80) return fail('The name can be at most 80 characters.');
  final horizon = int.tryParse(values['horizon_months'] ?? '');
  final ramp = int.tryParse(values['ramp_months'] ?? '');
  if (horizon == null || horizon < 1 || horizon > 36) {
    return fail('Horizon must be 1 to 36 months.');
  }
  if (ramp == null || ramp < 0 || ramp > 12) {
    return fail('Ramp must be 0 to 12 months.');
  }
  if (ramp > horizon) {
    return fail('The ramp cannot be longer than the horizon.');
  }
  final params = <String, dynamic>{
    'name': name,
    'horizon_months': horizon,
    'ramp_months': ramp,
  };
  for (final field in shockFields) {
    final text = (values[field.key] ?? '').trim();
    // An empty shock box means "no change".
    final value = text.isEmpty ? 0.0 : double.tryParse(text);
    if (value == null) return fail('${field.name} must be a number.');
    params[field.key] = value;
  }
  return (params: params, error: null);
}

/// The non-zero shocks of stored scenario parameters.
class ScenarioParams extends StatelessWidget {
  const ScenarioParams(this.params, {super.key});

  final Json params;

  @override
  Widget build(BuildContext context) {
    final active = [
      for (final f in shockFields)
        if ((asDouble(params[f.key]) ?? 0) != 0) f,
    ];
    return Column(
      children: [
        FigureRow('Horizon', '${params['horizon_months'] ?? missing} months'),
        FigureRow('Phased in over', '${params['ramp_months'] ?? 0} months'),
        if (active.isEmpty) const FigureRow('Shocks', 'None'),
        for (final f in active)
          FigureRow(f.name, '${fmtNumber(asDouble(params[f.key]))} ${f.unit}'),
      ],
    );
  }
}

/// A scenario the server translated from words waits for the user before anything uses it.
class PendingScenario extends StatelessWidget {
  const PendingScenario({
    super.key,
    required this.analysisId,
    required this.scenarioId,
    required this.onDecided,
  });

  final String analysisId, scenarioId;
  final VoidCallback onDecided;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    Future<void> decide(bool confirm) async {
      await repo.decideScenario(scenarioId, confirm: confirm);
      onDecided();
    }

    return Section(
      title: 'Scenario awaiting your confirmation',
      subtitle: 'The run is paused. Nothing is calculated with this scenario before you confirm.',
      children: [
        FutureBuilder<List<Scenario>>(
          future: repo.scenarios(analysisId),
          builder: (context, snapshot) {
            final scenario = snapshot.data
                ?.where((s) => s.id == scenarioId)
                .firstOrNull;
            if (snapshot.hasError) return Text(describeError(snapshot.error!));
            if (scenario == null) return const LinearProgressIndicator();
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                if (scenario.sourceText != null)
                  Text('Description: ${scenario.sourceText}'),
                ScenarioParams(scenario.params),
                for (final note in scenario.notes) Text('• $note'),
              ],
            );
          },
        ),
        const SizedBox(height: 8),
        BusyButton(
          label: 'Confirm and continue',
          onPressed: () => decide(true),
        ),
        BusyButton(
          label: 'Run without this scenario',
          outlined: true,
          onPressed: () => decide(false),
        ),
      ],
    );
  }
}

class ScenarioScreen extends StatefulWidget {
  const ScenarioScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  State<ScenarioScreen> createState() => _ScenarioScreenState();
}

class _ScenarioScreenState extends State<ScenarioScreen> {
  final Map<String, TextEditingController> _fields = {
    'name': TextEditingController(),
    'horizon_months': TextEditingController(text: '12'),
    'ramp_months': TextEditingController(text: '0'),
    for (final f in shockFields) f.key: TextEditingController(),
  };
  Future<List<Preset>>? _presets;
  String? _error;

  @override
  void dispose() {
    for (final c in _fields.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _use(Preset preset) => setState(() {
    _error = null;
    _fields['name']!.text = label(preset.name);
    _fields['horizon_months']!.text = '12';
    _fields['ramp_months']!.text = '0';
    for (final f in shockFields) {
      _fields[f.key]!.text = '';
    }
    for (final entry in preset.params.entries) {
      _fields[entry.key]?.text = '${entry.value}';
    }
  });

  Future<void> _create() async {
    setState(() => _error = null);
    final built = buildScenario({
      for (final e in _fields.entries) e.key: e.value.text,
    });
    if (built.error != null) {
      setState(() => _error = built.error);
      return;
    }
    final messenger = ScaffoldMessenger.of(context);
    await AppScope.of(context).repo
        .createScenario(widget.analysisId, built.params!);
    messenger.showSnackBar(
      const SnackBar(content: Text('Scenario saved. It is listed at the top.')),
    );
  }

  Widget _number(String key, String name, {String? helper}) => TextField(
    key: Key('scenario-$key'),
    controller: _fields[key],
    keyboardType: const TextInputType.numberWithOptions(
      decimal: true,
      signed: true,
    ),
    textInputAction: TextInputAction.next,
    decoration: InputDecoration(labelText: name, helperText: helper),
  );

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    _presets ??= repo.presets();
    return Scaffold(
      appBar: AppBar(title: const Text('Scenario simulation')),
      body: Loader<List<Scenario>>(
        load: () => repo.scenarios(widget.analysisId),
        builder: (context, scenarios, reload) => [
          if (scenarios.isNotEmpty)
            Section(
              key: const ValueKey('scenario-list'),
              title: 'Scenarios for this assessment',
              children: [
                for (final (i, s) in scenarios.indexed)
                  ExpansionTile(
                    key: ValueKey(s.id),
                    tilePadding: EdgeInsets.zero,
                    shape: const Border(),
                    initiallyExpanded: i == 0,
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    title: Text(s.title, style: context.type.titleSmall),
                    subtitle: Text(
                      fmtMoment(s.createdAt),
                      style: context.type.bodySmall,
                    ),
                    trailing: StatusTag(s.status),
                    children: [
                      ScenarioParams(s.params),
                      if (s.clamped.isNotEmpty)
                        Notice(
                          tone: NoticeTone.warn,
                          text:
                              'Clamped to the allowed range: ${s.clamped.join(', ')}',
                        ),
                      for (final note in s.notes) Text('• $note'),
                      if (s.canStressTest)
                        FilledButton(
                          onPressed: () => push(
                            context,
                            StressScreen(
                              analysisId: widget.analysisId,
                              scenarioId: s.id,
                            ),
                          ),
                          child: const Text('Stress test this scenario'),
                        ),
                      if (s.status == 'awaiting_confirmation') ...[
                        BusyButton(
                          label: 'Confirm parameters',
                          onPressed: () =>
                              repo.decideScenario(s.id, confirm: true),
                        ),
                        BusyButton(
                          label: 'Cancel scenario',
                          outlined: true,
                          onPressed: () =>
                              repo.decideScenario(s.id, confirm: false),
                        ),
                      ],
                    ],
                  ),
              ],
            ),
          Section(
            key: const ValueKey('scenario-form'),
            title: 'New scenario',
            subtitle: 'Shocks applied to the deterministic digital twin. The server checks the limits.',
            children: [
              FutureBuilder<List<Preset>>(
                future: _presets,
                builder: (context, snapshot) => snapshot.hasError
                    ? Text(
                        'Presets unavailable: ${describeError(snapshot.error!)}',
                      )
                    : Wrap(
                        spacing: 8,
                        children: [
                          for (final p in snapshot.data ?? const <Preset>[])
                            ActionChip(
                              label: Text(label(p.name)),
                              onPressed: () => _use(p),
                            ),
                        ],
                      ),
              ),
              const SizedBox(height: 12),
              Column(
                spacing: 12,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  TextField(
                    key: const Key('scenario-name'),
                    controller: _fields['name'],
                    decoration: const InputDecoration(labelText: 'Name'),
                  ),
                  _number('horizon_months', 'Horizon, months (1 to 36)'),
                  _number('ramp_months', 'Months to phase in (0 to 12)'),
                  for (final f in shockFields)
                    _number(
                      f.key,
                      '${f.name} (${f.unit})',
                      helper:
                          '${fmtNumber(f.min)} to ${f.max == null ? 'no upper limit' : fmtNumber(f.max)}'
                          '${f.key == 'revenue_change_pct' || f.key == 'fx_change_pct' ? ' · applied every month, so it compounds' : ''}',
                    ),
                  Text(
                    'An empty box means no change.',
                    style: context.type.bodySmall,
                  ),
                  if (_error != null)
                    Notice(tone: NoticeTone.error, text: _error!),
                  BusyButton(
                    label: 'Create scenario',
                    onPressed: _create,
                    onError: (e) => setState(() => _error = describeError(e)),
                  ),
                ],
              ),
            ],
          ),
        ],
      ),
    );
  }
}
