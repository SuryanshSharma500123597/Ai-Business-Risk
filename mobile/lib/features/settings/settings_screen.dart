import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../data/models.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import '../auth/server_dialog.dart';

class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    final session = scope.session;
    final user = session.user;
    return Scaffold(
      appBar: AppBar(title: const Text('Settings and profile')),
      body: PageBody(
        children: [
          Section(
            title: 'Profile',
            children: [
              const Text('Email'),
              SelectableText(user?.email ?? missing),
              FigureRow('Role', label(user?.role ?? missing)),
              FigureRow('Account created', fmtDay(user?.createdAt)),
            ],
          ),
          Section(
            title: 'Appearance',
            children: [
              SegmentedButton<String>(
                segments: const [
                  ButtonSegment(value: 'dark', label: Text('Dark')),
                  ButtonSegment(value: 'light', label: Text('Light')),
                  ButtonSegment(value: 'system', label: Text('System')),
                ],
                selected: {session.theme},
                onSelectionChanged: (v) => session.setTheme(v.first),
              ),
            ],
          ),
          Section(
            title: 'Server',
            subtitle: session.api.baseUrl,
            children: [
              _HealthRows(key: ValueKey(session.api.baseUrl)),
              OutlinedButton(
                onPressed: () => showServerDialog(context),
                child: const Text('Change server address'),
              ),
            ],
          ),
          const Section(
            title: 'About',
            children: [
              Text(
                'AI Business Risk is an academic project. Scores come from the backend: a '
                'deterministic risk engine. Isolation Forest anomaly detection and supervised '
                'bankruptcy models are experimental and reported separately. The app calculates '
                'no risk of its own.\n\n'
                'Decision support, not financial advice.',
              ),
            ],
          ),
          OutlinedButton.icon(
            onPressed: () async {
              if (await confirmDialog(
                context,
                title: 'Sign out?',
                message: 'The sign-in stored on this device is removed.',
                action: 'Sign out',
              )) {
                await session.signOut();
              }
            },
            icon: const Icon(Icons.logout),
            label: const Text('Sign out'),
          ),
        ],
      ),
    );
  }
}

class _HealthRows extends StatefulWidget {
  const _HealthRows({super.key});

  @override
  State<_HealthRows> createState() => _HealthRowsState();
}

class _HealthRowsState extends State<_HealthRows> {
  Future<Health>? _health;

  @override
  Widget build(BuildContext context) {
    final repo = AppScope.of(context).repo;
    return FutureBuilder<Health>(
      future: _health ??= repo.health(),
      builder: (context, snapshot) {
        final health = snapshot.data;
        return Column(
          children: [
            FigureRow(
              'Status',
              snapshot.hasError
                  ? 'Not reachable'
                  : (health == null ? 'Checking' : label(health.status)),
            ),
            if (health != null) ...[
              FigureRow('Database', health.db ? 'Connected' : 'Not connected'),
              FigureRow(
                'AI text',
                health.llm == 'configured' ? 'Configured' : 'Not configured',
              ),
              FigureRow('API version', health.version),
            ],
            TextButton(
              onPressed: () => setState(() => _health = repo.health()),
              child: const Text('Check again'),
            ),
          ],
        );
      },
    );
  }
}
