import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../analysis/assess_screen.dart';
import '../analysis/results_screen.dart';

/// One stored assessment; opens its results, or its progress while it is still running.
class AnalysisLine extends StatelessWidget {
  const AnalysisLine({
    super.key,
    required this.run,
    required this.companyName,
    this.showName = false,
  });

  final Analysis run;
  final String companyName;
  final bool showName;

  @override
  Widget build(BuildContext context) => ListTile(
    contentPadding: EdgeInsets.zero,
    title: Text(
      showName ? companyName : fmtMoment(run.startedAt),
      style: context.type.titleSmall,
    ),
    subtitle: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (showName)
          Text(fmtMoment(run.startedAt), style: context.type.bodySmall),
        const SizedBox(height: 2),
        Wrap(
          spacing: 6,
          runSpacing: 4,
          children: [
            StatusTag(run.status),
            if (run.leftOut > 0)
              Tag('Incomplete data', color: context.tones.moderate),
          ],
        ),
      ],
    ),
    trailing: run.score == null
        ? const Icon(Icons.chevron_right)
        : Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text(
                fmtScore(run.score),
                style: context.type.titleMedium?.copyWith(
                  fontFeatures: tabular,
                ),
              ),
              Text(
                categoryText(run.severity, run.range),
                style: context.type.bodySmall?.copyWith(
                  color: context.tones.severity(run.severity),
                ),
              ),
            ],
          ),
    onTap: () => push(
      context,
      run.isActive
          ? RunScreen(analysisId: run.id, companyName: companyName)
          : ResultsScreen(analysisId: run.id, companyName: companyName),
    ),
  );
}

/// History is per company in the API, so it starts with a company choice.
class HistoryScreen extends StatefulWidget {
  const HistoryScreen({super.key});

  @override
  State<HistoryScreen> createState() => _HistoryScreenState();
}

typedef _Data = ({
  List<Company> companies,
  Company? selected,
  List<Analysis> runs,
});

class _HistoryScreenState extends State<HistoryScreen> {
  String? _companyId;

  Future<_Data> _load(Repository repo) async {
    final companies = await repo.companies();
    final selected =
        companies.where((c) => c.id == _companyId).firstOrNull ??
        companies.firstOrNull;
    return (
      companies: companies,
      selected: selected,
      runs: selected == null ? <Analysis>[] : await repo.analyses(selected.id),
    );
  }

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Analysis history')),
      body: Loader<_Data>(
        key: ValueKey(_companyId),
        load: () => _load(repo),
        builder: (context, data, _) {
          final company = data.selected;
          if (company == null) {
            return const [
              MessageView(
                icon: Icons.history,
                title: 'No assessments yet',
                message: 'Add a company and run an assessment.',
              ),
            ];
          }
          return [
            DropdownButtonFormField<String>(
              initialValue: company.id,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Company'),
              items: [
                for (final c in data.companies)
                  DropdownMenuItem(
                    value: c.id,
                    child: Text(c.name, overflow: TextOverflow.ellipsis),
                  ),
              ],
              onChanged: (v) => setState(() => _companyId = v),
            ),
            if (data.runs.isEmpty)
              const MessageView(
                icon: Icons.history,
                title: 'No assessments for this company',
              )
            else
              Section(
                title: '${data.runs.length} assessment(s)',
                subtitle: 'Newest first, up to 50. Engine versions or data may differ between runs.',
                children: [
                  for (final (i, run) in data.runs.indexed) ...[
                    if (i > 0) const Divider(),
                    AnalysisLine(run: run, companyName: company.name),
                  ],
                ],
              ),
          ];
        },
      ),
    );
  }
}
