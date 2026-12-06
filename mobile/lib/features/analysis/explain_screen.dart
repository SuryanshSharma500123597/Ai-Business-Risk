import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/charts.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';

const _provenance = {
  'observed': 'Observed',
  'partly_assumed': 'Partly assumed',
  'assumption': 'Assumption',
  'unknown': 'Provenance not recorded',
};

class ExplainScreen extends StatelessWidget {
  const ExplainScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: 3,
    child: Scaffold(
      appBar: AppBar(
        title: const Text('Explanation'),
        bottom: const TabBar(
          tabs: [
            Tab(text: 'In words'),
            Tab(text: 'Findings'),
            Tab(text: 'Drivers'),
          ],
        ),
      ),
      body: TabBarView(
        children: [
          _Words(analysisId: analysisId),
          _Findings(analysisId: analysisId),
          _Drivers(analysisId: analysisId),
        ],
      ),
    ),
  );
}

/// Asked for only by tapping the button: it may call the language model configured on the server.
class _Words extends StatefulWidget {
  const _Words({required this.analysisId});

  final String analysisId;

  @override
  State<_Words> createState() => _WordsState();
}

class _WordsState extends State<_Words> with AutomaticKeepAliveClientMixin {
  AiExplanation? _data;
  String? _error;

  @override
  bool get wantKeepAlive => true;

