import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';

class ReportScreen extends StatelessWidget {
  const ReportScreen({super.key, required this.analysisId});

  final String analysisId;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Report')),
      body: Loader<Report?>(
        load: () async {
          try {
            return await repo.report(analysisId);
          } on ApiException catch (e) {
            if (e.isNotFound) {
              return _none; // normal: only scenario runs have a report
            }
            rethrow;
          }
        },
        builder: (context, report, _) {
          if (report == null || report.status == 'none') {
            return const [
              MessageView(
                icon: Icons.summarize_outlined,
                title: 'No report for this assessment',
                message:
                    'Reports are written for scenario runs. Run an assessment with a scenario '
                    'preset to get one.',
              ),
            ];
          }
          return [
            Notice(
              tone: report.status == 'verified'
                  ? NoticeTone.info
                  : NoticeTone.warn,
              text: report.status == 'verified'
                  ? 'Verified: the figures in this report were checked against the stored results.'
                  : 'Unverified: treat the figures in this report with care.',
            ),
            Section(
              title: 'Summary',
              children: [SelectableText(report.summary)],
            ),
            for (final s in report.sections)
              Section(title: s.title, children: [SelectableText(s.body)]),
            for (final d in report.disclaimers)
              Text(d, style: context.type.bodySmall),
          ];
        },
      ),
    );
  }
}

final _none = Report.fromJson(const {'status': 'none'});
