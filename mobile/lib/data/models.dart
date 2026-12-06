// Typed views of the backend responses (backend/app/schemas). Nullable in the schema means
// nullable here: a missing value stays missing and is never turned into zero.

typedef Json = Map<String, dynamic>;

double? asDouble(Object? v) => v is num ? v.toDouble() : null;
int? asInt(Object? v) => v is num ? v.toInt() : null;
String? asString(Object? v) => v is String ? v : null;

/// The backend sends "" or null when it assigns no category.
String? asCategory(Object? v) => v is String && v.isNotEmpty ? v : null;
Json asMap(Object? v) =>
    v is Map ? Map<String, dynamic>.from(v) : <String, dynamic>{};
List<Json> asMaps(Object? v) => v is List
    ? [
        for (final e in v)
          if (e is Map) Map<String, dynamic>.from(e),
      ]
    : <Json>[];
List<String> asStrings(Object? v) =>
    v is List ? [for (final e in v) '$e'] : <String>[];
Map<String, double> asNumbers(Object? v) => {
  for (final e in asMap(v).entries)
    if (e.value is num) e.key: (e.value as num).toDouble(),
};

/// Where a score could lie given the indicators left out (risk-engine.md section 1c).
class PossibleRange {
  PossibleRange.fromJson(Json j)
    : low = asDouble(j['low']),
      high = asDouble(j['high']),
      lowCategory = '${j['low_category']}',
      highCategory = '${j['high_category']}',
      determined = j['category_determined'] == true,
      leftOut = asInt(j['indicators_left_out']) ?? 0;
  final double? low, high;
  final String lowCategory, highCategory;
  final bool determined;
  final int leftOut;

  static PossibleRange? of(Object? v) =>
      v is Map ? PossibleRange.fromJson(asMap(v)) : null;
}

class User {
  User.fromJson(Json j)
    : id = '${j['id']}',
      email = '${j['email']}',
      role = '${j['role']}',
      createdAt = asString(j['created_at']);
  final String id, email, role;
  final String? createdAt;
}

class TokenResponse {
  TokenResponse.fromJson(Json j)
    : accessToken = j['access_token'] as String,
      user = User.fromJson(asMap(j['user']));
  final String accessToken;
  final User user;
}

class Health {
  Health.fromJson(Json j)
    : status = '${j['status']}',
      db = j['db'] == true,
      llm = '${j['llm']}',
      version = '${j['version']}';
  final String status, llm, version;
  final bool db;
}

class Company {
  Company.fromJson(Json j)
    : id = '${j['id']}',
      name = '${j['name']}',
      sector = '${j['sector']}',
      currency = '${j['currency']}',
      dataOrigin = '${j['data_origin']}',
      createdAt = asString(j['created_at']);
  final String id, name, sector, currency, dataOrigin;
  final String? createdAt;
  bool get isSynthetic => dataOrigin == 'synthetic';
}

class Coverage {
  Coverage.fromJson(Json j)
    : requiredPct = asDouble(j['required_pct']),
      optionalPct = asDouble(j['optional_pct']),
      missingRequired = asStrings(j['missing_required']),
      warnings = asStrings(j['warnings']);
  final double? requiredPct, optionalPct;
  final List<String> missingRequired, warnings;
}

class Period {
  Period.fromJson(Json j)
    : start = '${j['period_start']}',
      end = '${j['period_end']}',
      frequency = '${j['frequency']}',
      source = '${j['source']}';
  final String start, end, frequency, source;
}

class CompanyDetail extends Company {
  CompanyDetail.fromJson(super.j)
    : description = asString(j['description']),
      periods = [for (final p in asMaps(j['periods'])) Period.fromJson(p)],
      periodCount = asInt(j['period_count']) ?? 0,
      coverage = j['coverage_report'] == null
          ? null
          : Coverage.fromJson(asMap(j['coverage_report'])),
      super.fromJson();
  final String? description;
  final List<Period> periods;
  final int periodCount;
  final Coverage? coverage;
}

class FinancialsAdded {
  FinancialsAdded.fromJson(Json j)
    : added = asInt(j['periods_added']) ?? 0,
      total = asInt(j['period_count']) ?? 0,
      coverage = Coverage.fromJson(asMap(j['coverage_report']));
  final int added, total;
  final Coverage coverage;
}

