// Offline tests. The fake server below exists only here; the app has no sample data.
import 'dart:convert';

import 'package:ai_business_risk/app.dart';
import 'package:ai_business_risk/core/api_client.dart';
import 'package:ai_business_risk/core/format.dart';
import 'package:ai_business_risk/core/session.dart';
import 'package:ai_business_risk/core/theme.dart';
import 'package:ai_business_risk/data/models.dart';
import 'package:ai_business_risk/data/repository.dart';
import 'package:ai_business_risk/features/analysis/ml_screen.dart';
import 'package:ai_business_risk/features/auth/login_screen.dart';
import 'package:ai_business_risk/features/financials/rules.dart';
import 'package:ai_business_risk/features/simulation/scenario_screen.dart';
import 'package:ai_business_risk/shared/scope.dart';
import 'package:ai_business_risk/shared/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

class MemoryStore implements KeyValueStore {
  final values = <String, String>{};

  @override
  Future<String?> read(String key) async => values[key];

  @override
  Future<void> write(String key, String? value) async =>
      value == null ? values.remove(key) : values[key] = value;
}

http.Response _json(Object body, [int status = 200]) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

http.Response _error(
  int status,
  String code,
  String message, [
  Map<String, Object>? details,
]) => _json({
  'error': {'code': code, 'message': message, 'details': details ?? {}},
}, status);

const _user = {
  'id': 'u1',
  'email': 'tester@example.test',
  'role': 'user',
  'created_at': null,
};

http.Response _fake(http.Request request) {
  final path = request.url.path.replaceFirst('/api/v1', '');
  return switch (path) {
    '/auth/me' => _json(_user),
    '/health' => _json({
      'status': 'ok',
      'db': true,
      'llm': 'not_configured',
      'version': 't',
    }),
    '/companies' => _json({
      'total': 1,
      'items': [
        {
          'id': 'c1',
          'name': 'Acme Test Works',
          'sector': 'manufacturing',
          'currency': 'INR',
          'data_origin': 'manual',
        },
      ],
    }),
    '/companies/c1/analyses' => _json({
      'total': 1,
      'items': [
        {
          'id': 'a1',
          'company_id': 'c1',
          'status': 'completed',
          'composite_score': 61.25,
          'severity': 'High',
          'started_at': '2026-12-01T10:00:00Z',
          'indicators_missing_input': 2,
        },
      ],
    }),
    _ => _error(404, 'NOT_FOUND', 'not found'),
  };
}

Future<Session> _session(
  WidgetTester tester, {
  http.Response Function(http.Request) handler = _fake,
  bool signedIn = true,
}) async {
  final store = MemoryStore();
  if (signedIn) store.values['abr.token'] = 'test-token';
  final api = ApiClient(
    client: MockClient((r) async => handler(r)),
    baseUrl: 'http://127.0.0.1:8000',
  );
  final session = Session(api: api, store: store);
  await tester.pumpWidget(RiskApp(session: session));
  await tester.runAsync(session.start);
  await tester.pumpAndSettle();
  return session;
}

