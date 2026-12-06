import 'package:flutter/foundation.dart';

import '../core/api_client.dart';
import 'models.dart';

/// Two reads side by side. Both are watched from the start, so if one fails the other's failure
/// cannot surface as an unhandled error; the first error is thrown.
Future<(A, B)> both<A, B>(Future<A> a, Future<B> b) async {
  await Future.wait<void>([a, b]);
  return (await a, await b);
}

/// Every backend call the screens make. Screens never build requests themselves.
class Repository {
  Repository(this.api);

  final ApiClient api;

  /// Bumped after anything is created, changed or deleted, so lists reload.
  final ValueNotifier<int> revision = ValueNotifier(0);

  void _changed() => revision.value++;

  List<T> _items<T>(dynamic page, T Function(Json) parse) => [
    for (final item in asMaps((page as Json)['items'])) parse(item),
  ];

  Future<Health> health() async =>
      Health.fromJson(await api.get('/health', anonymous: true) as Json);

  // --- companies ---

  Future<List<Company>> companies() async => _items(
    await api.get('/companies', query: {'limit': '200'}),
    Company.fromJson,
  );

  Future<CompanyDetail> company(String id) async =>
      CompanyDetail.fromJson(await api.get('/companies/$id') as Json);

  Future<CompanyDetail> createCompany(Json body) async {
    final result = CompanyDetail.fromJson(
      await api.post('/companies', body: body) as Json,
    );
    _changed();
    return result;
  }

  Future<void> updateCompany(String id, Json body) async {
    await api.put('/companies/$id', body: body);
    _changed();
  }

  Future<void> deleteCompany(String id) async {
    await api.delete('/companies/$id');
    _changed();
  }

  /// Reads a CSV or .xlsx on the server; returns proposed figures and stores nothing.
  Future<Json> extractDocument(String id, List<int> bytes, String filename) async =>
      await api.postFile(
            '/companies/$id/documents/extract',
            bytes: bytes,
            filename: filename,
          )
          as Json;

  Future<FinancialsAdded> addFinancials(String id, Json body) async {
    final result = FinancialsAdded.fromJson(
      await api.post(
        '/companies/$id/financials',
        body: body,
        timeout: ApiClient.slowTimeout,
      ) as Json,
    );
    _changed();
    return result;
  }

  // --- analyses ---

  Future<List<Analysis>> analyses(String companyId, {int limit = 50}) async =>
      _items(
        await api.get(
          '/companies/$companyId/analyses',
          query: {'limit': '$limit'},
        ),
        Analysis.fromJson,
      );

  Future<String> startAnalysis(String companyId, Json body) async {
    final accepted =
        await api.post('/companies/$companyId/analyses', body: body) as Json;
    _changed();
    return '${accepted['analysis_id']}';
  }

  Future<Analysis> analysis(String id) async =>
      Analysis.fromJson(await api.get('/analyses/$id') as Json);

  Future<ProgressPage> progress(String id, int after) async =>
      ProgressPage.fromJson(
        await api.get(
          '/analyses/$id/progress',
          query: {'after': '$after', 'limit': '50'},
        ) as Json,
      );

  void analysisFinished() => _changed();

  Future<Risks> risks(String id) async =>
      Risks.fromJson(await api.get('/analyses/$id/risks') as Json);

  Future<Anomalies> anomalies(String id) async =>
      Anomalies.fromJson(await api.get('/analyses/$id/anomalies') as Json);

  /// Computed by the server on request; nothing is stored.
  Future<BankruptcyModels> bankruptcyModels(String id) async =>
      BankruptcyModels.fromJson(
        await api.get('/analyses/$id/bankruptcy-models') as Json,
      );

  Future<List<Mitigation>> mitigations(String id) async =>
      _items(await api.get('/analyses/$id/mitigations'), Mitigation.fromJson);

  Future<List<ExplanationLayer>> explanations(String id) async => [
    for (final l in asMaps(
      (await api.get('/analyses/$id/explanations') as Json)['layers'],
    ))
      ExplanationLayer.fromJson(l),
  ];

  Future<List<Finding>> findings(String id) async =>
      _items(await api.get('/analyses/$id/findings'), Finding.fromJson);

  /// May call the configured language model, so only an explicit tap may use it.
  Future<AiExplanation> aiExplanation(String id) async =>
      AiExplanation.fromJson(
        await api.post(
          '/analyses/$id/ai-explanation',
          timeout: ApiClient.slowTimeout,
        ) as Json,
      );

  Future<Report> report(String id) async =>
      Report.fromJson(await api.get('/analyses/$id/report') as Json);

  // --- digital twin ---

  Future<TwinOptions> twinOptions(String id) async => TwinOptions.fromJson(
    await api.get('/analyses/$id/counterfactuals') as Json,
  );

  Future<WhatIfResult> whatIf(String id, Json body) async =>
      WhatIfResult.fromJson(
        await api.post(
          '/analyses/$id/counterfactuals',
          body: body,
          timeout: ApiClient.slowTimeout,
        ) as Json,
      );

  Future<Intervention> minimumIntervention(String id, Json body) async =>
      Intervention.fromJson(
        await api.post(
          '/analyses/$id/minimum-intervention',
          body: body,
          timeout: ApiClient.slowTimeout,
        ) as Json,
      );

  // --- scenarios and stress tests ---

  Future<List<Preset>> presets() async => [
    for (final p in asMaps(await api.get('/scenarios/presets')))
      Preset.fromJson(p),
  ];

  Future<List<Scenario>> scenarios(String analysisId) async => _items(
    await api.get('/analyses/$analysisId/scenarios', query: {'limit': '200'}),
    Scenario.fromJson,
  );

  Future<void> createScenario(String analysisId, Json params) async {
    await api.post(
      '/analyses/$analysisId/scenarios',
      body: {'mode': 'params', 'params': params},
    );
    _changed();
  }

  Future<void> decideScenario(
    String scenarioId, {
    required bool confirm,
  }) async {
    await api.post('/scenarios/$scenarioId/${confirm ? 'confirm' : 'cancel'}');
    _changed();
  }

  Future<List<StressSummary>> stressTests(String analysisId) async => _items(
    await api.get('/analyses/$analysisId/stress-tests', query: {'limit': '50'}),
    StressSummary.fromJson,
  );

  Future<StressTest> runStressTest(String analysisId, String scenarioId) async {
    final result = StressTest.fromJson(
      await api.post(
        '/analyses/$analysisId/stress-tests',
        body: {'scenario_id': scenarioId},
        timeout: ApiClient.slowTimeout,
      ) as Json,
    );
    _changed();
    return result;
  }

  Future<StressTest> stressTest(String id) async =>
      StressTest.fromJson(await api.get('/stress-tests/$id') as Json);
}
