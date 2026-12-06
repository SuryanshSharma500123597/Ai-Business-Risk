import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';

/// Experimental supervised bankruptcy-filing models (docs/ml-engine/supervised-integration.md).
/// A separate output: no risk colour or severity word is used, the models are never combined, and
/// nothing is shown that the server did not send.
class MlScreen extends StatelessWidget {
  const MlScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Bankruptcy models')),
      // wrapped: the loader reads a bare null as not yet loaded
      body: Loader<({BankruptcyModels? result})>(
        load: () async {
          try {
            return (result: await repo.bankruptcyModels(analysisId));
          } on ApiException catch (e) {
            // an older server has no such endpoint
            if (e.isNotFound) return (result: null);
            rethrow;
          }
        },
        builder: (context, data, _) => data.result == null
            ? const [
                MessageView(
                  icon: Icons.model_training,
                  title: 'Not available on this server',
                  message: 'The server has no result for these models. No prediction was made.',
                ),
              ]
            : _content(context, data.result!),
      ),
    );
  }

  List<Widget> _content(BuildContext context, BankruptcyModels data) => [
    Notice(
      tone: NoticeTone.warn,
      title: 'Experimental research output',
      text:
          '${data.task} This is not a financial risk assessment. It is separate from the risk '
          'score and from anomaly detection, and changes neither.',
    ),
    for (final warning in data.warnings)
      Notice(tone: NoticeTone.warn, text: warning),
    if (data.status == 'insufficient_inputs')
      MessageView(
        icon: Icons.do_not_disturb_alt,
        title: 'No prediction',
        message: data.missingInputs.isNotEmpty
            ? 'These amounts are needed for the whole year: '
                  '${data.missingInputs.map(label).join(', ')}.'
            : '${label(data.reason)}.',
      )
    else ...[
      if (data.status != 'scored')
        const MessageView(
          icon: Icons.do_not_disturb_alt,
          title: 'No prediction',
          message: 'No model could be loaded on the server.',
        ),
      for (final m in data.models)
        Section(
          title: m.name,
          subtitle: m.chosen ? 'Pre-selected by the research rule' : null,
          children: [
            if (!m.scored)
              Text('Unavailable: ${m.error ?? 'no result'}')
            else ...[
              FigureRow('Result', m.flagged ? 'Flagged' : 'Not flagged'),
              FigureRow('Model score', fmtNumber(m.score, 4)),
              FigureRow('Flag line', fmtNumber(m.threshold, 4)),
            ],
            if (m.recall != null && m.precision != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  'In testing it found ${_percent(m.recall!)} of filings, and '
                  '${_percent(m.precision!)} of its flags were right.',
                  style: context.type.bodySmall,
                ),
              ),
          ],
        ),
    ],
    if (data.limitations.isNotEmpty)
      Section(
        title: 'Limitations',
        children: [for (final item in data.limitations) Text('• $item')],
      ),
  ];

  static String _percent(double share) =>
      '${(share * 100).toStringAsFixed(share < 0.1 ? 1 : 0)}%';
}
