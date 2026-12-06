import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../shared/widgets.dart';

/// Supervised bankruptcy or distress prediction is not part of the application: the project's
/// integration decision (docs/ml-engine/final-ml-completion/integration-decision.md) is
/// "do not integrate", and the backend has no prediction endpoint. This screen says so and shows
/// no prediction, probability or model output.
class MlScreen extends StatelessWidget {
  const MlScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: const Text('Supervised ML')),
    body: const PageBody(
      children: [
        MessageView(
          icon: Icons.model_training,
          title: 'Prediction not available',
          message:
              'No supervised bankruptcy or financial-distress model is connected to this '
              'application. No prediction is made for any company.',
        ),
        Section(
          title: 'Prediction',
          children: [
            FigureRow('Model and version', 'None integrated'),
            FigureRow('Prediction horizon', missing),
            FigureRow('Predicted class', missing),
            FigureRow('Probability or score', missing),
          ],
        ),
        Section(
          title: 'Why not',
          subtitle: 'The research models were kept as research only',
          children: [
            Text(
              '• The independent test is still pending and cannot run before June 2027.\n'
              '• The models did not meet the reliability rules fixed before the experiments.\n'
              '• The app cannot supply the inputs: manual entry is monthly and holds no filing date.\n'
              '• The evidence covers US public companies only, and is weakest for small ones.\n'
              '• Testing showed about 20 false alerts for each bankruptcy found.',
            ),
          ],
        ),
        Notice(
          text:
              'This text is a statement of project status built into the app, not a result from '
              'the server. The deterministic risk score and anomaly detection are unaffected.',
        ),
      ],
    ),
  );
}
