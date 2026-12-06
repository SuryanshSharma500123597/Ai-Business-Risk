import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/charts.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../simulation/scenario_screen.dart';
import '../simulation/stress_screen.dart';
import '../simulation/twin_screen.dart';
import 'anomaly_screen.dart';
import 'assess_screen.dart';
import 'explain_screen.dart';
import 'ml_screen.dart';
import 'report_screen.dart';

typedef MetricMeta = ({String name, String? unit});
typedef _Data = ({
  Analysis analysis,
  Risks? risks,
  Map<String, MetricMeta> meta,
  List<Mitigation> mitigations,
  String? frequency,
});

/// Metric names and units by formula id, from the deterministic explanation layer.
Map<String, MetricMeta> metricMeta(List<ExplanationLayer> layers) {
  final deterministic = layers
      .where((l) => l.layer == 'deterministic')
      .firstOrNull;
  return {
    for (final dimension in asMaps(deterministic?.payload['dimensions']))
      for (final m in asMaps(dimension['metrics']))
        '${m['formula_id']}': (
          name: asString(m['name']) ?? '${m['formula_id']}',
          unit: asString(m['unit']),
        ),
  };
}

Future<_Data> _load(Repository repo, String id) async {
  final analysis = await repo.analysis(id);
  if (!analysis.hasResults) {
    return (
      analysis: analysis,
      risks: null,
      meta: <String, MetricMeta>{},
      mitigations: <Mitigation>[],
      frequency: null,
    );
  }
  final ((risks, layers), (mitigations, company)) = await both(
    both(repo.risks(id), repo.explanations(id)),
    both(repo.mitigations(id), repo.company(analysis.companyId)),
  );
  final periods = company.periods;
  return (
    analysis: analysis,
    risks: risks,
    meta: metricMeta(layers),
    mitigations: mitigations,
    frequency: periods.isEmpty ? null : periods.last.frequency,
  );
}

/// The caveat about how monthly or quarterly data was treated by this run's engine version.
Widget? periodNotice(String? frequency, String? registryVersion) {
  final word = const {'monthly': 'month', 'quarterly': 'quarter'}[frequency];
  if (word == null) return null;
  if (registryVersion != null && !registryVersion.startsWith('1.')) {
    return Notice(
      text:
          '${label(frequency!)} data: indicators that use revenue, cost or earnings are '
          'calculated over the latest twelve months; balances are the latest figures. Anomaly '
          'drivers still describe single ${word}s.',
    );
  }
  return Notice(
    tone: NoticeTone.warn,
    title: 'Known limitation for ${frequency!} data',
    text:
        'This run used an earlier engine version. Some indicators use a single $word of revenue, '
        'cost or earnings without annualising it, so several scores and the composite can differ '
        'materially from an annual basis.',
  );
}

class ResultsScreen extends StatelessWidget {
  const ResultsScreen({
    super.key,
    required this.analysisId,
    required this.companyName,
  });

