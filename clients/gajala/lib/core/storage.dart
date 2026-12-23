import 'dart:convert';
import 'dart:math';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Persists the connection config (server URL + API token) encrypted, plus a
/// stable per-install session id so the server keeps conversation memory.
class Storage {
  static const _s = FlutterSecureStorage(
    aOptions: AndroidOptions(encryptedSharedPreferences: true),
  );

  static const _kUrl = 'server_url';
  static const _kToken = 'api_token';
  static const _kSession = 'session_id';
  static const _kTheme = 'theme_mode';
  static const _kFavs = 'fav_skills';
  static const _kSpeak = 'voice_speak_replies';
  static const _kVoiceName = 'voice_tts_name';
  static const _kVoiceLocale = 'voice_tts_locale';
  static const _kSelectedConversation = 'selected_conversation_id';
  static const _kSelectedConversationProject = 'selected_conversation_project';
  static const _kSelectedConversationIndependent =
      'selected_conversation_independent';

  static Future<({String? sessionId, String? project, bool independent})>
  selectedConversation() async => (
    sessionId: await _s.read(key: _kSelectedConversation),
    project: await _s.read(key: _kSelectedConversationProject),
    independent:
        (await _s.read(key: _kSelectedConversationIndependent)) == 'true',
  );

  static Future<void> setSelectedConversation(
    String sessionId,
    String? project, {
    required bool independent,
  }) async {
    await _s.write(key: _kSelectedConversation, value: sessionId);
    await _s.write(
      key: _kSelectedConversationIndependent,
      value: independent.toString(),
    );
    if (project == null || project.isEmpty) {
      await _s.delete(key: _kSelectedConversationProject);
    } else {
      await _s.write(key: _kSelectedConversationProject, value: project);
    }
  }

  static const replyVoices = ['Orus', 'Charon', 'Puck', 'Offline'];
  static Future<String> replyVoice() async {
    final saved = await _s.read(key: 'reply_voice');
    return saved == null
        ? 'Orus'
        : replyVoices.contains(saved)
        ? saved
        : 'Offline';
  }

  static Future<void> setReplyVoice(String name) {
    if (!replyVoices.contains(name)) throw ArgumentError.value(name);
    return _s.write(key: 'reply_voice', value: name);
  }

  static Future<bool> speakReplies() async =>
      (await _s.read(key: _kSpeak)) != 'false';
  static Future<void> setSpeakReplies(bool on) async =>
      _s.write(key: _kSpeak, value: on.toString());

  static Future<({String? name, String? locale})> voiceSelection() async => (
    name: await _s.read(key: _kVoiceName),
    locale: await _s.read(key: _kVoiceLocale),
  );

  static Future<void> setVoiceSelection({
    required String name,
    required String locale,
  }) async {
    await _s.write(key: _kVoiceName, value: name);
    await _s.write(key: _kVoiceLocale, value: locale);
  }

  /// Skill tiles pinned to the home screen, in display order.
  /// Preserve an intentionally empty selection across restarts.
  static Future<List<String>?> favorites() async {
    final raw = await _s.read(key: _kFavs);
    if (raw == null) return null;
    return raw.split(',').where((s) => s.isNotEmpty).toList();
  }

  static Future<void> setFavorites(List<String> names) async =>
      _s.write(key: _kFavs, value: names.join(','));

  static Future<String> themeMode() async =>
      await _s.read(key: _kTheme) ?? 'system';
  static Future<void> setThemeMode(String mode) async =>
      _s.write(key: _kTheme, value: mode);

  static Future<({String url, String token})?> loadConfig() async {
    final url = await _s.read(key: _kUrl);
    final token = await _s.read(key: _kToken);
    if (url == null || token == null || url.isEmpty || token.isEmpty)
      return null;
    return (url: url, token: token);
  }

  static Future<void> saveConfig(String url, String token) async {
    await _s.write(key: _kUrl, value: url.replaceAll(RegExp(r'/+$'), ''));
    await _s.write(key: _kToken, value: token);
  }

  static Future<void> clearConfig() async {
    await _s.delete(key: _kUrl);
    await _s.delete(key: _kToken);
  }

  /// This phone's remote-shell key: 32 random bytes, generated once and kept
  /// in secure storage. The Mac stores only its hash and lets exactly one
  /// paired device open a shell (server/db/shell_store.py).
  static Future<String> shellDeviceKey() async {
    const key = 'shell_device_key';
    var value = await _s.read(key: key);
    if (value == null || value.length < 32) {
      final r = Random.secure();
      value = base64Url.encode(List.generate(32, (_) => r.nextInt(256)));
      await _s.write(key: key, value: value);
    }
    return value;
  }

  static Future<String> sessionId() async {
    var sid = await _s.read(key: _kSession);
    if (sid == null) {
      final r = Random();
      sid =
          'app:${List.generate(8, (_) => 'abcdefghijklmnopqrstuvwxyz0123456789'[r.nextInt(36)]).join()}';
      await _s.write(key: _kSession, value: sid);
    }
    return sid;
  }
}
