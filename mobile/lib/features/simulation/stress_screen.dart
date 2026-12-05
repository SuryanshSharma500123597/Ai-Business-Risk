import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/charts.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'scenario_screen.dart';

typedef _Data = ({List<Scenario> scenarios, List<StressSummary> history});

class StressScreen extends StatefulWidget {
  const StressScreen({super.key, required this.analysisId, this.scenarioId});

  final String analysisId;
  final String? scenarioId;

  @override
  State<StressScreen> createState() => _StressScreenState();
}

class _StressScreenState extends State<StressScreen> {
  late String? _scenario = widget.scenarioId;
  String? _selected;
  String? _error;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Stress testing')),
      body: Loader<_Data>(
        load: () async {
          final (scenarios, history) = await both(
            repo.scenarios(widget.analysisId),
            repo.stressTests(widget.analysisId),
          );
          return (scenarios: scenarios, history: history);
        },
        builder: (context, data, _) {
          final runnable = [
            for (final s in data.scenarios)
              if (s.canStressTest) s,
          ];
          final scenario = runnable.any((s) => s.id == _scenario)
              ? _scenario
              : runnable.firstOrNull?.id;
          final selected = data.history.any((t) => t.id == _selected)
              ? _selected
              : data.history.firstOrNull?.id;
          return [
            Section(
              title: 'Run a stress test',
              subtitle: 'The twin runs twice with the same inputs, so the difference is the scenario.',
              children: [
                if (runnable.isEmpty) ...[
                  const Text('No usable scenario yet.'),
                  const SizedBox(height: 8),
                  FilledButton(
                    onPressed: () => push(
                      context,
                      ScenarioScreen(analysisId: widget.analysisId),
                    ),
                    child: const Text('Create a scenario'),
                  ),
                ] else ...[
                  DropdownButtonFormField<String>(
                    key: ValueKey(scenario),
                    initialValue: scenario,
                    isExpanded: true,
                    decoration: const InputDecoration(labelText: 'Scenario'),
                    items: [
                      for (final s in runnable)
                        DropdownMenuItem(
                          value: s.id,
                          child: Text(s.title, overflow: TextOverflow.ellipsis),
                        ),
                    ],
                    onChanged: (v) => setState(() => _scenario = v),
                  ),
                  const SizedBox(height: 12),
                  BusyButton(
                    label: 'Run stress test',
                    onPressed: () async {
                      setState(() => _error = null);
                      final result = await repo.runStressTest(
                        widget.analysisId,
                        scenario!,
                      );
                      if (mounted) setState(() => _selected = result.id);
                    },
                    onError: (e) => setState(() => _error = describeError(e)),
                  ),
                ],
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Notice(tone: NoticeTone.error, text: _error!),
                  ),
              ],
            ),
            if (data.history.isEmpty)
              const MessageView(
                icon: Icons.show_chart,
                title: 'No stress tests yet',
                message:
                    'Run one for the month-by-month comparison. A scenario sent with the '
                    'assessment itself is summarised in its Report.',
              )
            else ...[
              if (data.history.length > 1)
                DropdownButtonFormField<String>(
                  key: ValueKey('shown-$selected'),
                  initialValue: selected,
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Result shown'),
                  items: [
                    for (final t in data.history)
                      DropdownMenuItem(
                        value: t.id,
                        child: Text(
                          '${t.scenarioName} · ${fmtMoment(t.createdAt)}',
                          overflow: TextOverflow.ellipsis,
                        ),
                      ),
                  ],
                  onChanged: (v) => setState(() => _selected = v),
                ),
              _Result(key: ValueKey(selected), stressTestId: selected!),
            ],
          ];
        },
      ),
    );
  }
}

class _Result extends StatefulWidget {
  const _Result({super.key, required this.stressTestId});

  final String stressTestId;

  @override
  State<_Result> createState() => _ResultState();
}

class _ResultState extends State<_Result> {
  Future<StressTest>? _test;

