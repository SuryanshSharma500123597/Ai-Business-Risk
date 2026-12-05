import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../shared/scope.dart';

/// Change which backend the app talks to. The address is not a secret.
Future<void> showServerDialog(BuildContext context) async {
  final session = AppScope.of(context).session;
  final url = await showDialog<String>(
    context: context,
    builder: (_) => _ServerDialog(initial: session.api.baseUrl),
  );
  if (url != null) await session.setServer(url);
}

class _ServerDialog extends StatefulWidget {
  const _ServerDialog({required this.initial});

  final String initial;

  @override
  State<_ServerDialog> createState() => _ServerDialogState();
}

class _ServerDialogState extends State<_ServerDialog> {
  late final _url = TextEditingController(text: widget.initial);
  String? _problem;

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  void _save() {
    final problem = serverUrlProblem(_url.text);
    if (problem != null) {
      setState(() => _problem = problem);
      return;
    }
    Navigator.pop(context, _url.text);
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('Server address'),
    content: SingleChildScrollView(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          TextField(
            key: const Key('server-url'),
            controller: _url,
            keyboardType: TextInputType.url,
            autocorrect: false,
            decoration: InputDecoration(
              labelText: 'Backend URL',
              errorText: _problem,
            ),
            onSubmitted: (_) => _save(),
          ),
          const SizedBox(height: 12),
          const Text(
            'Emulator: http://10.0.2.2:8000\n'
            'Phone on USB (adb reverse): http://127.0.0.1:8000\n'
            'Phone on the same Wi-Fi (debug app): http://<PC address>:8000',
            style: TextStyle(fontSize: 12.5),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Cancel'),
      ),
      FilledButton(onPressed: _save, child: const Text('Save')),
    ],
  );
}
