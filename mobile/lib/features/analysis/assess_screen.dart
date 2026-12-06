import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../simulation/scenario_screen.dart';
import 'results_screen.dart';

/// Options for a new assessment.
class AssessScreen extends StatefulWidget {
  const AssessScreen({
    super.key,
    required this.companyId,
    required this.companyName,
  });

  final String companyId, companyName;

  @override
  State<AssessScreen> createState() => _AssessScreenState();
}

class _AssessScreenState extends State<AssessScreen> {
  bool _anomalies = false;
  String _preset = '';
  String? _error;
  Future<List<Preset>>? _presets;

  Future<void> _start() async {
    setState(() => _error = null);
    final repo = AppScope.of(context).repo;
    final navigator = Navigator.of(context);
    final id = await repo.startAnalysis(widget.companyId, {
      'include_ml': _anomalies,
      'scenario': _preset.isEmpty
          ? {'mode': 'none'}
          : {'mode': 'preset', 'preset_id': _preset},
    });
    await navigator.pushReplacement(
      MaterialPageRoute(
        builder: (_) =>
            RunScreen(analysisId: id, companyName: widget.companyName),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    _presets ??= AppScope.of(context).repo.presets();
    return Scaffold(
      appBar: AppBar(title: const Text('Risk assessment')),
      body: PageBody(
        children: [
          Text(widget.companyName, style: context.type.headlineSmall),
          const Section(
            title: 'Deterministic risk engine',
            subtitle: 'Always runs',
            children: [
              Text(
                'Scores seven risk dimensions and a composite from your stored figures using fixed '
                'formulas and bands. The same data gives the same result.',
              ),
            ],
          ),
          Section(
            children: [
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                value: _anomalies,
                onChanged: (v) => setState(() => _anomalies = v),
                title: Text(
                  'Anomaly detection',
                  style: context.type.titleSmall,
                ),
                subtitle: const Text(
                  'Isolation Forest, experimental. Reported separately; it does not change any score.',
                ),
              ),
            ],
          ),
          Section(
            title: 'Scenario',
            subtitle: 'Optional. A scenario run also produces a stress test and a report.',
            children: [
              FutureBuilder<List<Preset>>(
                future: _presets,
                builder: (context, snapshot) {
                  if (snapshot.hasError) {
                    return Notice(
                      tone: NoticeTone.warn,
                      text:
                          'Presets could not be loaded: ${describeError(snapshot.error!)}',
                    );
                  }
                  final presets = snapshot.data;
                  if (presets == null) return const LinearProgressIndicator();
                  final chosen = presets
                      .where((p) => p.id == _preset)
                      .firstOrNull;
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    spacing: 8,
                    children: [
                      DropdownButtonFormField<String>(
                        initialValue: _preset,
                        isExpanded: true,
                        decoration: const InputDecoration(
                          labelText: 'Scenario preset',
                        ),
                        items: [
                          const DropdownMenuItem(
                            value: '',
                            child: Text('No scenario'),
                          ),
                          for (final p in presets)
                            DropdownMenuItem(
                              value: p.id,
                              child: Text(label(p.name)),
                            ),
                        ],
                        onChanged: (v) => setState(() => _preset = v ?? ''),
                      ),
                      if (chosen != null)
                        Text(chosen.description, style: context.type.bodySmall),
                    ],
                  );
                },
              ),
            ],
          ),
          if (_error != null) Notice(tone: NoticeTone.error, text: _error!),
          BusyButton(
            label: 'Run assessment',
            onPressed: _start,
            onError: (e) => setState(() => _error = describeError(e)),
          ),
        ],
      ),
    );
  }
}

typedef _Step = ({String node, String state});

/// Progress of a running assessment: the server's own events, never an invented percentage.
class RunScreen extends StatefulWidget {
  const RunScreen({
    super.key,
    required this.analysisId,
    required this.companyName,
  });

  final String analysisId, companyName;

  @override
  State<RunScreen> createState() => _RunScreenState();
}

class _RunScreenState extends State<RunScreen> with WidgetsBindingObserver {
  static const _interval = Duration(seconds: 2);

