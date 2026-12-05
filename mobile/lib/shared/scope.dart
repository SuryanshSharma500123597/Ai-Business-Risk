import 'package:material_ui/material_ui.dart';

import '../core/session.dart';
import '../data/repository.dart';

class AppScope extends InheritedNotifier<Session> {
  const AppScope({
    super.key,
    required Session session,
    required this.repo,
    required super.child,
  }) : super(notifier: session);

  final Repository repo;

  static AppScope of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppScope>()!;

  Session get session => notifier!;
}

Future<T?> push<T>(BuildContext context, Widget screen) =>
    Navigator.of(context).push<T>(MaterialPageRoute(builder: (_) => screen));

void toast(BuildContext context, String message) =>
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(message)));