class Analysis {
  Analysis.fromJson(Json j)
    : id = '${j['id']}',
      companyId = '${j['company_id']}',
      status = '${j['status']}',
      score = asDouble(j['composite_score']),
      severity = asCategory(j['severity']),
      range = PossibleRange.of(j['possible_range']),
      engineVersion = asString(j['engine_version']),
      registryVersion = asString(j['registry_version']),
      startedAt = asString(j['started_at']),
      finishedAt = asString(j['finished_at']),
      error = j['error'] == null ? null : asMap(j['error']),
      pendingScenarioId = asString(j['pending_scenario_id']),
      leftOut =
          (asInt(j['indicators_missing_history']) ?? 0) +
          (asInt(j['indicators_missing_input']) ?? 0);

  final String id, companyId, status;
  final double? score;
  final PossibleRange? range;
  final String? severity,
      engineVersion,
      registryVersion,
      startedAt,
      finishedAt,
      pendingScenarioId;
  final Json? error;

  /// Indicators left out of the scores for lack of data.
  final int leftOut;

  bool get hasResults => status == 'completed' || status == 'needs_review';
  bool get isActive => status == 'pending' || status == 'running';
}

class MetricScore {
  MetricScore.fromJson(Json j)
    : formulaId = '${j['formula_id']}',
      value = asDouble(j['value']),
      score = asDouble(j['score']),
      contribution = asDouble(j['contribution']);
  final String formulaId;
  final double? value, score, contribution;
}

class Dimension {
  Dimension.fromJson(this.name, Json j)
    : score = asDouble(j['score']),
      severity = asCategory(j['severity']),
      range = PossibleRange.of(j['possible_range']),
      metrics = [for (final m in asMaps(j['metrics'])) MetricScore.fromJson(m)];
  final String name;
  final double? score;
  final PossibleRange? range;
  final String? severity;
  final List<MetricScore> metrics;
}

class RiskFactor {
  RiskFactor.fromJson(Json j)
    : dimension = '${j['dimension']}',
      factor = '${j['factor']}',
      formulaId = asString(j['formula_id']),
      value = asDouble(j['value']),
      score = asDouble(j['score']),
      severity = asCategory(j['severity']),
      explanation = asString(j['explanation']);
  final String dimension, factor;
  final String? formulaId, severity, explanation;
  final double? value, score;
}

/// A dimension whose indicators were partly or wholly left out for lack of data.
class CoverageGap {
  CoverageGap(this.dimension, this.scored, this.total, this.missing);
  final String dimension;
  final int? scored, total;
  final List<({String name, String reason})> missing;
}

class Risks {
  Risks.fromJson(Json j)
    : detailAvailable = j['detail_available'] != false,
      dimensions = [
        for (final e in asMap(j['dimensions']).entries)
          Dimension.fromJson(e.key, asMap(e.value)),
      ]..sort((a, b) => (b.score ?? -1).compareTo(a.score ?? -1)),
      score = asDouble(asMap(j['composite'])['score']),
      severity = asCategory(asMap(j['composite'])['severity']),
      range = PossibleRange.of(asMap(j['composite'])['possible_range']),
      weights = asNumbers(asMap(j['composite'])['weights_used']),
      weightsVersion = asString(asMap(j['composite'])['weights_version']),
      contributions = asNumbers(asMap(j['composite'])['contributions']),
      sensitivity = asMaps(
        asMap(asMap(j['composite'])['sensitivity'])['per_weight'],
      ),
      scoreRange = asDouble(
        asMap(asMap(j['composite'])['sensitivity'])['score_range'],
      ),
      factors = [for (final f in asMaps(j['factors'])) RiskFactor.fromJson(f)],
      gaps = [
        for (final e in asMap(j['coverage']).entries)
          if ([
                ...asMaps(asMap(e.value)['insufficient_history']),
                ...asMaps(asMap(e.value)['missing_input']),
              ]
              case final missing when missing.isNotEmpty)
            CoverageGap(
              e.key,
              asInt(asMap(e.value)['scored']),
              asInt(asMap(e.value)['total']),
              [
                for (final m in missing)
                  (name: '${m['name']}', reason: '${m['reason']}'),
              ],
            ),
      ];

