import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/charts.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';

String _directionText(Object? direction) => switch (direction) {
  'pushes_anomalous' => 'Pushes towards anomalous',
  'pushes_normal' => 'Pushes towards normal',
  _ => 'Direction not available',
};

/// Isolation Forest output. It flags unusual periods; it is not a risk or default score.
class AnomalyScreen extends StatelessWidget {
  const AnomalyScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Anomaly detection')),
      body: Loader<({Anomalies anomalies, List<ExplanationLayer> layers})>(
        load: () async {
          final (anomalies, layers) = await both(
            repo.anomalies(analysisId),
            repo.explanations(analysisId),
          );
          return (anomalies: anomalies, layers: layers);
        },
        builder: (context, data, _) {
          final a = data.anomalies;
          const about = Notice(
            title: 'Isolation Forest (experimental)',
            text:
                'An unusual period is not the same as financial distress, and a driver is not a '
                'cause. No risk score is changed by this model.',
          );
          if (!a.enabled) {
            return [
              about,
              MessageView(
                icon: Icons.do_not_disturb_alt,
                title: switch (a.status) {
                  'failed' => 'Anomaly detection failed',
                  'skipped' => 'Anomaly detection was skipped',
                  _ => 'Not requested for this assessment',
                },
                message: a.reason ?? 'Run a new assessment with anomaly detection switched on to see it.',
              ),
            ];
          }
          final shap = data.layers.where((l) => l.layer == 'shap').firstOrNull;
          final drivers = {
            for (final item in asMaps(shap?.payload['anomalies']))
              '${item['period']}': asMaps(item['drivers']),
          };
          return [
            about,
            if (a.items.isEmpty)
              const MessageView(
                icon: Icons.check_circle_outline,
                title: 'No periods were flagged',
                message: 'This does not show that the company has no risk.',
              )
            else
              Section(
                title: '${a.items.length} period(s) flagged',
                subtitle: 'Anomaly score (model output). Not on the 0 to 100 risk scale.',
                children: [
                  BarList(
                    digits: 3,
                    bars: [
                      for (final item in a.items)
                        (
                          name: fmtDay(item.period),
                          value: item.score,
                          color: chartViolet,
                          note: null,
                        ),
                    ],
                  ),
                ],
              ),
            for (final item in a.items)
              Section(
                title: fmtDay(item.period),
                subtitle:
                    'Anomaly score ${item.score?.toStringAsFixed(3) ?? missing}',
                children: [
                  Text('Main drivers', style: context.type.labelLarge),
                  if ((drivers[item.period] ?? item.topDrivers).isEmpty)
                    const Text('Explanation unavailable for this period.'),
                  for (final d in drivers[item.period] ?? item.topDrivers)
                    FigureRow(
                      label('${d['feature']}'),
                      fmtNumber(asDouble(d['attribution']), 4),
                      note: _directionText(d['direction']),
                    ),
                ],
              ),
            if (a.unscored > 0)
              Text(
                '${a.unscored} period(s) were not scored by the model (missing history or a ratio).',
                style: context.type.bodySmall,
              ),
            for (final caveat in shap?.caveats ?? const <String>[])
              Text(caveat, style: context.type.bodySmall),
          ];
        },
      ),
    );
  }
}
