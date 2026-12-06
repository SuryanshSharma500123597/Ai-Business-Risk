// Runs the app's own network layer and models against a REAL backend, to prove the contract.
// It creates an account and companies, so point it only at a disposable database:
//   flutter test test/live_backend_test.dart --dart-define=LIVE_API=http://127.0.0.1:8000
// Skipped when LIVE_API is not set. It never asks for AI text if a language model is configured.
import 'dart:math';

import 'package:ai_business_risk/core/api_client.dart';
import 'package:ai_business_risk/core/session.dart';
import 'package:ai_business_risk/data/models.dart';
import 'package:ai_business_risk/data/repository.dart';
import 'package:ai_business_risk/features/financials/rules.dart';
import 'package:ai_business_risk/features/simulation/scenario_screen.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app_test.dart' show MemoryStore;

const live = String.fromEnvironment('LIVE_API');

Future<Analysis> waitFor(Repository repo, String id) async {
  var after = -1;
  var events = 0;
  for (var i = 0; i < 120; i++) {
    final page = await repo.progress(id, after);
    events += page.events.length;
    after = page.lastSeq ?? after;
    final run = await repo.analysis(id);
    if (!run.isActive) {
      expect(events, greaterThan(0), reason: 'progress events');
      return run;
    }
    await Future<void>.delayed(const Duration(seconds: 1));
  }
  fail('analysis did not finish');
}