  @override
  Widget build(BuildContext context) {
    _test ??= AppScope.of(context).repo.stressTest(widget.stressTestId);
    return FutureBuilder<StressTest>(
      future: _test,
      builder: (context, snapshot) {
        if (snapshot.hasError) return ErrorView(error: snapshot.error!);
        final test = snapshot.data;
        if (test == null) {
          return const LoadingView(label: 'Loading stress test');
        }
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 12,
          children: _sections(context, test),
        );
      },
    );
  }

  List<Widget> _sections(BuildContext context, StressTest test) {
    final breached = test.breaches.where((b) => b.status == 'breached').length;
    final primary = context.colors.primary;
    final stressed = context.tones.high;
    List<double?> pick(
      List<TrajectoryPoint> points,
      double? Function(TrajectoryPoint) get,
    ) => [for (final p in points) get(p)];
    return [
      Section(
        title: label(test.scenarioName),
        subtitle:
            '${test.horizon ?? missing} months · run ${fmtMoment(test.createdAt)}',
        trailing: Tag(
          breached == 0 ? 'No breaches' : '$breached breach(es)',
          color: breached == 0 ? context.tones.low : context.tones.critical,
        ),
        children: [
          for (final b in test.breaches)
            FigureRow(
              ruleLabel(b.rule),
              switch (b.status) {
                'breached' => 'Breached',
                'not_breached' => 'Not breached',
                _ => 'Cannot be evaluated',
              },
              note: [
                if (b.threshold != null)
                  'limit ${fmtIndicator(b.threshold, b.metric)}',
                if (b.observed != null)
                  'observed ${fmtIndicator(b.observed, b.metric)}',
                if (b.periods > 0) '${b.periods} month(s)',
                if (b.status == 'unevaluable' &&
                    (b.reason?.isNotEmpty ?? false))
                  b.reason!,
              ].join(' · '),
            ),
        ],
      ),
      Section(
        title: 'Cash',
        children: [
          const Notice(
            tone: NoticeTone.warn,
            text:
                'Falling sales release working capital in this simulation, so stressed cash can '
                'be higher than baseline cash. That does not mean the stress helps.',
          ),
          const SizedBox(height: 8),
          LineChart(
            axisTitle: 'Simulated cash by month',
            labels: [for (final p in test.baseline) p.periodEnd],
            series: [
              (
                name: 'Baseline',
                color: primary,
                values: pick(test.baseline, (p) => p.cash),
                dashed: false,
              ),
              (
                name: 'Stressed',
                color: stressed,
                values: pick(test.stressed, (p) => p.cash),
                dashed: true,
              ),
            ],
          ),
        ],
      ),
      Section(
        title: 'EBITDA',
        children: [
          LineChart(
            axisTitle: 'Simulated EBITDA by month',
            labels: [for (final p in test.baseline) p.periodEnd],
            series: [
              (
                name: 'Baseline',
                color: primary,
                values: pick(test.baseline, (p) => p.ebitda),
                dashed: false,
              ),
              (
                name: 'Stressed',
                color: stressed,
                values: pick(test.stressed, (p) => p.ebitda),
                dashed: true,
              ),
            ],
          ),
        ],
      ),
      Section(
        title: 'Indicators: baseline to stressed',
        children: [
          for (final k in test.kpis)
            FigureRow(
              '${indicatorLabel(k.metric)}${unitLabel(k.unit).isEmpty ? '' : ' (${unitLabel(k.unit)})'}',
              '${fmtIndicator(k.baseline, k.metric)} → ${fmtIndicator(k.stressed, k.metric)}',
              note: [
                label(k.scope),
                // 999 months of runway is a marker, so no change is computed from it.
                if (!(k.metric == 'runway' &&
                        (k.baseline == 999 || k.stressed == 999)) &&
                    k.deltaFraction != null)
                  'change ${fmtFraction(k.deltaFraction)}',
              ].join(' · '),
            ),
        ],
      ),
      if (test.bridge.isNotEmpty)
        Section(
          title: 'EBITDA bridge',
          subtitle: 'Change in EBITDA by driver',
          children: [
            BarList(
              digits: 0,
              bars: [
                for (final w in test.bridge)
                  (
                    name: label(w.component),
                    value: w.delta,
                    color: (w.delta ?? 0) < 0
                        ? context.tones.critical
                        : context.tones.low,
                    note: null,
                  ),
              ],
            ),
            Text(
              'Interaction residual ${fmtNumber(test.residual)}',
              style: context.type.bodySmall,
            ),
          ],
        ),
      const Notice(
        text:
            'Revenue shocks compound every month. Risk-dimension scores under stress are not '
            'produced by the backend, so none are shown.',
      ),
      for (final note in test.notes) Text(note, style: context.type.bodySmall),
      Text(
        'Result ${test.resultHash.length > 12 ? test.resultHash.substring(0, 12) : test.resultHash}',
        style: context.type.bodySmall,
      ),
    ];
  }
}
