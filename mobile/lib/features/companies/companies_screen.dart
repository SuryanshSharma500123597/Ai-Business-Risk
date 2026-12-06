import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'company_form_screen.dart';
import 'company_screen.dart';

class CompaniesScreen extends StatefulWidget {
  const CompaniesScreen({super.key});

  @override
  State<CompaniesScreen> createState() => _CompaniesScreenState();
}

class _CompaniesScreenState extends State<CompaniesScreen> {
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return Scaffold(
      appBar: AppBar(title: const Text('Companies')),
      floatingActionButton: FloatingActionButton.extended(
        heroTag: 'add-company',
        onPressed: () => push(context, const CompanyFormScreen()),
        icon: const Icon(Icons.add),
        label: const Text('Add company'),
      ),
      body: Loader<List<Company>>(
        load: repo.companies,
        builder: (context, companies, _) {
          if (companies.isEmpty) {
            return const [
              MessageView(
                icon: Icons.business_outlined,
                title: 'No companies yet',
                message: 'Use "Add company" to start.',
              ),
            ];
          }
          final shown = [
            for (final c in companies)
              if (c.name.toLowerCase().contains(_search.toLowerCase())) c,
          ];
          return [
            TextFormField(
              initialValue: _search,
              decoration: const InputDecoration(
                labelText: 'Search by name',
                prefixIcon: Icon(Icons.search),
              ),
              onChanged: (v) => setState(() => _search = v.trim()),
            ),
            if (shown.isEmpty)
              const MessageView(
                icon: Icons.search_off,
                title: 'No company matches',
              ),
            for (final c in shown)
              Section(
                onTap: () => push(context, CompanyScreen(companyId: c.id)),
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              c.name,
                              style: Theme.of(context).textTheme.titleMedium,
                            ),
                            Text(
                              '${sectorLabel(c.sector)} · ${c.currency} · added ${fmtDay(c.createdAt)}',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ],
                        ),
                      ),
                      if (c.isSynthetic) const Tag('Synthetic'),
                      const Icon(Icons.chevron_right),
                    ],
                  ),
                ],
              ),
            const SizedBox(
              height: 64,
            ), // keeps the last row clear of the button
          ];
        },
      ),
    );
  }
}