  Future<void> _explain() async {
    setState(() => _error = null);
    final result = await AppScope.of(context).repo
        .aiExplanation(widget.analysisId);
    if (mounted) setState(() => _data = result);
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final data = _data;
    final perItem = data != null && data.items.isNotEmpty;
    return PageBody(
      children: [
        Text(
          'A plain-language explanation of figures already calculated. If the server has an AI '
          'service configured, those figures are sent to it. It cannot change any score.',
          style: context.type.bodySmall,
        ),
        BusyButton(
          label: data == null ? 'Explain these results' : 'Explain again',
          onPressed: _explain,
          onError: (e) => setState(() => _error = describeError(e)),
        ),
        if (_error != null) Notice(tone: NoticeTone.error, text: _error!),
        if (data != null) ...[
          Align(
            alignment: Alignment.centerLeft,
            child: Tag(
              data.source == 'ai'
                  ? 'Includes AI interpretation'
                  : 'Written by the application',
              color: context.colors.primary,
            ),
          ),
          if (data.fallbackReason != null)
            Notice(
              tone: NoticeTone.warn,
              text: 'No AI text: ${data.fallbackReason}.',
            ),
          Section(
            title: 'Observed facts',
            children: [for (final fact in data.facts) Text('• $fact')],
          ),
          for (final s in data.sections)
            if (!perItem || (s.key != 'implications' && s.key != 'investigate'))
              Section(title: s.title, children: [Text(s.body)]),
          for (final item in data.items)
            Section(
              title: '${item['name']}',
              subtitle: '${item['dimension']} · ${item['evidence']}',
              children: [
                Wrap(
                  spacing: 6,
                  runSpacing: 4,
                  children: [
                    Tag(
                      _provenance[item['basis']] ?? 'Provenance not recorded',
                    ),
                    Tag(
                      item['written_by'] == 'ai'
                          ? 'AI interpretation'
                          : 'Application text',
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                if (item['reading_note'] != null)
                  Text('${item['reading_note']}'),
                Text('Possible implication: ${item['implication']}'),
                const SizedBox(height: 4),
                Text('To investigate: ${item['investigate']}'),
              ],
            ),
          if (data.omittedItems > 0)
            Text(
              '${data.omittedItems} more High or Critical indicators are not listed.',
            ),
          if (data.unavailable.isNotEmpty)
            Section(
              title: 'Unavailable evidence',
              subtitle: 'Unknown is not the same as low risk',
              children: [for (final u in data.unavailable) Text('• $u')],
            ),
          Text(data.disclaimer, style: context.type.bodySmall),
        ],
      ],
    );
  }
}

class _Findings extends StatelessWidget {
  const _Findings({required this.analysisId});

  final String analysisId;

  static const _agents = {
    'financial': 'Financial risk agent',
    'market': 'Market risk agent',
    'operational': 'Operational risk agent',
    'macro': 'Macroeconomic risk agent',
  };

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Loader<List<Finding>>(
      load: () => repo.findings(analysisId),
      builder: (context, findings, _) {
        if (findings.isEmpty) {
          return const [
            MessageView(
              icon: Icons.groups_outlined,
              title: 'No specialist findings recorded',
            ),
          ];
        }
        return [
          for (final f in findings)
            Section(
              title: _agents[f.agent] ?? label(f.agent),
              trailing: f.severity == null ? null : SeverityChip(f.severity),
              subtitle:
                  switch (f.dataStatus) {
                    'analysed' => 'Analysed',
                    'unavailable' => 'Data unavailable',
                    _ => 'Not recorded',
                  } +
                  (f.coverage == null
                      ? ''
                      : ' · data coverage ${fmtFraction(f.coverage, 0)}'),
              children: [
                Text(f.summary),
                if (f.commentary != null)
                  Text('AI commentary (interpretation): ${f.commentary}'),
                if (f.commentaryNote != null)
                  Text(
                    'AI commentary not included: ${f.commentaryNote}',
                    style: context.type.bodySmall,
                  ),
                if (f.evidence.isNotEmpty)
                  ExpansionTile(
                    tilePadding: EdgeInsets.zero,
                    shape: const Border(),
                    title: Text('Evidence (${f.evidence.length})'),
                    children: [
                      for (final e in f.evidence)
                        FigureRow(
                          '${e['name']}',
                          fmtWithUnit(
                            asDouble(e['value']),
                            asString(e['unit']),
                          ),
                          note:
                              'Risk score ${fmtScore(asDouble(e['score']))} · '
                              '${_provenance[e['basis']] ?? 'Provenance not recorded'}',
                        ),
                    ],
                  ),
                if (f.unavailable.isNotEmpty)
                  ExpansionTile(
                    tilePadding: EdgeInsets.zero,
                    shape: const Border(),
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    title: Text('Not available (${f.unavailable.length})'),
                    children: [
                      for (final u in f.unavailable)
                        Text('• ${u['name']}: ${u['reason']}'),
                    ],
                  ),
              ],
            ),
        ];
      },
    );
  }
}

/// The deterministic contribution of each dimension: exact arithmetic on the stored scores.
class _Drivers extends StatelessWidget {
  const _Drivers({required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Loader<List<ExplanationLayer>>(
      load: () => repo.explanations(analysisId),
      builder: (context, layers, _) {
        final layer = layers
            .where((l) => l.layer == 'deterministic')
            .firstOrNull;
        if (layer == null || layer.payload['status'] != 'available') {
          return [
            MessageView(
              icon: Icons.help_outline,
              title: 'Contributions not available',
              message: asString(layer?.payload['reason']),
            ),
          ];
        }
        return [
          Section(
            title: 'Contribution to the composite',
            subtitle:
                'Points each dimension adds. Arithmetic on the stored scores.',
            children: [
              BarList(
                bars: [
                  for (final d in asMaps(layer.payload['dimensions']))
                    (
                      name: label('${d['dimension']}'),
                      value: asDouble(d['contribution']),
                      color: context.colors.primary,
                      note:
                          'Score ${fmtScore(asDouble(d['score']))} · '
                          '${fmtFraction(asDouble(d['share_of_composite']))} of the composite',
                    ),
                ],
              ),
            ],
          ),
          for (final caveat in layer.caveats)
            Text(caveat, style: context.type.bodySmall),
          const Notice(
            text:
                'Anomaly-model drivers are on the Anomaly detection screen. They explain that '
                'model, not the composite score.',
          ),
        ];
      },
    );
  }
}
