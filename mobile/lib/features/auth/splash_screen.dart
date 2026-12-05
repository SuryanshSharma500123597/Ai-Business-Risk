import 'package:material_ui/material_ui.dart';

import '../../core/session.dart';
import '../../core/theme.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'server_dialog.dart';

class SplashScreen extends StatelessWidget {
  const SplashScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    final failed = session.status == SessionStatus.unreachable;
    return Scaffold(
      backgroundColor: brandNavy,
      body: Theme(
        data: buildTheme(Brightness.dark),
        child: Builder(
          builder: (context) => SafeArea(
            child: Center(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(24),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    const BrandMark(size: 72),
                    const SizedBox(height: 20),
                    Text('AI Business Risk', style: context.type.headlineSmall),
                    const SizedBox(height: 4),
                    Text(
                      'Financial risk intelligence',
                      style: context.type.bodySmall,
                    ),
                    const SizedBox(height: 32),
                    if (!failed)
                      const SizedBox.square(
                        dimension: 24,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    else ...[
                      ErrorView(
                        error: session.startError!,
                        onRetry: session.start,
                      ),
                      TextButton(
                        onPressed: () => showServerDialog(context),
                        child: const Text('Change server address'),
                      ),
                      TextButton(
                        onPressed: session.signOut,
                        child: const Text('Sign out'),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