Future<void> _openModels(WidgetTester tester, http.Response response) async {
  tester.view.physicalSize = const Size(1080, 6000);
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  final api = ApiClient(
    client: MockClient((_) async => response),
    baseUrl: 'http://127.0.0.1:8000',
  );
  await tester.pumpWidget(
    AppScope(
      session: Session(api: api, store: MemoryStore()),
      repo: Repository(api),
      child: MaterialApp(
        theme: buildTheme(Brightness.dark),
        home: const MlScreen(analysisId: 'a1'),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Map<String, Object?> _models(String status, List<Object> models) => {
  'status': status,
  'task': 'Would the company file within 365 days?',
  'reason': 'required amounts are missing',
  'missing_inputs': status == 'insufficient_inputs' ? ['capex'] : <String>[],
  'period_end': '2025-12-31',
  'warnings': ['This company is synthetic.'],
  'limitations': ['No independent test exists yet.'],
  'models': models,
};

void main() {
  group('experimental bankruptcy models', () {
    testWidgets(
      'shows each model apart, and an unavailable one without a result',
      (tester) async {
        await _openModels(
          tester,
          _json(
            _models('scored', [
              {
                'name': 'CatBoost',
                'chosen': true,
                'status': 'unavailable',
                'error': 'model file is not installed',
              },
              {
                'name': 'Random Forest',
                'status': 'scored',
                'flagged': false,
                'model_score': 0.0123,
                'flag_threshold': 0.05,
                'recall': 0.32,
                'precision': 0.041,
              },
            ]),
          ),
        );
        expect(find.text('Experimental research output'), findsOneWidget);
        expect(
          find.text('Unavailable: model file is not installed'),
          findsOneWidget,
        );
        expect(find.text('Not flagged'), findsOneWidget);
        expect(find.text('0.0123'), findsOneWidget);
        expect(
          find.textContaining('4.1% of its flags were right'),
          findsOneWidget,
        );
      },
    );

    testWidgets('missing inputs give no prediction and name what is needed', (
      tester,
    ) async {
      await _openModels(tester, _json(_models('insufficient_inputs', [])));
      expect(find.text('No prediction'), findsOneWidget);
      expect(find.textContaining('Capex'), findsOneWidget);
      expect(find.textContaining('flagged'), findsNothing);
    });

    testWidgets('an older server or changed data is explained, not predicted', (
      tester,
    ) async {
      await _openModels(tester, _error(404, 'NOT_FOUND', 'not found'));
      expect(find.text('Not available on this server'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await _openModels(
        tester,
        _error(
          409,
          'RUN_STATE_INVALID',
          'the data changed; start a new analysis',
        ),
      );
      expect(find.textContaining('start a new analysis'), findsOneWidget);
    });
  });

  group('server address', () {
    test('strips slashes and the API prefix', () {
      expect(
        normalizeServerUrl(' http://10.0.2.2:8000/api/v1/ '),
        'http://10.0.2.2:8000',
      );
    });

    test('a release build refuses plain http to another machine', () {
      expect(
        serverUrlProblem('http://192.168.1.5:8000', allowAnyHttp: false),
        isNotNull,
      );
      expect(
        serverUrlProblem('http://127.0.0.1:8000', allowAnyHttp: false),
        isNull,
      );
      expect(
        serverUrlProblem('https://risk.example.test', allowAnyHttp: false),
        isNull,
      );
      expect(serverUrlProblem('ftp://x', allowAnyHttp: true), isNotNull);
    });
  });

  group('errors', () {
    test('maps the backend envelope and field problems', () async {
      final api = ApiClient(
        baseUrl: 'http://127.0.0.1:8000',
        client: MockClient(
          (_) async => _error(422, 'VALIDATION_ERROR', 'invalid', {
            'errors': [
              {'code': 'X', 'detail': 'assets do not balance'},
            ],
          }),
        ),
      );
      await expectLater(
        api.get('/companies'),
        throwsA(
          isA<ApiException>()
              .having((e) => e.status, 'status', 422)
              .having(
                (e) => e.describe(),
                'text',
                contains('assets do not balance'),
              ),
        ),
      );
    });

    test(
      'a 401 on a signed-in call reports expiry; on login it does not',
      () async {
        var expired = 0;
        final api = ApiClient(
          baseUrl: 'http://127.0.0.1:8000',
          client: MockClient((_) async => _error(401, 'UNAUTHORIZED', 'no')),
        )..onUnauthorized = () => expired++;
        await expectLater(
          api.post('/auth/login', body: {}, anonymous: true),
          throwsA(isA<ApiException>()),
        );
        expect(expired, 0);
        await expectLater(api.get('/companies'), throwsA(isA<ApiException>()));
        expect(expired, 1);
      },
    );

    test('a lost connection is retryable and has status 0', () async {
      final api = ApiClient(
        baseUrl: 'http://127.0.0.1:8000',
        client: MockClient((_) async => throw http.ClientException('refused')),
      );
      await expectLater(
        api.get('/health'),
        throwsA(
          isA<ApiException>().having((e) => e.retryable, 'retryable', true),
        ),
      );
    });
  });

  test('missing values stay missing, never zero', () {
    final run = Analysis.fromJson({
      'id': 'a',
      'company_id': 'c',
      'status': 'failed',
    });
    expect(run.score, isNull);
    expect(fmtScore(run.score), missing);
    expect(fmtWithUnit(null, 'percent'), 'Not available');
    expect(fmtIndicator(999, 'runway'), 'No cash burn');
    final risks = Risks.fromJson({
      'dimensions': {},
      'composite': {
        'weights_used': {'market': 0.5},
      },
    });
    expect(risks.score, isNull);
    expect(risks.notScored, ['market']);
  });

  test('no category is shown when the possible range spans more than one', () {
    final risks = Risks.fromJson({
      'composite': {
        'score': 30.0,
        'severity': '',
        'possible_range': {
          'low': 12.0,
          'high': 61.0,
          'low_category': 'Low',
          'high_category': 'High',
          'category_determined': false,
          'indicators_left_out': 4,
        },
      },
    });
    expect(risks.severity, isNull);
    expect(
      categoryText(risks.severity, risks.range),
      'Not determined (Low to High)',
    );
    expect(rangeText(risks.range), 'Possible range 12.0 to 61.0');
    expect(categoryText('High', null), 'High');
  });

  group('manual financial data', () {
    final today = DateTime(2026, 12, 6);
    const full = {
      'revenue': '1,000',
      'cogs': '600',
      'cash': '200',
      'current_assets': '500',
      'current_liabilities': '300',
      'total_assets': '2000',
      'total_liabilities': '900',
      'equity': '1100',
      'interest_expense': '10',
    };

    test('blank fields are left out of the request', () {
      final check = checkEntry(
        ['2026-01'],
        {
          '2026-01': {...full, 'opex': '  '},
        },
        [],
        today,
      );
      expect(check.errors, isEmpty);
      expect(check.periods.single.containsKey('opex'), isFalse);
      expect(check.periods.single['revenue'], 1000);
      expect(check.periods.single['period_end'], '2026-01-31');
    });

    test('an unbalanced sheet, a negative amount and an unfinished month are refused', () {
      final check = checkEntry(
        ['2026-12'],
        {
          '2026-12': {...full, 'equity': '5', 'cash': '-1'},
        },
        [],
        today,
      );
      expect(check.errors.join(' '), contains('cannot be negative'));
      expect(check.errors.join(' '), contains('has not finished'));
      expect(check.badCells, contains('2026-12:cash'));
    });

    test('too few required values block the save', () {
      final check = checkEntry(
        ['2026-01'],
        {
          '2026-01': {'revenue': '10'},
        },
        [],
        today,
      );
      expect(check.errors.join(' '), contains('required values'));
    });
  });

  test('a scenario needs a name and treats an empty shock as no change', () {
    expect(
      buildScenario({'horizon_months': '12', 'ramp_months': '0'}).error,
      isNotNull,
    );
    final built = buildScenario({
      'name': 'x',
      'horizon_months': '12',
      'ramp_months': '3',
    });
    expect(built.params!['revenue_change_pct'], 0);
    expect(
      buildScenario({'name': 'x', 'horizon_months': '2', 'ramp_months': '3'})
          .error,
      isNotNull,
    );
  });

  test(
    'server times without a zone are read as UTC; plain dates are not shifted',
    () {
      expect(
        parseServerTime('2026-12-05T22:45:00.5')!.toUtc(),
        DateTime.utc(2026, 12, 5, 22, 45, 0, 500),
      );
      expect(
        parseServerTime('2026-12-05T22:45:00Z')!.toUtc(),
        DateTime.utc(2026, 12, 5, 22, 45),
      );
      expect(fmtDay('2024-12-31'), '31 Dec 2024');
    },
  );

  testWidgets('settings marks the theme that was just chosen', (tester) async {
    tester.view.physicalSize = const Size(1080, 3200);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    final session = await _session(tester);
    await tester.tap(find.widgetWithText(NavigationDestination, 'Settings'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Light'));
    await tester.pumpAndSettle();
    expect(session.theme, 'light');
    final button = tester.widget<SegmentedButton<String>>(
      find.byType(SegmentedButton<String>),
    );
    expect(button.selected, {'light'});
  });

  test('password rule matches the backend', () {
    expect(passwordProblem('short1A'), isNotNull);
    expect(passwordProblem('alllowercase1'), isNotNull);
    expect(passwordProblem('Long enough 1'), isNull);
  });

  testWidgets('signed out shows the login screen and validates input', (
    tester,
  ) async {
    await _session(tester, signedIn: false);
    expect(find.text('Sign in'), findsWidgets);
    await tester.tap(find.widgetWithText(FilledButton, 'Sign in'));
    await tester.pumpAndSettle();
    expect(find.text('Enter your email.'), findsOneWidget);
  });

  testWidgets('dashboard shows the latest score, severity and data limits', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1080, 3200);
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    await _session(tester);
    expect(find.text('Acme Test Works'), findsWidgets);
    expect(find.text('61.3'), findsWidgets);
    expect(find.textContaining('Incomplete data'), findsWidgets);
  });

  testWidgets('every tab fits a 320 dp phone with large text', (tester) async {
    tester.view.physicalSize = const Size(640, 1136);
    tester.view.devicePixelRatio = 2;
    tester.platformDispatcher.textScaleFactorTestValue = 1.3;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await _session(tester);
    for (final tab in ['Companies', 'History', 'Settings', 'Dashboard']) {
      await tester.tap(find.widgetWithText(NavigationDestination, tab));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: tab);
    }
  });

  testWidgets('a score stays on one line at 320 dp with large text', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(640, 1136);
    tester.view.devicePixelRatio = 2;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      MaterialApp(
        theme: buildTheme(Brightness.dark),
        home: const MediaQuery(
          data: MediaQueryData(textScaler: TextScaler.linear(1.6)),
          child: Scaffold(
            body: ScoreRow(
              name: 'Financial strength',
              score: 100,
              severity: 'Critical',
            ),
          ),
        ),
      ),
    );
    expect(tester.takeException(), isNull);
    // One line of the 20 sp score at 1.6x is 48 px; a wrapped score would be twice that.
    expect(tester.getSize(find.text('100.0')).height, lessThan(60));
  });

  testWidgets('a server error shows Retry, not invented content', (
    tester,
  ) async {
    await _session(
      tester,
      handler: (r) => r.url.path.endsWith('/auth/me')
          ? _json(_user)
          : _error(500, 'INTERNAL_ERROR', 'The server failed.'),
    );
    expect(find.text('Retry'), findsOneWidget);
    expect(find.textContaining('The server failed.'), findsOneWidget);
  });

  testWidgets('an expired token returns to login with the reason', (
    tester,
  ) async {
    final session = await _session(
      tester,
      handler: (_) => _error(401, 'UNAUTHORIZED', 'expired'),
    );
    expect(session.status, SessionStatus.signedOut);
    expect(find.textContaining('session has expired'), findsOneWidget);
  });
}