  final bool detailAvailable;
  final List<Dimension> dimensions;
  final double? score, scoreRange;
  final PossibleRange? range;
  final String? severity, weightsVersion;
  final Map<String, double> weights, contributions;
  final List<Json> sensitivity;
  final List<RiskFactor> factors;
  final List<CoverageGap> gaps;

  /// Weighted dimensions that have no score for this company.
  List<String> get notScored => [
    for (final name in weights.keys)
      if (!dimensions.any((d) => d.name == name)) name,
  ];
}

class Anomaly {
  Anomaly.fromJson(Json j)
    : period = '${j['period']}',
      score = asDouble(j['score']),
      topDrivers = asMaps(j['top_drivers']),
      explainer = asString(j['explainer']);
  final String period;
  final double? score;
  final List<Json> topDrivers;
  final String? explainer;
}

class Anomalies {
  Anomalies.fromJson(Json j)
    : enabled = j['enabled'] == true,
      status = asString(j['status']) ?? 'not_requested',
      reason = asString(j['reason']),
      items = [for (final a in asMaps(j['items'])) Anomaly.fromJson(a)],
      unscored = asMaps(asMap(j['run'])['unscored_periods']).length;
  final bool enabled;
  final String status;
  final String? reason;
  final List<Anomaly> items;
  final int unscored;
}

/// One experimental supervised model's own output. The score is not a probability.
class BankruptcyModel {
  BankruptcyModel.fromJson(Json j)
    : name = '${j['name']}',
      chosen = j['chosen'] == true,
      // anything but a complete scored answer is unavailable, never "not flagged"
      scored = j['status'] == 'scored' && j['flagged'] is bool,
      flagged = j['flagged'] == true,
      score = asDouble(j['model_score']),
      threshold = asDouble(j['flag_threshold']),
      recall = asDouble(j['recall']),
      precision = asDouble(j['precision']),
      error = asString(j['error']);
  final String name;
  final bool chosen, scored, flagged;
  final double? score, threshold, recall, precision;
  final String? error;
}

/// The supervised bankruptcy-filing models, separate from the risk score and anomaly detection.
class BankruptcyModels {
  BankruptcyModels.fromJson(Json j)
    : status = asString(j['status']) ?? 'unavailable',
      task = asString(j['task']) ?? '',
      reason = asString(j['reason']) ?? '',
      missingInputs = asStrings(j['missing_inputs']),
      periodEnd = asString(j['period_end']) ?? '',
      warnings = asStrings(j['warnings']),
      limitations = asStrings(j['limitations']),
      models = [
        for (final m in asMaps(j['models'])) BankruptcyModel.fromJson(m),
      ];
  final String status, task, reason, periodEnd;
  final List<String> missingInputs, warnings, limitations;
  final List<BankruptcyModel> models;
}

class Mitigation {
  Mitigation.fromJson(Json j)
    : action = '${j['action']}',
      riskAddressed = '${j['risk_addressed']}',
      expectedEffect = '${j['expected_effect']}',
      assumptions = asStrings(j['assumptions']),
      tradeOffs = asStrings(j['trade_offs']),
      confidence = asDouble(j['confidence']),
      verified = j['verified_numbers'] == true;
  final String action, riskAddressed, expectedEffect;
  final List<String> assumptions, tradeOffs;
  final double? confidence;
  final bool verified;
}

class Preset {
  Preset.fromJson(Json j)
    : id = '${j['preset_id']}',
      name = '${j['name']}',
      description = '${j['description']}',
      params = asMap(j['params']);
  final String id, name, description;
  final Json params;
}

class Scenario {
  Scenario.fromJson(Json j)
    : id = '${j['id']}',
      name = asString(j['name']),
      type = '${j['type']}',
      status = '${j['status']}',
      params = asMap(j['params']),
      clamped = asStrings(j['clamped']),
      notes = asStrings(j['mapping_notes']),
      sourceText = asString(j['source_text']),
      createdAt = asString(j['created_at']);
  final String id, type, status;
  final String? name, sourceText, createdAt;
  final Json params;
  final List<String> clamped, notes;

  String get title {
    final text = name?.trim() ?? '';
    if (text.isEmpty) return 'Scenario ${id.substring(0, 8)}';
    return text[0].toUpperCase() + text.substring(1).replaceAll('_', ' ');
  }

