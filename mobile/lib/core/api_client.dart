import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

/// Server used until the user changes it. `10.0.2.2` is the host PC seen from an Android emulator.
/// Override at build time with `--dart-define=API_BASE_URL=...`.
const defaultServerUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'http://10.0.2.2:8000',
);

const _loopbackHosts = {'localhost', '127.0.0.1', '10.0.2.2'};

/// `"http://host:8000/api/v1/"` -> `"http://host:8000"`.
String normalizeServerUrl(String input) {
  var url = input.trim();
  while (url.endsWith('/')) {
    url = url.substring(0, url.length - 1);
  }
  if (url.endsWith('/api/v1')) {
    url = url.substring(0, url.length - '/api/v1'.length);
  }
  return url;
}

/// A reason the address cannot be used, or null. Plain HTTP carries the password and the token in
/// the clear, so a release build allows it only to this device or the host of an emulator.
String? serverUrlProblem(String input, {bool allowAnyHttp = !kReleaseMode}) {
  final uri = Uri.tryParse(normalizeServerUrl(input));
  if (uri == null ||
      !(uri.isScheme('http') || uri.isScheme('https')) ||
      uri.host.isEmpty) {
    return 'Enter an address such as http://192.168.1.10:8000';
  }
  if (uri.isScheme('http') &&
      !allowAnyHttp &&
      !_loopbackHosts.contains(uri.host)) {
    return 'This release build needs https. Plain http works only for 127.0.0.1 (USB) '
        'or 10.0.2.2 (emulator).';
  }
  return null;
}

/// The backend's `{"error": {code, message, details}}`, or a connection problem (status 0).
class ApiException implements Exception {
  ApiException(this.status, this.code, this.message, [this.details = const {}]);

  final int status;
  final String code;
  final String message;
  final Map<String, dynamic> details;

  bool get isConnection => status == 0;
  bool get isNotFound => status == 404;

  /// Whether trying the same read again could succeed.
  bool get retryable => status == 0 || status == 429 || status >= 500;

  /// Field messages of a 422: request-shape errors carry `msg`, data rules carry `detail`.
  List<String> get fieldProblems {
    final errors = details['errors'];
    if (errors is! List) return const [];
    return [
      for (final e in errors)
        if (e is Map)
          () {
            final loc = e['loc'] is List
                ? (e['loc'] as List).where((p) => p != 'body').join('.')
                : '';
            final msg = '${e['msg'] ?? e['detail'] ?? 'invalid'}';
            return loc.isEmpty ? msg : '$loc: $msg';
          }(),
    ];
  }

  String describe() {
    switch (code) {
      case 'VALIDATION_ERROR':
        final problems = fieldProblems;
        return problems.isEmpty
            ? message
            : '$message (${problems.take(3).join('; ')})';
      case 'DATA_COVERAGE_LOW':
        final missing = details['missing'];
        return missing is List && missing.isNotEmpty
            ? '$message (missing: ${missing.join(', ')})'
            : message;
      case 'RATE_LIMITED':
        final wait = details['retry_after_seconds'];
        return wait is num
            ? '$message Try again in ${wait.ceil()} s.'
            : message;
      case 'INTERNAL_ERROR':
        final id = details['correlation_id'];
        return id == null ? message : '$message (reference $id)';
      default:
        return message;
    }
  }

  @override
  String toString() => describe();
}

class ApiClient {
  ApiClient({http.Client? client, this.baseUrl = defaultServerUrl})
    : _http = client ?? http.Client();

  final http.Client _http;
  String baseUrl;
  String? token;

  /// Called when an authenticated request is refused: the session has expired.
  void Function()? onUnauthorized;

  static const _timeout = Duration(seconds: 20);
  static const slowTimeout = Duration(seconds: 120);

  Future<dynamic> get(
    String path, {
    Map<String, String>? query,
    bool anonymous = false,
  }) => _send('GET', path, query: query, anonymous: anonymous);

  Future<dynamic> post(
    String path, {
    Object? body,
    bool anonymous = false,
    Duration? timeout,
  }) => _send('POST', path, body: body, anonymous: anonymous, timeout: timeout);

  /// Sends one file as multipart form data (field `file`).
  Future<dynamic> postFile(
    String path, {
    required List<int> bytes,
    required String filename,
  }) => _send(
    'POST',
    path,
    fileBytes: bytes,
    fileName: filename,
    timeout: slowTimeout,
  );

  Future<dynamic> put(String path, {Object? body}) =>
      _send('PUT', path, body: body);

  Future<dynamic> delete(String path) => _send('DELETE', path);

  /// Nothing is retried here: repeating a POST could create a duplicate company or analysis.
  Future<dynamic> _send(
    String method,
    String path, {
    Object? body,
    Map<String, String>? query,
    bool anonymous = false,
    Duration? timeout,
    List<int>? fileBytes,
    String? fileName,
  }) async {
    final problem = serverUrlProblem(baseUrl);
    if (problem != null) throw ApiException(0, 'BAD_SERVER_URL', problem);
    final uri = Uri.parse('$baseUrl/api/v1$path')
        .replace(queryParameters: query);
    final http.BaseRequest request;
    if (fileBytes != null) {
      request = http.MultipartRequest(method, uri)
        ..files.add(
          http.MultipartFile.fromBytes(
            'file',
            fileBytes,
            filename: fileName ?? 'upload',
          ),
        );
    } else {
      request = http.Request(method, uri);
    }
    request.headers['Accept'] = 'application/json';
    if (!anonymous && token != null) {
      request.headers['Authorization'] = 'Bearer $token';
    }
    if (body != null && request is http.Request) {
      request.headers['Content-Type'] = 'application/json';
      request.body = jsonEncode(body);
    }

    final http.Response response;
    try {
      response = await http.Response.fromStream(
        await _http.send(request).timeout(timeout ?? _timeout),
      ).timeout(timeout ?? _timeout);
    } on TimeoutException {
      throw ApiException(0, 'TIMEOUT', 'The server did not answer in time.');
    } on SocketException {
      throw _unreachable();
    } on http.ClientException {
      throw _unreachable();
    } on HandshakeException {
      throw ApiException(
        0,
        'TLS_ERROR',
        'The secure connection to the server failed.',
      );
    }

    if (response.statusCode == 204) return null;
    dynamic data;
    try {
      final text = utf8.decode(response.bodyBytes);
      data = text.isEmpty ? null : jsonDecode(text);
    } on FormatException {
      data = null;
      if (response.statusCode < 400) {
        throw ApiException(
          response.statusCode,
          'BAD_RESPONSE',
          'The server did not send JSON. Check the server address.',
        );
      }
    }

    if (response.statusCode >= 400) {
      final envelope = data is Map && data['error'] is Map
          ? data['error'] as Map
          : const {};
      final error = ApiException(
        response.statusCode,
        '${envelope['code'] ?? 'HTTP_${response.statusCode}'}',
        '${envelope['message'] ?? (response.statusCode >= 500 ? 'The server returned an error.' : 'Request failed (${response.statusCode}).')}',
        envelope['details'] is Map
            ? Map<String, dynamic>.from(envelope['details'] as Map)
            : const {},
      );
      if (response.statusCode == 401 && !anonymous) onUnauthorized?.call();
      throw error;
    }
    return data;
  }

  ApiException _unreachable() => ApiException(
    0,
    'NETWORK_ERROR',
    'Cannot reach the server at $baseUrl. Check that the backend is running and the address is right.',
  );
}
