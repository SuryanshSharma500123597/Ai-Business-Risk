import 'package:material_ui/material_ui.dart';

import '../../core/theme.dart';
import '../../shared/scope.dart';
import '../../shared/widgets.dart';
import 'server_dialog.dart';

/// The backend's password rule: 8-128 characters with upper case, lower case and a digit.
String? passwordProblem(String password) {
  if (password.length < 8 || password.length > 128) {
    return 'Use 8 to 128 characters.';
  }
  if (!password.contains(RegExp('[A-Z]'))) return 'Add an uppercase letter.';
  if (!password.contains(RegExp('[a-z]'))) return 'Add a lowercase letter.';
  if (!password.contains(RegExp('[0-9]'))) return 'Add a digit.';
  return null;
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key});

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  bool _register = false;
  bool _show = false;
  String? _error;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    setState(() => _error = null);
    if (!_form.currentState!.validate()) return;
    await AppScope.of(context).session
        .signIn(_email.text.trim(), _password.text, register: _register);
  }

  @override
  Widget build(BuildContext context) {
    final session = AppScope.of(context).session;
    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 420),
              child: AutofillGroup(
                child: Form(
                  key: _form,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      const Row(children: [BrandMark(size: 36)]),
                      const SizedBox(height: 20),
                      Text(
                        _register ? 'Create your account' : 'Sign in',
                        style: context.type.headlineSmall,
                      ),
                      Text(
                        'AI Business Risk: deterministic risk scores, scenarios and explanations.',
                        style: context.type.bodySmall,
                      ),
                      const SizedBox(height: 24),
                      if (session.notice != null) ...[
                        Notice(text: session.notice!, tone: NoticeTone.warn),
                        const SizedBox(height: 12),
                      ],
                      TextFormField(
                        key: const Key('email'),
                        controller: _email,
                        keyboardType: TextInputType.emailAddress,
                        autocorrect: false,
                        autofillHints: const [AutofillHints.email],
                        textInputAction: TextInputAction.next,
                        decoration: const InputDecoration(labelText: 'Email'),
                        validator: (v) => (v ?? '').trim().contains('@')
                            ? null
                            : 'Enter your email.',
                      ),
                      const SizedBox(height: 12),
                      TextFormField(
                        key: const Key('password'),
                        controller: _password,
                        obscureText: !_show,
                        autofillHints: [
                          _register
                              ? AutofillHints.newPassword
                              : AutofillHints.password,
                        ],
                        decoration: InputDecoration(
                          labelText: 'Password',
                          helperText: _register
                              ? '8 or more characters with upper case, lower case and a digit.'
                              : null,
                          suffixIcon: IconButton(
                            tooltip: _show ? 'Hide password' : 'Show password',
                            icon: Icon(
                              _show ? Icons.visibility_off : Icons.visibility,
                            ),
                            onPressed: () => setState(() => _show = !_show),
                          ),
                        ),
                        validator: (v) => _register
                            ? passwordProblem(v ?? '')
                            : ((v ?? '').isEmpty
                                  ? 'Enter your password.'
                                  : null),
                      ),
                      const SizedBox(height: 16),
                      if (_error != null) ...[
                        Notice(text: _error!, tone: NoticeTone.error),
                        const SizedBox(height: 12),
                      ],
                      BusyButton(
                        label: _register ? 'Create account' : 'Sign in',
                        onPressed: _submit,
                        onError: (e) =>
                            setState(() => _error = describeError(e)),
                      ),
                      TextButton(
                        onPressed: () => setState(() {
                          _register = !_register;
                          _error = null;
                        }),
                        child: Text(
                          _register
                              ? 'I already have an account'
                              : 'Create a new account',
                        ),
                      ),
                      const SizedBox(height: 16),
                      Text(
                        'Server: ${session.api.baseUrl}',
                        textAlign: TextAlign.center,
                        style: context.type.bodySmall,
                      ),
                      TextButton(
                        onPressed: () async {
                          await showServerDialog(context);
                          if (mounted) setState(() {});
                        },
                        child: const Text('Change server address'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
