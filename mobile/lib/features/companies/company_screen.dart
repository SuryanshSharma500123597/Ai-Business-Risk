import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../analysis/assess_screen.dart';
import '../financials/financials_screen.dart';
import '../history/history_screen.dart';
import 'company_form_screen.dart';

typedef _Data = ({CompanyDetail company, List<Analysis> runs});

class CompanyScreen extends StatelessWidget {
  const CompanyScreen({super.key, required this.companyId});

  final String companyId;

  Future<void> _delete(BuildContext context, CompanyDetail company) async {
    final repo = AppScope.of(context).repo;
    final navigator = Navigator.of(context);
    final messenger = ScaffoldMessenger.of(context);
    final ok = await confirmDialog(
      context,
      title: 'Delete ${company.name}?',
      message:
          'Its financial periods and assessments are deleted on the server. '
          'This cannot be undone.',
      action: 'Delete',
      destructive: true,
    );
    if (!ok) return;
    try {
      // Leave first: this screen would otherwise reload a company that no longer exists.
      navigator.pop();
      await repo.deleteCompany(company.id);
      messenger.showSnackBar(
        SnackBar(content: Text('${company.name} deleted.')),
      );
    } catch (error) {
      messenger.showSnackBar(
        SnackBar(content: Text('Not deleted: ${describeError(error)}')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Company')),
      body: Loader<_Data>(
        load: () async {
          final (company, runs) = await both(
            repo.company(companyId),
            repo.analyses(companyId, limit: 5),
          );
          return (company: company, runs: runs);
        },
        builder: (context, data, _) {
          final c = data.company;
          final ends = [for (final p in c.periods) p.end]..sort();
          final coverage = c.coverage;
          return [
            Section(
              title: c.name,
              subtitle: '${sectorLabel(c.sector)} · ${c.currency}',
              trailing: c.isSynthetic
                  ? const Tag('Synthetic data')
                  : const Tag('Manual data'),
              children: [
                if (c.description != null) Text(c.description!),
                FigureRow('Stored periods', '${c.periodCount}'),
                if (ends.isNotEmpty) ...[
                  FigureRow('First period ends', fmtDay(ends.first)),
                  FigureRow('Latest period ends', fmtDay(ends.last)),
                  FigureRow('Frequency', label(c.periods.last.frequency)),
                ],
                if (coverage != null) ...[
                  FigureRow(
                    'Required figures present',
                    coverage.requiredPct == null
                        ? missing
                        : '${fmtNumber(coverage.requiredPct, 0)}%',
                  ),
                  FigureRow(
                    'Optional figures present',
                    coverage.optionalPct == null
                        ? missing
                        : '${fmtNumber(coverage.optionalPct, 0)}%',
                  ),
                ],
              ],
            ),
            if (coverage != null && coverage.missingRequired.isNotEmpty)
              Notice(
                tone: NoticeTone.warn,
                title: 'Missing required figures',
                text: coverage.missingRequired.map(label).join(', '),
              ),
            if (coverage != null && coverage.warnings.isNotEmpty)
              Notice(
                tone: NoticeTone.warn,
                title: 'Please check',
                text: coverage.warnings.join('\n'),
              ),
            if (c.periodCount == 0)
              const Notice(
                text: 'No financial figures yet. Add them before running an assessment.',
              ),
            FilledButton.icon(
              onPressed: c.periodCount == 0
                  ? null
                  : () => push(
                      context,
                      AssessScreen(companyId: c.id, companyName: c.name),
                    ),
              icon: const Icon(Icons.play_arrow),
              label: const Text('Run risk assessment'),
            ),
            if (!c.isSynthetic)
              OutlinedButton.icon(
                onPressed: () => push(context, FinancialsScreen(company: c)),
                icon: const Icon(Icons.edit_note),
                label: const Text('Add financial data'),
              )
            else
              Text(
                'Figures can only be entered for a company created for your own data.',
                style: context.type.bodySmall,
              ),
            Section(
              title: 'Recent assessments',
              children: [
                if (data.runs.isEmpty)
                  Text('None yet.', style: context.type.bodySmall),
                for (final run in data.runs)
                  AnalysisLine(run: run, companyName: c.name),
              ],
            ),
            Row(
              spacing: 12,
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: () =>
                        push(context, CompanyFormScreen(company: c)),
                    child: const Text('Edit details'),
                  ),
                ),
                Expanded(
                  child: OutlinedButton(
                    style: OutlinedButton.styleFrom(
                      foregroundColor: context.colors.error,
                    ),
                    onPressed: () => _delete(context, c),
                    child: const Text('Delete'),
                  ),
                ),
              ],
            ),
          ];
        },
      ),
    );
  }
}
