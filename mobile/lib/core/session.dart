import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../data/models.dart';
import 'api_client.dart';

/// Where the token and two preferences live. The password is never stored.
abstract class KeyValueStore {
  Future<String?> read(String key);
  Future<void> write(String key, String? value);
}

class SecureStore implements KeyValueStore {
  static const _storage = FlutterSecureStorage();

  @override
  Future<String?> read(String key) async {
    try {
      return await _storage.read(key: key);
    } catch (_) {
      return null; // unreadable storage means "signed out", not a crash
    }
  }

  @override
  Future<void> write(String key, String? value) async {
    try {
      if (value == null) {
        await _storage.delete(key: key);
      } else {
        await _storage.write(key: key, value: value);
      }
    } catch (_) {
      // The session still works in memory; it will not survive a restart.
    }
  }
}

enum SessionStatus { starting, unreachable, signedOut, signedIn }

class Session extends ChangeNotifier {
  Session({required this.api, required this.store}) {
    api.onUnauthorized = _expire;
  }

  static const _tokenKey = 'abr.token';
  static const _serverKey = 'abr.server';
  static const _themeKey = 'abr.theme';

  final ApiClient api;
  final KeyValueStore store;

  SessionStatus status = SessionStatus.starting;
  User? user;
  String? notice;
  ApiException? startError;

  /// "system", "dark" or "light".
  String theme = 'dark';

  Future<void> start() async {
    status = SessionStatus.starting;
    startError = null;
    notifyListeners();
    api.baseUrl = await store.read(_serverKey) ?? api.baseUrl;
    theme = await store.read(_themeKey) ?? theme;
    api.token = await store.read(_tokenKey);
    if (api.token == null) {
      _set(SessionStatus.signedOut);
      return;
    }
    try {
      user = User.fromJson(await api.get('/auth/me') as Map<String, dynamic>);
      _set(SessionStatus.signedIn);
    } on ApiException catch (e) {
      // A 401 already signed us out. A server that is off is not a reason to forget the login.
      if (e.status != 401) {
        startError = e;
        _set(SessionStatus.unreachable);
      }
    }
  }

  Future<void> signIn(
    String email,
    String password, {
    bool register = false,
  }) async {
    final body = await api.post(
      register ? '/auth/register' : '/auth/login',
      body: {'email': email, 'password': password},
      anonymous: true,
    );
    final token = TokenResponse.fromJson(body as Map<String, dynamic>);
    api.token = token.accessToken;
    user = token.user;
    notice = null;
    await store.write(_tokenKey, token.accessToken);
    _set(SessionStatus.signedIn);
  }

  Future<void> signOut({String? message}) async {
    api.token = null;
    user = null;
    notice = message;
    _set(SessionStatus.signedOut);
    await store.write(_tokenKey, null);
  }

  /// A token belongs to one server, so changing the address signs out.
  Future<void> setServer(String url) async {
    final next = normalizeServerUrl(url);
    if (next == api.baseUrl) return;
    api.baseUrl = next;
    await store.write(_serverKey, next);
    await signOut(message: 'Server changed. Sign in to $next.');
  }

  Future<void> setTheme(String value) async {
    theme = value;
    notifyListeners();
    await store.write(_themeKey, value);
  }

  void _expire() {
    if (status == SessionStatus.signedOut) return;
    signOut(message: 'Your session has expired. Sign in again.');
  }

  void _set(SessionStatus next) {
    status = next;
    notifyListeners();
  }
}