  bool get canStressTest => status == 'validated';
}

class StressSummary {
  StressSummary.fromJson(Json j)
    : id = '${j['id']}',
      scenarioName = '${j['scenario_name']}',
      horizon = asInt(j['horizon_months']),
      breached = asStrings(j['breached_rules']),
      rulesEvaluated = asInt(j['rules_evaluated']) ?? 0,
      createdAt = asString(j['created_at']);
  final String id, scenarioName;
  final int? horizon;
  final List<String> breached;
  final int rulesEvaluated;
  final String? createdAt;
}

class TrajectoryPoint {
  TrajectoryPoint.fromJson(Json j)
    : periodEnd = '${j['period_end']}',
      revenue = asDouble(j['revenue']),
      ebitda = asDouble(j['ebitda']),
      cash = asDouble(j['cash']),
      debt = asDouble(j['debt']);
  final String periodEnd;
  final double? revenue, ebitda, cash, debt;
}

class KpiImpact {
  KpiImpact.fromJson(Json j)
    : metric = '${j['metric']}',
      scope = '${j['scope']}',
      unit = asString(j['unit']),
      baseline = asDouble(j['baseline']),
      stressed = asDouble(j['stressed']),
      delta = asDouble(j['delta_absolute']),
      deltaFraction = asDouble(j['delta_pct']);
  final String metric, scope;
  final String? unit;
  final double? baseline, stressed, delta, deltaFraction;
}

class Breach {
  Breach.fromJson(Json j)
    : rule = '${j['rule']}',
      metric = '${j['metric']}',
      status = '${j['status']}',
      reason = asString(j['reason']),
      threshold = asDouble(j['threshold']),
      observed = asDouble(j['observed']),
      periods = j['periods'] is List ? (j['periods'] as List).length : 0;
  final String rule, metric, status;
  final String? reason;
  final double? threshold, observed;
  final int periods;
}

class StressTest {
  StressTest.fromJson(Json j)
    : id = '${j['id']}',
      scenarioName = '${j['scenario_name']}',
      horizon = asInt(j['horizon_months']),
      baseline = [
        for (final p in asMaps(asMap(j['baseline'])['trajectory']))
          TrajectoryPoint.fromJson(p),
      ],
      stressed = [
        for (final p in asMaps(asMap(j['stressed'])['trajectory']))
          TrajectoryPoint.fromJson(p),
      ],
      kpis = [
        for (final k in asMaps(j['kpi_comparison'])) KpiImpact.fromJson(k),
      ],
      breaches = [for (final b in asMaps(j['breaches'])) Breach.fromJson(b)],
      bridge = [
        for (final w in asMaps(j['waterfall']))
          (component: '${w['component']}', delta: asDouble(w['delta_ebitda'])),
      ],
      residual = asDouble(j['interaction_residual']),
      notes = [for (final v in asMap(j['notes']).values) '$v'],
      resultHash = '${j['result_hash']}',
      createdAt = asString(j['created_at']);

  final String id, scenarioName, resultHash;
  final int? horizon;
  final List<TrajectoryPoint> baseline, stressed;
  final List<KpiImpact> kpis;
  final List<Breach> breaches;
  final List<({String component, double? delta})> bridge;
  final double? residual;
  final List<String> notes;
  final String? createdAt;
}

class Lever {
  Lever.fromJson(Json j)
    : field = '${j['field']}',
      label = '${j['label']}',
      unit = '${j['unit']}',
      meaning = '${j['meaning']}',
      min = asDouble(j['minimum']) ?? 0,
      max = asDouble(j['maximum']) ?? 0;
  final String field, label, unit, meaning;
  final double min, max;
}

/// The digital twin's unchanged simulation and what may be changed in it.
class TwinOptions {
  TwinOptions.fromJson(Json j)
    : levers = [for (final l in asMaps(j['levers'])) Lever.fromJson(l)],
      horizon = asInt(j['horizon_months']) ?? 12,
      minHorizon = asInt(j['min_horizon_months']) ?? 1,
      maxHorizon = asInt(j['max_horizon_months']) ?? 36,
      ramp = asInt(j['default_ramp_months']) ?? 0,
      currency = '${j['currency']}',
      breaches = asStrings(j['baseline_breaches']),
      summary = {
        for (final e in asMap(j['baseline_summary']).entries)
          e.key: asDouble(e.value),
      };
  final List<Lever> levers;
  final int horizon, minHorizon, maxHorizon, ramp;
  final String currency;
  final List<String> breaches;
  final Map<String, double?> summary;
}

