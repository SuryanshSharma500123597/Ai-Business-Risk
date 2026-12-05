import 'package:material_ui/material_ui.dart';

import 'core/session.dart';
import 'core/theme.dart';
import 'data/repository.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/splash_screen.dart';
import 'features/home_shell.dart';
import 'shared/scope.dart';

class RiskApp extends StatefulWidget {
  const RiskApp({super.key, required this.session});

  final Session session;

  @override
  State<RiskApp> createState() => _RiskAppState();
}

class _RiskAppState extends State<RiskApp> {
  final _navigator = GlobalKey<NavigatorState>();
  late final Repository _repo = Repository(widget.session.api);
  SessionStatus? _last;

  @override
  void initState() {
    super.initState();
    widget.session.addListener(_onSession);
  }

  @override
  void dispose() {
    widget.session.removeListener(_onSession);
    super.dispose();
  }

  void _onSession() {
    // Leaving the signed-in state closes every pushed screen, so nothing stays behind the login.
    if (_last == SessionStatus.signedIn &&
        widget.session.status != SessionStatus.signedIn) {
      _navigator.currentState?.popUntil((route) => route.isFirst);
    }
    _last = widget.session.status;
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final session = widget.session;
    return AppScope(
      session: session,
      repo: _repo,
      child: MaterialApp(
        title: 'AI Business Risk',
        debugShowCheckedModeBanner: false,
        navigatorKey: _navigator,
        // Android draws apps edge to edge; keep every screen clear of the navigation buttons.
        builder: (context, child) {
          // The splash is navy in both themes.
          final splash =
              session.status == SessionStatus.starting ||
              session.status == SessionStatus.unreachable;
          return AnnotatedRegion(
            value: systemBars(
              splash ? Brightness.dark : Theme.of(context).brightness,
            ),
            child: ColoredBox(
              color: splash
                  ? brandNavy
                  : Theme.of(context).scaffoldBackgroundColor,
              child: SafeArea(top: false, child: child!),
            ),
          );
        },
        theme: buildTheme(Brightness.light),
        darkTheme: buildTheme(Brightness.dark),
        themeMode: switch (session.theme) {
          'light' => ThemeMode.light,
          'system' => ThemeMode.system,
          _ => ThemeMode.dark,
        },
        home: switch (session.status) {
          SessionStatus.starting ||
          SessionStatus.unreachable => const SplashScreen(),
          SessionStatus.signedOut => const LoginScreen(),
          // Keyed by user so nothing loaded for one account is shown to another.
          SessionStatus.signedIn => HomeShell(key: ValueKey(session.user?.id)),
        },
      ),
    );
  }
}