  final String analysisId, companyName;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Risk results')),
      body: Loader<_Data>(
        load: () => _load(repo, analysisId),
        builder: (context, data, reload) {
          final analysis = data.analysis;
          final risks = data.risks;
          if (risks == null) {
            return [
              MessageView(
                icon: analysis.status == 'failed'
                    ? Icons.error_outline
                    : Icons.hourglass_empty,
                title: 'No results: ${label(analysis.status).toLowerCase()}',
                message: analysis.error?['message']?.toString(),
                action: analysis.isActive
                    ? FilledButton(
                        onPressed: () => push(
                          context,
                          RunScreen(
                            analysisId: analysisId,
                            companyName: companyName,
                          ),
                        ),
                        child: const Text('Show progress'),
                      )
                    : null,
              ),
            ];
          }
          final period = periodNotice(data.frequency, analysis.registryVersion);
          return [
            if (analysis.status == 'needs_review')
              const Notice(
                tone: NoticeTone.warn,
                title: 'Flagged for review',
                text: 'Check this result before relying on it.',
              ),
            Section(
              title: companyName,
              subtitle:
                  'Deterministic risk engine · ${fmtMoment(analysis.startedAt)}',
              children: [
                RiskGauge(
                  score: risks.score,
                  severity: risks.severity,
                  range: risks.range,
                ),
                const SizedBox(height: 8),
                Text(
                  'Composite score, 0 to 100. Higher means more risk. Bands are engineering '
                  'thresholds, not statistically calibrated.',
                  textAlign: TextAlign.center,
                  style: context.type.bodySmall,
                ),
              ],
            ),
            if (risks.gaps.isNotEmpty) _Gaps(risks.gaps, risks.range),
            ?period,
            if (!risks.detailAvailable)
              const Notice(
                tone: NoticeTone.warn,
                text:
                    'Metric detail was not stored for this run, so values and risk factors are '
                    'unknown (not absent).',
              ),
            _Outputs(analysisId: analysisId, companyName: companyName),
            Section(
              title: 'Risk dimensions',
              subtitle: 'Highest first. Touch one for its indicators.',
              children: [
                for (final d in risks.dimensions)
                  ScoreRow(
                    name: label(d.name),
                    score: d.score,
                    severity: d.severity,
                    range: d.range,
                    note:
                        'Adds ${fmtScore(risks.contributions[d.name])} points to the composite',
                    onTap: () => _showMetrics(context, d, data.meta),
                  ),
                if (risks.notScored.isNotEmpty)
                  Text(
                    'Not scored for lack of data: ${risks.notScored.map(label).join(', ')}. The other '
                    'weights are re-scaled.',
                    style: context.type.bodySmall,
                  ),
              ],
            ),
            if (risks.factors.isNotEmpty)
              Section(
                title: 'Top risk factors',
                children: [
                  for (final f in risks.factors.take(6))
                    ExpansionTile(
                      tilePadding: EdgeInsets.zero,
                      shape: const Border(),
                      expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                      title: Text(f.factor, style: context.type.titleSmall),
                      subtitle: Text(
                        '${label(f.dimension)} · ${fmtWithUnit(f.value, data.meta[f.formulaId]?.unit)}',
                        style: context.type.bodySmall,
                      ),
                      trailing: Text(
                        '${fmtScore(f.score)}\n${label(f.severity ?? '')}',
                        textAlign: TextAlign.right,
                        style: context.type.bodySmall?.copyWith(
                          color: context.tones.severity(f.severity),
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      children: [
                        Padding(
                          padding: const EdgeInsets.only(bottom: 8),
                          child: Text(
                            f.explanation ??
                                'No explanation is stored for this indicator.',
                          ),
                        ),
                      ],
                    ),
                ],
              ),
            if (risks.sensitivity.isNotEmpty)
              Section(
                children: [
                  ExpansionTile(
                    tilePadding: EdgeInsets.zero,
                    shape: const Border(),
                    title: Text(
                      'Weight sensitivity',
                      style: context.type.titleMedium,
                    ),
                    subtitle: Text(
                      'Composite when one weight is moved by 20%'
                      '${risks.scoreRange == null ? '' : '; range ${fmtNumber(risks.scoreRange)} points'}',
                      style: context.type.bodySmall,
                    ),
                    children: [
                      for (final w in risks.sensitivity)
                        FigureRow(
                          label('${w['dimension']}'),
                          '${fmtScore(asDouble(w['minus20']))} to ${fmtScore(asDouble(w['plus20']))}',
                        ),
                    ],
                  ),
                ],
              ),
            Section(
              title: 'Mitigation candidates',
              children: [
                if (data.mitigations.isEmpty)
                  Text(
                    'None. Mitigations are matched to stress-test breaches, so a run without a '
                    'scenario has none.',
                    style: context.type.bodySmall,
                  ),
                for (final m in data.mitigations)
                  ExpansionTile(
                    tilePadding: EdgeInsets.zero,
                    shape: const Border(),
                    expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
                    title: Text(m.action, style: context.type.titleSmall),
                    subtitle: Text(
                      'Addresses: ${m.riskAddressed}',
                      style: context.type.bodySmall,
                    ),
                    children: [
                      Text(m.expectedEffect),
                      if (m.assumptions.isNotEmpty)
                        Text('Assumptions: ${m.assumptions.join('; ')}'),
                      if (m.tradeOffs.isNotEmpty)
                        Text('Trade-offs: ${m.tradeOffs.join('; ')}'),
                      Text(
                        'Confidence ${fmtFraction(m.confidence, 0)}. '
                        '${m.verified ? 'Numbers verified.' : 'Numbers unverified.'} '
                        'Library suggestion, not financial advice.',
                        style: context.type.bodySmall,
                      ),
                    ],
                  ),
              ],
            ),
            Text(
              'Engine ${analysis.engineVersion ?? 'not recorded'} · weights '
              '${risks.weightsVersion ?? 'not recorded'}\nDecision support, not financial advice.',
              textAlign: TextAlign.center,
              style: context.type.bodySmall,
            ),
          ];
        },
      ),
    );
  }