class WhatIfResult {
  WhatIfResult.fromJson(Json j)
    : label = '${j['label']}',
      scoreNote = '${j['score_note']}',
      horizon = asInt(j['horizon_months']),
      changes = [
        for (final c in asMaps(j['changes']))
          (
            label: '${c['label']}',
            unit: '${c['unit']}',
            value: asDouble(c['value']),
          ),
      ],
      indicators = [
        for (final i in asMaps(j['indicators']))
          (
            metric: '${i['metric']}',
            scope: '${i['scope']}',
            unit: asString(i['unit']),
            baseline: asDouble(i['baseline']),
            simulated: asDouble(i['simulated']),
          ),
      ],
      warnings = [
        for (final w in asMaps(j['warnings']))
          (
            rule: '${w['rule']}',
            baseline: '${w['baseline_status']}',
            simulated: '${w['simulated_status']}',
          ),
      ];
  final String label, scoreNote;
  final int? horizon;
  final List<({String label, String unit, double? value})> changes;
  final List<
    ({
      String metric,
      String scope,
      String? unit,
      double? baseline,
      double? simulated,
    })
  >
  indicators;
  final List<({String rule, String baseline, String simulated})> warnings;
}

class Intervention {
  Intervention.fromJson(Json j)
    : status = '${j['status']}',
      explanation = '${j['explanation']}',
      methodNote = '${j['method_note']}',
      comparison = j['comparison'] == null
          ? null
          : WhatIfResult.fromJson(asMap(j['comparison']));
  final String status, explanation, methodNote;
  final WhatIfResult? comparison;
}

class Report {
  Report.fromJson(Json j)
    : status = '${j['status']}',
      summary = '${j['summary']}',
      sections = [
        for (final s in asMaps(j['sections']))
          (title: '${s['title']}', body: '${s['body_md']}'),
      ],
      disclaimers = asStrings(j['disclaimers']);
  final String status, summary;
  final List<({String title, String body})> sections;
  final List<String> disclaimers;
}

class ExplanationLayer {
  ExplanationLayer.fromJson(Json j)
    : layer = '${j['layer']}',
      payload = asMap(j['payload']),
      caveats = asStrings(j['caveats']);
  final String layer;
  final Json payload;
  final List<String> caveats;
}

class Finding {
  Finding.fromJson(Json j)
    : agent = '${j['agent']}',
      dataStatus = '${j['data_status']}',
      severity = asCategory(j['severity']),
      coverage = asDouble(j['data_coverage']),
      summary = '${j['summary']}',
      commentary = asString(j['ai_commentary']),
      commentaryNote = asString(j['ai_commentary_note']),
      evidence = asMaps(j['evidence']),
      unavailable = asMaps(j['unavailable']);
  final String agent, dataStatus, summary;
  final String? severity, commentary, commentaryNote;
  final double? coverage;
  final List<Json> evidence, unavailable;
}

class AiExplanation {
  AiExplanation.fromJson(Json j)
    : source = '${j['source']}',
      fallbackReason = asString(j['fallback_reason']),
      facts = asStrings(j['facts']),
      sections = [
        for (final s in asMaps(j['sections']))
          (key: '${s['key']}', title: '${s['title']}', body: '${s['body']}'),
      ],
      items = asMaps(j['items']),
      omittedItems = asInt(j['omitted_items']) ?? 0,
      unavailable = asStrings(j['unavailable']),
      disclaimer = '${j['disclaimer']}';
  final String source, disclaimer;
  final String? fallbackReason;
  final List<String> facts, unavailable;
  final List<({String key, String title, String body})> sections;
  final List<Json> items;
  final int omittedItems;
}

class ProgressPage {
  ProgressPage.fromJson(Json j)
    : events = asMaps(j['events']),
      lastSeq = asInt(j['last_seq']),
      status = asString(j['status']),
      terminal = j['terminal'] == true;
  final List<Json> events;
  final int? lastSeq;
  final String? status;
  final bool terminal;
}
