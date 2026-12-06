import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/theme.dart';
import '../../data/models.dart';
import '../../data/repository.dart';
import '../../shared/charts.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../analysis/results_screen.dart';
import '../companies/company_form_screen.dart';
import '../companies/company_screen.dart';

/// The API has no summary endpoint: the dashboard asks for the latest run of each company.
const dashboardLimit = 20;

typedef _Row = ({Company company, Analysis? latest});
typedef _Data = ({Health health, int total, List<_Row> rows});

Future<_Data> _load(Repository repo) async {
  final (health, companies) = await both(repo.health(), repo.companies());
  final shown = companies.take(dashboardLimit).toList();
  final latest = await Future.wait([
    for (final c in shown) repo.analyses(c.id, limit: 1),
  ]);
  return (
    health: health,
    total: companies.length,
    rows: [
      for (var i = 0; i < shown.length; i++)
        (company: shown[i], latest: latest[i].firstOrNull),
    ],
  );
}

class DashboardScreen extends StatelessWidget {
  const DashboardScreen({super.key, required this.onOpenCompanies});

  final VoidCallback onOpenCompanies;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(
        title: const Row(
          children: [
            BrandMark(size: 22),
            SizedBox(width: 10),
            Text('Risk desk'),
          ],
        ),
      ),
      body: Loader<_Data>(
        load: () => _load(repo),
        builder: (context, data, _) {
          if (data.rows.isEmpty) {
            return [
              MessageView(
                icon: Icons.business_outlined,
                title: 'No companies yet',
                message: 'Add a company, enter its figures, then run a risk assessment.',
                action: FilledButton(
                  onPressed: () => push(context, const CompanyFormScreen()),
                  child: const Text('Add company'),
                ),
              ),
            ];
          }
          final scored =
              [
                for (final r in data.rows)
                  if (r.latest != null &&
                      r.latest!.hasResults &&
                      r.latest!.score != null)
                    r,
              ]..sort(
                (a, b) => (b.latest!.startedAt ?? '').compareTo(
                  a.latest!.startedAt ?? '',
                ),
              );
          final newest = scored.firstOrNull;
          final counts = {
            for (final s in const ['Low', 'Moderate', 'High', 'Critical'])
              s: scored
                  .where(
                    (r) => r.latest!.severity?.toLowerCase() == s.toLowerCase(),
                  )
                  .length,
          };
          final incomplete = scored.where((r) => r.latest!.leftOut > 0).length;
          final undetermined = scored
              .where((r) => r.latest!.range?.determined == false)
              .length;
          final health = data.health;
          return [
            if (health.status != 'ok' || !health.db)
              const Notice(
                tone: NoticeTone.warn,
                text: 'The server reports a degraded state. Some requests may fail.',
              ),
            if (newest != null) _Latest(row: newest),
            if (scored.isNotEmpty)
              Section(
                title: 'Companies by severity',
                subtitle:
                    'Latest finished assessment of ${scored.length} of ${data.total} companies'
                    '${incomplete + undetermined == 0 ? '' : '. $incomplete on incomplete data; $undetermined with no category assigned'}',
                children: [
                  Row(
                    children: [
                      for (final entry in counts.entries)
                        Expanded(
                          child: Column(
                            children: [
                              Text(
                                '${entry.value}',
                                style: context.type.headlineSmall?.copyWith(
                                  fontFeatures: tabular,
                                ),
                              ),
                              Container(
                                height: 3,
                                margin: const EdgeInsets.symmetric(
                                  horizontal: 6,
                                  vertical: 4,
                                ),
                                color: context.tones.severity(entry.key),
                              ),
                              FittedBox(
                                child: Text(
                                  entry.key,
                                  style: context.type.bodySmall,
                                ),
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            Section(
              title: 'Companies',
              subtitle: data.total > data.rows.length
                  ? 'Showing ${data.rows.length} of ${data.total}. Higher scores mean more risk.'
                  : 'Higher scores mean more risk.',
              trailing: TextButton(
                onPressed: onOpenCompanies,
                child: const Text('All'),
              ),
              children: [
                for (final (i, row) in data.rows.indexed) ...[
                  if (i > 0) const Divider(),
                  _CompanyLine(row: row),
                ],
              ],
            ),
            OutlinedButton.icon(
              onPressed: () => push(context, const CompanyFormScreen()),
              icon: const Icon(Icons.add),
              label: const Text('Add company'),
            ),
            Text(
              'Decision support, not financial advice.',
              textAlign: TextAlign.center,
              style: context.type.bodySmall,
            ),
          ];
        },
      ),
    );
  }
}

class _Latest extends StatelessWidget {
  const _Latest({required this.row});

  final _Row row;

  @override
  Widget build(BuildContext context) {
    final run = row.latest!;
    return Section(
      title: row.company.name,
      subtitle: 'Latest assessment, ${fmtMoment(run.startedAt)}',
      children: [
        RiskGauge(score: run.score, severity: run.severity, range: run.range),
        const SizedBox(height: 8),
        Text(
          'Composite score out of 100. Higher means more risk.',
          textAlign: TextAlign.center,
          style: context.type.bodySmall,
        ),
        if (run.leftOut > 0)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Notice(
              tone: NoticeTone.warn,
              text: [
                'Incomplete data: ${run.leftOut} indicator(s) not calculated.',
                if (rangeText(run.range) case final text?) '$text.',
              ].join(' '),
            ),
          ),
        if (run.status == 'needs_review')
          const Padding(
            padding: EdgeInsets.only(top: 8),
            child: Notice(
              tone: NoticeTone.warn,
              text: 'This run is flagged for review.',
            ),
          ),
        const SizedBox(height: 12),
        FilledButton(
          onPressed: () => push(
            context,
            ResultsScreen(analysisId: run.id, companyName: row.company.name),
          ),
          child: const Text('View results'),
        ),
      ],
    );
  }
}

class _CompanyLine extends StatelessWidget {
  const _CompanyLine({required this.row});

  final _Row row;

  @override
  Widget build(BuildContext context) {
    final run = row.latest;
    final scored = run != null && run.hasResults && run.score != null;
    return ListTile(
      contentPadding: EdgeInsets.zero,
      title: Text(row.company.name, style: context.type.titleSmall),
      subtitle: Text(
        run == null
            ? 'Not assessed yet'
            : '${fmtDay(run.startedAt)}${run.hasResults ? '' : ' · ${label(run.status)}'}'
                  '${run.leftOut > 0 ? ' · incomplete data' : ''}',
        style: context.type.bodySmall,
      ),
      trailing: scored
          ? Column(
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
            )
          : const Icon(Icons.chevron_right),
      onTap: () => push(context, CompanyScreen(companyId: row.company.id)),
    );
  }
}