void main() {
  test(
    'the whole workflow against the running backend',
    () async {
      final api = ApiClient(baseUrl: live);
      final session = Session(api: api, store: MemoryStore());
      final repo = Repository(api);
      final health = await repo.health();
      expect(health.db, isTrue);

      // account
      final email = 'mobile-test-${Random().nextInt(1 << 30)}@example.com';
      final password =
          'Aa1-${Random.secure().nextInt(1 << 30)}-${Random.secure().nextInt(1 << 30)}';
      await session.signIn(email, password, register: true);
      expect(session.status, SessionStatus.signedIn);
      await session.signOut();
      await expectLater(
        session.signIn(email, '${password}x'),
        throwsA(isA<ApiException>().having((e) => e.status, 'status', 401)),
      );
      await session.signIn(email, password);
      await session.start();
      // start() reads the (empty) test store token that signIn wrote, then GET /auth/me
      expect(session.user?.email, email);

      // synthetic company
      final company = await repo.createCompany({
        'name': 'Live synthetic',
        'sector': 'manufacturing',
        'currency': 'INR',
        'data_origin': 'synthetic',
        'generator_config': {
          'size': 'medium',
          'health': 'stressed',
          'periods': 24,
          'frequency': 'monthly',
          'growth_drift_monthly_pct': -1.0,
          'concentration': 'concentrated',
          'seed': 7,
        },
      });
      expect(company.periodCount, 24);
      expect((await repo.companies()).map((c) => c.id), contains(company.id));

      // manual company: the app's own checks produce a request the server accepts
      final manual = await repo.createCompany({
        'name': 'Live manual',
        'sector': 'retail',
        'currency': 'INR',
        'data_origin': 'manual',
      });
      final now = DateTime.now();
      final range = defaultRange(const [], now);
      final months = monthRange(range.first, range.count);
      final check = checkEntry(
        months,
        {
          for (final (i, m) in months.indexed)
            m: {
              'revenue': '${1000000 - i * 10000}',
              'cogs': '${600000 + i * 2000}',
              'opex': '250000',
              'cash': '${900000 - i * 30000}',
              'receivables': '400000',
              'current_assets': '2000000',
              'current_liabilities': '1200000',
              'total_assets': '5000000',
              'total_liabilities': '3000000',
              'equity': '2000000',
              'total_debt': '1500000',
              'interest_expense': '15000',
            },
        },
        const [],
        now,
      );
      expect(check.errors, isEmpty);
      final added = await repo.addFinancials(manual.id, {
        'periods': check.periods,
        'currency': 'INR',
        'unit': 'units',
      });
      expect(added.total, 12);
      await expectLater(
        repo.addFinancials(manual.id, {
          'periods': check.periods,
          'currency': 'INR',
          'unit': 'units',
        }),
        throwsA(isA<ApiException>().having((e) => e.status, 'status', 422)),
      );

      final manualRun = await repo.startAnalysis(manual.id, {
        'include_ml': false,
        'scenario': {'mode': 'none'},
      });
      final manualDone = await waitFor(repo, manualRun);
      expect(manualDone.hasResults, isTrue);
      expect(manualDone.score, isNotNull);
      expect((await repo.anomalies(manualRun)).status, 'not_requested');
      // this manual form holds no capex or long-term debt: no model may be fed it
      final withheld = await repo.bankruptcyModels(manualRun);
      expect(withheld.status, 'insufficient_inputs');
      expect(withheld.models, isEmpty);
      await expectLater(
        repo.report(manualRun),
        throwsA(
          isA<ApiException>().having((e) => e.isNotFound, 'no report', true),
        ),
      );

      // a scenario run with anomaly detection
      final presets = await repo.presets();
      expect(presets, isNotEmpty);
      final id = await repo.startAnalysis(company.id, {
        'include_ml': true,
        'scenario': {'mode': 'preset', 'preset_id': presets.first.id},
      });
      final done = await waitFor(repo, id);
      expect(done.hasResults, isTrue, reason: '${done.status} ${done.error}');
      expect((await repo.analyses(company.id)).first.id, id);

      final risks = await repo.risks(id);
      expect(risks.score, closeTo(done.score!, 0.001));
      expect(risks.dimensions, isNotEmpty);
      expect(risks.contributions, isNotEmpty);
      expect(risks.factors, isNotEmpty);
      expect(risks.sensitivity, isNotEmpty);

      // the experimental models answer on their own and leave the risk score as it was
      final bankruptcy = await repo.bankruptcyModels(id);
      expect(bankruptcy.limitations, isNotEmpty);
      expect(['scored', 'unavailable'], contains(bankruptcy.status));
      expect(bankruptcy.models.length, 4);
      expect((await repo.risks(id)).score, risks.score);

      final anomalies = await repo.anomalies(id);
      expect(anomalies.status, isNot('not_requested'));
      await repo.mitigations(id);
      final layers = await repo.explanations(id);
      expect(
        layers.map((l) => l.layer),
        containsAll(['deterministic', 'shap']),
      );
      final findings = await repo.findings(id);
      expect(findings, isNotEmpty);
      final report = await repo.report(id);
      expect(report.summary, isNotEmpty);
      if (health.llm != 'configured') {
        final explanation = await repo.aiExplanation(id);
        expect(explanation.source, 'deterministic');
        expect(explanation.facts, isNotEmpty);
      }

      // digital twin
      final twin = await repo.twinOptions(id);
      expect(twin.levers, isNotEmpty);
      expect(twin.summary, isNotEmpty);
      final lever = twin.levers.first;
      final change = lever.max != 0 ? lever.max / 2 : lever.min / 2;
      final whatIf = await repo.whatIf(id, {
        'changes': {lever.field: change},
        'horizon_months': twin.horizon,
        'ramp_months': twin.ramp,
      });
      expect(whatIf.indicators, isNotEmpty);
      final minimum = await repo.minimumIntervention(id, {
        'goal': {'type': 'clear_breaches'},
        'levers': [for (final l in twin.levers) l.field],
        'horizon_months': twin.horizon,
        'ramp_months': twin.ramp,
      });
      expect([
        'found',
        'already_met',
        'not_feasible',
      ], contains(minimum.status));

      // scenario and stress test
      final built = buildScenario({
        'name': 'Live check',
        'horizon_months': '12',
        'ramp_months': '2',
        'revenue_change_pct': '-5',
      });
      await repo.createScenario(id, built.params!);
      final scenario = (await repo.scenarios(id))
          .firstWhere((s) => s.name == 'Live check');
      expect(scenario.canStressTest, isTrue);
      final stress = await repo.runStressTest(id, scenario.id);
      expect(stress.baseline.length, 12);
      expect(stress.stressed.length, 12);
      expect(stress.kpis, isNotEmpty);
      expect(stress.breaches, isNotEmpty);
      expect((await repo.stressTest(stress.id)).resultHash, stress.resultHash);
      expect(
        (await repo.stressTests(id)).map((t) => t.id),
        contains(stress.id),
      );

      // edit, delete, expiry
      await repo.updateCompany(manual.id, {
        'name': 'Live manual renamed',
        'description': null,
      });
      expect((await repo.company(manual.id)).name, 'Live manual renamed');
      await repo.deleteCompany(manual.id);
      await expectLater(
        repo.company(manual.id),
        throwsA(isA<ApiException>().having((e) => e.isNotFound, 'gone', true)),
      );
      api.token = 'not-a-valid-token';
      await expectLater(repo.companies(), throwsA(isA<ApiException>()));
      expect(session.status, SessionStatus.signedOut);
    },
    skip: live.isEmpty ? 'set --dart-define=LIVE_API to run' : false,
    timeout: const Timeout(Duration(minutes: 8)),
  );
}