  void _showMetrics(
    BuildContext context,
    Dimension d,
    Map<String, MetricMeta> meta,
  ) => showModalBottomSheet<void>(
    context: context,
    showDragHandle: true,
    isScrollControlled: true,
    useSafeArea: true,
    builder: (context) => ListView(
      shrinkWrap: true,
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
      children: [
        Text('${label(d.name)} indicators', style: context.type.titleMedium),
        if (d.metrics.isEmpty) const Text('No indicator detail is stored.'),
        for (final m in d.metrics)
          FigureRow(
            meta[m.formulaId]?.name ?? m.formulaId,
            fmtWithUnit(m.value, meta[m.formulaId]?.unit),
            note: 'Risk score ${fmtScore(m.score)}',
          ),
      ],
    ),
  );
}

String _categoryNote(PossibleRange range) => range.determined
    ? 'Every value in the range is ${range.lowCategory}.'
    : 'The range runs from ${range.lowCategory} to ${range.highCategory}, so no category is '
          'assigned.';

class _Gaps extends StatelessWidget {
  const _Gaps(this.gaps, this.range);

  final List<CoverageGap> gaps;
  final PossibleRange? range;

  @override
  Widget build(BuildContext context) {
    final count = gaps.fold(0, (sum, g) => sum + g.missing.length);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Notice(
          tone: NoticeTone.warn,
          title: 'Incomplete data: $count indicator(s) not calculated',
          text: [
            'The scores rest on the remaining indicators. Missing information is not evidence of '
                'low risk, and these scores should not be compared with complete data.',
            if (rangeText(range) case final text?)
              '$text, if each indicator left out had any score from 0 to 100. '
                  '${_categoryNote(range!)}',
          ].join('\n'),
        ),
        ExpansionTile(
          shape: const Border(),
          tilePadding: EdgeInsets.zero,
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          title: Text(
            'Which indicators are missing',
            style: context.type.titleSmall,
          ),
          children: [
            for (final g in gaps)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  '${label(g.dimension)} (${g.scored ?? '?'} of ${g.total ?? '?'} scored): '
                  '${g.missing.map((m) => m.name).join(', ')}',
                ),
              ),
          ],
        ),
      ],
    );
  }
}

/// The three analytical outputs are separate and never combined into one score.
class _Outputs extends StatelessWidget {
  const _Outputs({required this.analysisId, required this.companyName});

  final String analysisId, companyName;

  @override
  Widget build(BuildContext context) {
    Widget row(IconData icon, String title, String subtitle, Widget screen) =>
        LinkRow(
          icon: icon,
          title: title,
          subtitle: subtitle,
          onTap: () => push(context, screen),
        );
    return Section(
      title: 'More from this assessment',
      subtitle: 'The risk score, anomaly detection and supervised ML are separate outputs.',
      children: [
        row(
          Icons.troubleshoot,
          'Anomaly detection',
          'Isolation Forest, experimental',
          AnomalyScreen(analysisId: analysisId),
        ),
        row(
          Icons.model_training,
          'Bankruptcy filing models',
          'Supervised ML, experimental',
          MlScreen(analysisId: analysisId),
        ),
        row(
          Icons.description_outlined,
          'Explanation and findings',
          'What drives the scores',
          ExplainScreen(analysisId: analysisId),
        ),
        const Divider(),
        row(
          Icons.account_tree_outlined,
          'Digital twin',
          'Simulated baseline and what-if changes',
          TwinScreen(analysisId: analysisId),
        ),
        row(
          Icons.tune,
          'Scenario simulation',
          'Define shocks to test',
          ScenarioScreen(analysisId: analysisId),
        ),
        row(
          Icons.show_chart,
          'Stress testing',
          'Baseline against a scenario',
          StressScreen(analysisId: analysisId),
        ),
        row(
          Icons.summarize_outlined,
          'Report',
          'Produced for scenario runs',
          ReportScreen(analysisId: analysisId),
        ),
      ],
    );
  }
}