  final List<_Step> _steps = [];
  Timer? _timer;
  int _after = -1;
  int _failures = 0;
  bool _polling = false;
  bool _foreground = true;
  Analysis? _analysis;
  Object? _error;
  Repository? _repo;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_repo == null) {
      _repo = AppScope.of(context).repo;
      _poll();
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (_foreground) {
      _poll();
    } else {
      _timer?.cancel();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    super.dispose();
  }

  bool get _finished => _analysis != null && !_analysis!.isActive;

  Future<void> _poll() async {
    _timer?.cancel();
    if (_polling || !mounted || _finished) return;
    _polling = true;
    var more = true;
    try {
      final page = await _repo!.progress(widget.analysisId, _after);
      _apply(page.events);
      _after = page.lastSeq ?? _after;
      // A run paused for scenario confirmation stays "running"; the status says what it waits for.
      final analysis = await _repo!.analysis(widget.analysisId);
      _failures = 0;
      _error = null;
      _analysis = analysis;
      if (!analysis.isActive) {
        more = false;
        _repo!.analysisFinished();
      } else if (analysis.pendingScenarioId != null) {
        more = false;
      }
    } catch (error) {
      _error = error;
      _failures++;
    } finally {
      _polling = false;
    }
    if (!mounted) return;
    setState(() {});
    if (more && _foreground) {
      _timer = Timer(_interval * (1 + _failures.clamp(0, 5)), _poll);
    }
  }

  void _apply(List<Json> events) {
    for (final event in events) {
      final node = '${event['node'] ?? ''}';
      switch (event['type']) {
        case 'node_started':
          _steps.add((node: node, state: 'running'));
        case 'node_completed' || 'node_interrupted':
          final i = _steps.lastIndexWhere(
            (s) => s.node == node && s.state == 'running',
          );
          if (i >= 0) {
            _steps[i] = (
              node: node,
              state: event['type'] == 'node_interrupted'
                  ? 'paused'
                  : (event['status'] == 'error' ? 'error' : 'done'),
            );
          }
      }
    }
  }

  void _openResults() => Navigator.of(context).pushReplacement(
    MaterialPageRoute(
      builder: (_) => ResultsScreen(
        analysisId: widget.analysisId,
        companyName: widget.companyName,
      ),
    ),
  );

  @override
  Widget build(BuildContext context) {
    final analysis = _analysis;
    final pending = analysis?.pendingScenarioId;
    return Scaffold(
      appBar: AppBar(title: const Text('Assessment progress')),
      body: PageBody(
        children: [
          Text(widget.companyName, style: context.type.headlineSmall),
          if (analysis != null)
            Align(
              alignment: Alignment.centerLeft,
              child: StatusTag(analysis.status),
            ),
          if (!_finished && pending == null) const LinearProgressIndicator(),
          if (_error != null)
            Notice(
              tone: NoticeTone.warn,
              text:
                  'Progress could not be read: ${describeError(_error!)} Trying again. The '
                  'assessment keeps running on the server.',
            ),
          if (pending != null && !_finished)
            PendingScenario(
              analysisId: widget.analysisId,
              scenarioId: pending,
              onDecided: () {
                setState(() => _analysis = null);
                _poll();
              },
            ),
          Section(
            title: 'Steps reported by the server',
            children: [
              if (_steps.isEmpty)
                Text(
                  'Waiting for the first step.',
                  style: context.type.bodySmall,
                ),
              for (final step in _steps)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    children: [
                      Icon(
                        switch (step.state) {
                          'done' => Icons.check_circle,
                          'error' => Icons.error,
                          'paused' => Icons.pause_circle,
                          _ => Icons.timelapse,
                        },
                        size: 18,
                        color: switch (step.state) {
                          'done' => context.tones.low,
                          'error' => context.tones.critical,
                          _ => context.colors.primary,
                        },
                      ),
                      const SizedBox(width: 10),
                      Expanded(child: Text(nodeLabel(step.node))),
                      Text(label(step.state), style: context.type.bodySmall),
                    ],
                  ),
                ),
            ],
          ),
          if (analysis?.status == 'failed')
            Notice(
              tone: NoticeTone.error,
              title: 'The assessment failed',
              text:
                  '${analysis!.error?['message'] ?? 'No reason was recorded.'}',
            ),
          if (analysis?.status == 'cancelled')
            const Notice(text: 'The assessment was cancelled.'),
          if (analysis?.hasResults ?? false)
            FilledButton(
              onPressed: _openResults,
              child: const Text('View results'),
            ),
        ],
      ),
    );
  }
}
