import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';
import 'package:dio/dio.dart';
import 'diff.dart';
import 'models.dart';

/// Turns Dio's verbose exceptions into a clear, human message.
String friendlyError(Object e) {
  if (e is DioException) {
    final code = e.response?.statusCode;
    if (code == 401) return 'Bad API token (401) — re-check the token';
    if (code != null) {
      final data = e.response?.data;
      final detail = data is Map ? data['detail']?.toString() : null;
      return detail?.isNotEmpty == true ? detail! : 'Server error $code';
    }
    switch (e.type) {
      case DioExceptionType.connectionTimeout:
      case DioExceptionType.receiveTimeout:
      case DioExceptionType.sendTimeout:
        return 'Timed out reaching the server';
      case DioExceptionType.connectionError:
        return "Can't reach the server — check the URL and that Tailscale is ON on your phone";
      case DioExceptionType.badCertificate:
        return 'TLS certificate error';
      default:
        return 'Network error: ${e.message ?? e.type.name}';
    }
  }
  return e.toString();
}

/// Talks to the Code-as-a-Chat server: the conversational /run path (Gajala
/// text) and the structured /api/* v2 endpoints (dashboard data).
class GajalaApi {
  final Dio _dio;
  final String token;

  GajalaApi(String baseUrl, this.token)
    : _dio = Dio(
        BaseOptions(
          baseUrl: baseUrl.replaceAll(RegExp(r'/+$'), ''),
          connectTimeout: const Duration(seconds: 15),
          receiveTimeout: const Duration(minutes: 10),
          headers: {'X-API-Token': token},
        ),
      );

  Future<Uint8List?> speech(String voice, String text, String? runId, CancelToken cancel) async {
    final r = await _dio.post<List<int>>('/api/voice/speech',
      data: {'voice': voice, 'text': text, 'run_id': runId},
      options: Options(responseType: ResponseType.bytes, followRedirects: false,
        receiveTimeout: const Duration(seconds: 8)),
      cancelToken: cancel);
    if (r.statusCode != 200 || r.headers.value('content-type') != 'audio/wav' ||
        r.data == null || r.data!.length > 3000000 || r.data!.length < 44) return null;
    return Uint8List.fromList(r.data!);
  }

  String _skillPath(String path) {
    if (!path.startsWith('/api/') ||
        path.contains('..') ||
        path.contains('://')) {
      throw ArgumentError('Expected an API path');
    }
    return path;
  }

  Future<List<Map<String, dynamic>>> phoneInbox() async {
    final response = await _dio.get('/api/phone/inbox');
    return List<Map<String, dynamic>>.from(response.data['files'] as List);
  }

  Future<String> attachPhoneFile(String id) async {
    final response = await _dio.post('/api/phone/inbox/$id/attachment');
    return response.data['path'] as String;
  }

  Future<Map<String, dynamic>> sendPhoneFile({
    required String id,
    required String name,
    required File file,
    required CancelToken cancel,
    required ProgressCallback progress,
  }) async {
    final size = await file.length();
    final response = await _dio.put(
      '/api/phone/inbox/$id',
      queryParameters: {'name': name},
      data: file.openRead(),
      options: Options(
        contentType: 'application/octet-stream',
        headers: {Headers.contentLengthHeader: size},
        followRedirects: false,
        sendTimeout: const Duration(minutes: 15),
      ),
      cancelToken: cancel,
      onSendProgress: progress,
    );
    final receipt = Map<String, dynamic>.from(response.data);
    if (receipt['id'] != id || receipt['name'] != name ||
        receipt['size'] != size || receipt['path'] is! String) {
      throw const FormatException('The Mac did not confirm the transferred file.');
    }
    return receipt;
  }

  Future<Map<String, dynamic>> getSkillData(
    String path, {
    Map<String, dynamic>? queryParameters,
  }) async => Map<String, dynamic>.from(
    (await _dio.get(_skillPath(path), queryParameters: queryParameters)).data,
  );
  Future<Map<String, dynamic>> postSkillAction(
    String path,
    Map<String, dynamic> data,
  ) async => Map<String, dynamic>.from(
    (await _dio.post(_skillPath(path), data: data)).data,
  );
  Future<Map<String, dynamic>> patchSkillAction(
    String path,
    Map<String, dynamic> data,
  ) async => Map<String, dynamic>.from(
    (await _dio.patch(_skillPath(path), data: data)).data,
  );
  Future<Map<String, dynamic>> libraryFiles(String path, String? project) =>
      getSkillData(
        '/api/library/files',
        queryParameters: {
          'path': path,
          if (project != null) 'project': project,
        },
      );
  Future<Map<String, dynamic>> shareLibraryFile(String path, String? project) =>
      postSkillAction('/api/library/files/share', {
        'path': path,
        'project': project,
      });
  Future<Map<String, dynamic>> librarySessions(
    String engine,
    String? project,
  ) => getSkillData(
    '/api/library/sessions',
    queryParameters: {
      'engine': engine,
      if (project != null) 'project': project,
    },
  );
  Future<Map<String, dynamic>> librarySession(String id, String engine) =>
      getSkillData(
        '/api/library/sessions/detail',
        queryParameters: {'id': id, 'engine': engine},
      );
  Future<Map<String, dynamic>> continueLibrarySession(
    String id,
    String engine,
    String? project, {
    String? clientId,
  }) => postSkillAction('/api/library/sessions/continue', {
    'id': id,
    'engine': engine,
    'client_id': clientId,
  });

  // ── health / connection test ──────────────────────────────────────────────
  static Future<bool> ping(String baseUrl) async {
    try {
      final d = Dio();
      final r = await d.get(
        '${baseUrl.replaceAll(RegExp(r'/+$'), '')}/health',
        options: Options(receiveTimeout: const Duration(seconds: 8)),
      );
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  // ── skills (dashboard manifest) ─────────────────────────────────────────────
  Future<List<Skill>> skills() async {
    final r = await _dio.get('/skills');
    final list = (r.data['skills'] as List)
        .map((e) => Skill.fromJson(e))
        .toList();
    return list.where((s) => s.name != 'shell' && s.name != 'memory').toList();
  }

  Future<Map<String, dynamic>> toggleSkill(
    String skillName,
    bool enabled,
  ) async {
    final r = await _dio.post('/skills/$skillName', data: {'enabled': enabled});
    return Map<String, dynamic>.from(r.data);
  }

  // ── chat (Gajala, conversational) ───────────────────────────────────────────
  Future<List<ChatMessage>> chatHistory(
    String sessionId, {
    int limit = 50,
  }) async {
    final r = await _dio.get(
      '/api/chat',
      queryParameters: {'session_id': sessionId, 'limit': limit},
    );
    return (r.data['turns'] as List)
        .map(
          (t) => ChatMessage(
            t['role'] == 'user' ? 'user' : 'bot',
            t['content']?.toString() ?? '',
            // Restored history keeps its link to the agent's trace, so you can
            // still see what a reply did after an app restart.
            runId: t['run_id']?.toString(),
            localRequestId: t['local_request_id']?.toString(),
            messageId: (t['id'] as num?)?.toInt(),
            replyToMessageId: (t['reply_to_message_id'] as num?)?.toInt(),
            replyToContent: t['reply_to_content']?.toString(),
            replyToRole: t['reply_to_role']?.toString(),
          ),
        )
        .toList();
  }

  Future<List<Map<String, dynamic>>> conversations(String clientId) async {
    final r = await _dio.get(
      '/api/conversations',
      queryParameters: {'client_id': clientId},
    );
    return (r.data['items'] as List)
        .map((e) => Map<String, dynamic>.from(e as Map))
        .toList();
  }

  Future<Map<String, dynamic>> createConversation(
    String clientId,
    String title,
    String? project,
  ) async {
    final r = await _dio.post(
      '/api/conversations',
      data: {
        'client_id': clientId,
        'title': title,
        if (project != null && project.isNotEmpty) 'project': project,
      },
    );
    return Map<String, dynamic>.from(r.data);
  }

  /// Stores a transcript created entirely on the phone. This endpoint only
  /// appends history; it never routes the text to an agent or executes it.
  Future<void> storeLocalChatTurn(
    String sessionId,
    String requestId,
    List<Map<String, String>> messages,
  ) async {
    await _dio.post(
      '/api/chat/local-turn',
      data: {
        'session_id': sessionId,
        'request_id': requestId,
        'messages': messages,
      },
    );
  }

  Future<String> run(
    String command,
    String prompt,
    String sessionId, {
    bool notify = false,
    String? project,
  }) async {
    final r = await _dio.post(
      '/run',
      data: {
        'command': command,
        'prompt': prompt,
        'session_id': sessionId,
        // The thread owns its project, so state it rather than relying on a
        // mutable server-side global that another screen could have moved.
        if (project != null && project.isNotEmpty) 'project': project,
        // Ask the server to push a completion notification; the app suppresses it
        // when we're still foregrounded on this chat.
        'notify': notify,
      },
    );
    return r.data['result']?.toString() ?? '(no result)';
  }

  /// Streaming variant of [run]: yields NDJSON progress frames as the agent
  /// works — {"type":"step","label":...} while tools run, then a terminal
  /// {"type":"final","result":...} (or {"type":"error","message":...}). Lets the
  /// chat show live steps instead of one silent wait.
  Stream<Map<String, dynamic>> runStream(
    String command,
    String prompt,
    String sessionId, {
    bool notify = false,
    String? project,
    String? requestId,
    String? continueTaskId,
    int? replyToMessageId,
  }) async* {
    final resp = await _dio.post<ResponseBody>(
      '/run/stream',
      data: {
        'command': command,
        'prompt': prompt,
        'session_id': sessionId,
        if (project != null && project.isNotEmpty) 'project': project,
        if (requestId != null && requestId.isNotEmpty) 'request_id': requestId,
        if (continueTaskId != null && continueTaskId.isNotEmpty)
          'continue_task_id': continueTaskId,
        if (replyToMessageId != null) 'reply_to_message_id': replyToMessageId,
        'notify': notify,
      },
      options: Options(responseType: ResponseType.stream),
    );
    final byteStream = resp.data!.stream;
    var buffer = '';
    await for (final Uint8List chunk in byteStream) {
      buffer += utf8.decode(chunk, allowMalformed: true);
      int nl;
      while ((nl = buffer.indexOf('\n')) >= 0) {
        final line = buffer.substring(0, nl).trim();
        buffer = buffer.substring(nl + 1);
        if (line.isEmpty) continue;
        try {
          yield jsonDecode(line) as Map<String, dynamic>;
        } catch (_) {
          /* skip a partial/garbled frame */
        }
      }
    }
    final rest = buffer.trim();
    if (rest.isNotEmpty) {
      try {
        yield jsonDecode(rest) as Map<String, dynamic>;
      } catch (_) {}
    }
  }

  // ── remote shell (Library → Terminal) ─────────────────────────────────────
  // Every call also carries this phone's paired-device key; see
  // server/shell_api.py.
  Options _shell(String deviceKey, {ResponseType? type}) => Options(
    headers: {'X-Shell-Device': deviceKey},
    responseType: type,
  );

  Future<Map<String, dynamic>> shellStatus(String deviceKey) async =>
      Map<String, dynamic>.from(
        (await _dio.get('/api/shell/status', options: _shell(deviceKey))).data,
      );

  Future<Map<String, dynamic>> shellPair(String deviceKey, String label) async =>
      Map<String, dynamic>.from(
        (await _dio.post(
          '/api/shell/pair',
          data: {'label': label},
          options: _shell(deviceKey),
        )).data,
      );

  Future<void> shellUnpair(String deviceKey) async =>
      _dio.delete('/api/shell/pair', options: _shell(deviceKey));

  Future<List<Map<String, dynamic>>> shellSessions(String deviceKey) async {
    final data = (await _dio.get('/api/shell/sessions', options: _shell(deviceKey))).data;
    return [
      for (final s in (data['sessions'] as List? ?? const []))
        Map<String, dynamic>.from(s as Map),
    ];
  }

  Future<Map<String, dynamic>> shellCreate(
    String deviceKey, {
    String? project,
    int cols = 80,
    int rows = 40,
  }) async => Map<String, dynamic>.from(
    (await _dio.post(
      '/api/shell/sessions',
      data: {'project': ?project, 'cols': cols, 'rows': rows},
      options: _shell(deviceKey),
    )).data,
  );

  Future<void> shellClose(String deviceKey, String id) async =>
      _dio.delete('/api/shell/sessions/$id', options: _shell(deviceKey));

  Future<void> shellInput(String deviceKey, String id, String data) async =>
      _dio.post(
        '/api/shell/sessions/$id/input',
        data: {'data': data},
        options: _shell(deviceKey),
      );

  Future<void> shellPrivateInput(
    String deviceKey,
    String id,
    String prompt,
    String data,
  ) async => _dio.post(
    '/api/shell/sessions/$id/private-input',
    queryParameters: {'prompt': prompt},
    data: data,
    options: _shell(deviceKey).copyWith(contentType: 'text/plain'),
  );

  /// Live NDJSON output from byte [offset]: `hello`, `output` (with `next`),
  /// `gap`, `heartbeat`, and `exit` when the shell ends.
  Stream<Map<String, dynamic>> shellOutput(
    String deviceKey,
    String id,
    int offset,
  ) async* {
    final resp = await _dio.get<ResponseBody>(
      '/api/shell/sessions/$id/output',
      queryParameters: {'offset': offset},
      options: _shell(deviceKey, type: ResponseType.stream),
    );
    // utf8.decoder keeps a character split across two chunks intact.
    final lines = utf8.decoder
        .bind(resp.data!.stream.cast<List<int>>())
        .transform(const LineSplitter());
    await for (final line in lines) {
      if (line.trim().isEmpty) continue;
      try {
        yield Map<String, dynamic>.from(jsonDecode(line) as Map);
      } catch (_) {
        /* skip a garbled frame */
      }
    }
  }

  // ── trading desk (Library → Trading) ────────────────────────────────────────
  Future<Map<String, dynamic>> tradeOverview({bool refresh = false, String? deviceKey}) async =>
      Map<String, dynamic>.from((await _dio.get(
        '/api/trade/overview',
        queryParameters: {if (refresh) 'refresh': 'true'},
        options: deviceKey == null ? null : _shell(deviceKey),
      )).data);

  Future<Map<String, dynamic>> tradeTicket(int id) async =>
      Map<String, dynamic>.from((await _dio.get('/api/trade/tickets/$id')).data);

  /// [deviceKey] is required by the Mac for a LIVE ticket (the paired phone).
  Future<Map<String, dynamic>> tradeApprove(int id, {String? deviceKey}) async =>
      Map<String, dynamic>.from((await _dio.post(
        '/api/trade/tickets/$id/approve',
        options: deviceKey == null ? null : _shell(deviceKey),
      )).data['ticket']);

  /// The owner's own buy: the Mac prices it (a live quote can take a minute)
  /// and creates a ticket — `proposed` to approve next, or `rejected` with the
  /// rule it breaks. Nothing is ordered here. Needs the paired phone's key.
  Future<Map<String, dynamic>> tradeBuy(String symbol, double amountUsd,
          {required String deviceKey}) async =>
      Map<String, dynamic>.from((await _dio.post(
        '/api/trade/buy',
        data: {'symbol': symbol, 'amount_usd': amountUsd},
        options: _shell(deviceKey),
      )).data['ticket']);

  Future<Map<String, dynamic>> tradeReject(int id) async =>
      Map<String, dynamic>.from((await _dio.post('/api/trade/tickets/$id/reject')).data['ticket']);

  Future<void> tradeConfirm(String symbol, bool confirmed) async => confirmed
      ? _dio.post('/api/trade/watchlist/$symbol/confirm')
      : _dio.delete('/api/trade/watchlist/$symbol/confirm');

  Future<void> tradePause(bool paused) async =>
      _dio.post(paused ? '/api/trade/pause' : '/api/trade/resume');

  Future<String> tradeDoc(String path) async =>
      ((await _dio.get('/api/trade/doc', queryParameters: {'path': path})).data['text'] ?? '')
          .toString();

  Future<void> cancelResearch(String id) async {
    await _dio.post('/api/work/$id/stop');
  }

  Future<AssistantWork> stopWork(String id) async => AssistantWork.fromJson(
    Map<String, dynamic>.from((await _dio.post('/api/work/$id/stop')).data),
  );

  Future<AssistantWork> steerWork(String id) async => AssistantWork.fromJson(
    Map<String, dynamic>.from((await _dio.post('/api/work/$id/steer')).data),
  );

  Future<String> classifyWork(String id, String prompt) async {
    final r = await _dio.post(
      '/api/work/$id/classify',
      data: {'prompt': prompt},
    );
    return (r.data['relation'] ?? 'uncertain').toString();
  }

  Future<List<AssistantWork>> assistantWork(String sessionId) async {
    final r = await _dio.get(
      '/api/work',
      queryParameters: {'session_id': sessionId, 'limit': 20},
    );
    return (r.data['items'] as List)
        .map((e) => AssistantWork.fromJson(Map<String, dynamic>.from(e)))
        .toList();
  }

  // ── structured v2 endpoints ─────────────────────────────────────────────────
  Future<SystemStats> system() async =>
      SystemStats.fromJson((await _dio.get('/api/system')).data);

  Future<List<Note>> notes({String status = 'open'}) async {
    final r = await _dio.get('/api/notes', queryParameters: {'status': status});
    return (r.data['notes'] as List).map((e) => Note.fromJson(e)).toList();
  }

  Future<Note> createNote({
    String kind = 'note',
    required String title,
    String body = '',
    String? project,
  }) async {
    final r = await _dio.post(
      '/api/notes',
      data: {'kind': kind, 'title': title, 'body': body, 'project': project},
    );
    return Note.fromJson(r.data);
  }

  Future<void> setNoteStatus(int id, String status) async =>
      _dio.patch('/api/notes/$id', data: {'status': status});

  Future<Note> closeNote(int id, {String reason = ''}) async {
    final r = await _dio.post('/api/notes/$id/close', data: {'reason': reason});
    return Note.fromJson(r.data);
  }

  Future<Note> reopenNote(int id) async {
    final r = await _dio.post('/api/notes/$id/reopen');
    return Note.fromJson(r.data);
  }

  Future<QueueJob> convertNoteToQueue(
    int id, {
    Map<String, dynamic>? spec,
    String? project,
    String tag = 'mine',
    String engine = 'auto',
  }) async {
    final r = await _dio.post(
      '/api/notes/$id/convert-to-queue',
      data: {'spec': spec, 'project': project, 'tag': tag, 'engine': engine},
    );
    return QueueJob.fromJson(r.data);
  }

  Future<void> deleteNote(int id) async => _dio.delete('/api/notes/$id');

  Future<List<Map<String, dynamic>>> reminders() async {
    final r = await _dio.get('/api/reminders');
    return List<Map<String, dynamic>>.from(r.data['reminders']);
  }

  Future<void> createReminder(String text, double dueAtEpoch) async =>
      _dio.post('/api/reminders', data: {'text': text, 'due_at': dueAtEpoch});

  Future<void> deleteReminder(int id) async =>
      _dio.delete('/api/reminders/$id');

  Future<Map<String, dynamic>> diary({String? category}) async {
    final r = await _dio.get(
      '/api/diary',
      queryParameters: category == null ? null : {'category': category},
    );
    return Map<String, dynamic>.from(r.data);
  }

  Future<void> registerDevice(String fcmToken, {String? label}) async =>
      _dio.post('/api/devices', data: {'fcm_token': fcmToken, 'label': label});

  // ── images ──────────────────────────────────────────────────────────────────
  /// Auth headers for loading an /api/file image via Image.network.
  Map<String, String> get authHeaders => {'X-API-Token': token};

  /// Latest built APK's versionCode + download URL (from the build manifest).
  Future<Map<String, dynamic>> appVersion() async =>
      Map<String, dynamic>.from((await _dio.get('/api/appversion')).data);

  /// Download an absolute URL (e.g. the APK on :8765) to [savePath], reporting
  /// 0..1 progress. Uses a fresh client since the URL isn't the API base.
  Future<void> downloadFile(
    String url,
    String savePath,
    void Function(double) onProgress,
  ) async {
    final d = Dio();
    final target = Uri.parse(url);
    final base = Uri.parse(_dio.options.baseUrl);
    final authenticated =
        target.scheme == base.scheme &&
        target.host == base.host &&
        target.port == base.port;
    try {
      await d.download(
        url,
        savePath,
        options: Options(
          headers: authenticated ? authHeaders : null,
          followRedirects: !authenticated,
        ),
        onReceiveProgress: (recv, total) {
          if (total > 0) onProgress(recv / total);
        },
      );
    } finally {
      d.close();
    }
  }

  /// Quick "can the phone reach the Mac right now?" — decides online vs
  /// offline voice without waiting out the chat stream's long timeouts.
  Future<bool> reachable() async {
    try {
      final r = await _dio.get('/health').timeout(const Duration(seconds: 5));
      return r.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// The YouTube Music song a spoken "play …" means (`found`, `video_id`,
  /// `title`, `artist`), looked up on the Mac.
  Future<Map<String, dynamic>> musicLookup(String query) async => Map<String, dynamic>.from(
        (await _dio.get('/api/music/lookup', queryParameters: {'q': query})).data,
      );

  Future<Map<String, dynamic>> voiceModelInfo() async =>
      Map<String, dynamic>.from((await _dio.get('/api/voice/model')).data);

  /// Read the current home-device inventory and connectivity status.
  Future<Map<String, dynamic>> homeStatus() async =>
      Map<String, dynamic>.from((await _dio.get('/api/home')).data);

  /// Send one explicit switch, climate, or all-off action.
  Future<Map<String, dynamic>> homeAction(Map<String, dynamic> action) async =>
      Map<String, dynamic>.from(
        (await _dio.post('/api/home/action', data: action)).data,
      );

  Future<Map<String, dynamic>> requestGarageAction({
    required String target,
    required bool open,
  }) async => Map<String, dynamic>.from(
    (await _dio.post(
      '/api/home/garage/request',
      data: {'target': target, 'open': open},
    )).data,
  );

  Future<Map<String, dynamic>> confirmGarageAction(String token) async =>
      Map<String, dynamic>.from(
        (await _dio.post(
          '/api/home/garage/confirm',
          data: {'token': token, 'present': true},
        )).data,
      );

  String get voiceModelUrl => '${_dio.options.baseUrl}/api/voice/model/file';

  /// Absolute URL the app uses to fetch a server-side image path.
  String fileUrl(String serverPath) =>
      '${_dio.options.baseUrl}/api/file?path=${Uri.encodeQueryComponent(serverPath)}';

  /// Upload raw image bytes; returns the server path the agent can read.
  Future<String> uploadImage(List<int> bytes, String name) async {
    final r = await _dio.post(
      '/api/upload',
      data: Stream.fromIterable(bytes.map((b) => [b])),
      queryParameters: {'name': name},
      options: Options(
        headers: {Headers.contentLengthHeader: bytes.length},
        contentType: 'application/octet-stream',
      ),
    );
    return r.data['path']?.toString() ?? '';
  }

  /// Answer a phone_request frame from a running turn.
  Future<void> phoneResult(String id, Map<String, dynamic> result) async =>
      _dio.post('/api/phone/result/$id', data: result);

  /// Uncommitted changes of [project] (or the active project).
  Future<ProjectDiff> projectDiff(String? project) async {
    final r = await _dio.get(
      '/api/projects/diff',
      queryParameters: {
        if (project != null && project.isNotEmpty) 'project': project,
      },
    );
    return ProjectDiff.fromJson(Map<String, dynamic>.from(r.data));
  }

  Future<Map<String, dynamic>> projects() async =>
      Map<String, dynamic>.from((await _dio.get('/api/projects')).data);

  /// Move the default project for new threads. Throws [ProjectSwitchError] when
  /// the name does not resolve — the server used to answer 200 with the OLD name
  /// and the app happily reported "Switched to ...".
  Future<String> switchProject(String name) async {
    try {
      final r = await _dio.post('/api/projects/switch', data: {'name': name});
      return r.data['current_name']?.toString() ?? name;
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? (e.response!.data as Map)['detail']
          : null;
      if (detail is Map) {
        throw ProjectSwitchError(
          detail['message']?.toString() ?? 'Could not switch to $name',
          List<String>.from(detail['suggestions'] ?? const []),
        );
      }
      rethrow;
    }
  }

  /// The full trace of one agent turn: every tool call, where it ran, how long
  /// it took, and why the turn stopped.
  Future<RunTrace> runTrace(String runId) async =>
      RunTrace.fromJson((await _dio.get('/api/runs/$runId')).data);

  // ── coding engine (pinned model) ────────────────────────────────────────────
  Future<Map<String, dynamic>> model({bool refresh = false, bool includeCatalog = true}) async =>
      Map<String, dynamic>.from((await _dio.get('/api/model', queryParameters: {'refresh': refresh, 'include_catalog': includeCatalog})).data);

  Future<String> setModel(String engine) async {
    final r = await _dio.post('/api/model', data: {'engine': engine});
    return r.data['engine']?.toString() ?? engine;
  }

  /// Pin a specific model for one engine (claude: opus/sonnet/haiku, codex:
  /// gpt-6-astra/…, gemini: gemini-2.5-pro/…). Returns the per-engine model map.
  Future<Map<String, dynamic>> setEngineModel(
    String engine,
    String model,
  ) async {
    final r = await _dio.post(
      '/api/model',
      data: {'engine': engine, 'model': model},
    );
    return Map<String, dynamic>.from(r.data['models'] ?? {});
  }

  /// Pin the BACKUP model for one engine — used automatically if the primary
  /// run fails. Returns the per-engine backup-model map.
  Future<Map<String, dynamic>> setEngineBackup(
    String engine,
    String backup,
  ) async {
    final r = await _dio.post(
      '/api/model',
      data: {'engine': engine, 'backup': backup},
    );
    return Map<String, dynamic>.from(r.data['backup_models'] ?? {});
  }

  /// Active CLI sessions for the current project + "continue on Mac" commands.
  Future<Map<String, dynamic>> activeSessions({String? sessionId, String? project}) async =>
      Map<String, dynamic>.from((await _dio.get('/api/sessions/active', queryParameters: {if (sessionId != null) 'session_id': sessionId, if (project != null) 'project': project})).data);

  Future<List<Map<String, dynamic>>> usage() async {
    final r = await _dio.get(
      '/api/usage',
      options: Options(headers: {'Cache-Control': 'no-cache'}),
      queryParameters: {'background_quota':true,'_': DateTime.now().millisecondsSinceEpoch},
    );
    return List<Map<String, dynamic>>.from(r.data['providers']);
  }

  // ── Night Shift queue (Tasks tab) ───────────────────────────────────────────
  /// Jobs + the current Night Shift settings, in one call.
  Future<
    ({
      List<QueueJob> jobs,
      Map<String, dynamic> settings,
      Map<String, dynamic> health,
    })
  >
  queue() async {
    final r = await _dio.get('/api/queue');
    final jobs = (r.data['jobs'] as List)
        .map((e) => QueueJob.fromJson(e))
        .toList();
    return (
      jobs: jobs,
      settings: Map<String, dynamic>.from(r.data['settings'] ?? {}),
      health: Map<String, dynamic>.from(r.data['health'] ?? {}),
    );
  }

  Future<QueueJobResult> queueJobResult(int id) async {
    final r = await _dio.get('/api/queue/$id/result');
    return QueueJobResult.fromJson(Map<String, dynamic>.from(r.data));
  }

  Future<Map<String, dynamic>> superviseQueue() async =>
      Map<String, dynamic>.from((await _dio.post('/api/queue/supervise')).data);

  Future<QueueJob> addJob(
    String task, {
    String? project,
    String tag = 'auto',
    String engine = 'auto',
    Map<String, dynamic>? spec,
    List<int> dependsOn = const [],
  }) async {
    final r = await _dio.post(
      '/api/queue',
      data: {
        'task': task,
        'project': project,
        'tag': tag,
        'engine': engine,
        'spec': ?spec,
        'depends_on': dependsOn,
      },
    );
    return QueueJob.fromJson(r.data);
  }

  Future<void> runJob(int id) async => _dio.post('/api/queue/$id/run');
  Future<QueueJob> refineJob(int id, {String instructions = ''}) async =>
      QueueJob.fromJson(
        (await _dio.post(
          '/api/queue/$id/refine',
          data: {'allow_cloud': true, 'instructions': instructions},
        )).data,
      );
  Future<QueueJob> editJob(
    int id, {
    required Map<String, dynamic> spec,
    required List<int> dependsOn,
    required String project,
    required String engine,
  }) async => QueueJob.fromJson(
    (await _dio.patch(
      '/api/queue/$id',
      data: {
        'spec': spec,
        'depends_on': dependsOn,
        'project': project,
        'engine': engine,
      },
    )).data,
  );
  Future<void> stopJob(int id) async => _dio.post('/api/queue/$id/stop');
  Future<void> tagJob(int id, String tag) async =>
      _dio.post('/api/queue/$id/tag', data: {'tag': tag});
  Future<QueueJob> setJobEngine(int id, String engine) async =>
      QueueJob.fromJson(
        (await _dio.post(
          '/api/queue/$id/engine',
          data: {'engine': engine},
        )).data,
      );
  Future<void> closeJob(int id, String reason) async =>
      _dio.post('/api/queue/$id/close', data: {'reason': reason});
  Future<void> reopenJob(int id) async => _dio.post('/api/queue/$id/reopen');

  Future<String> shipJob(int id) async {
    final r = await _dio.post('/api/queue/$id/ship');
    return r.data['result']?.toString() ?? 'shipped';
  }

  Future<Map<String, dynamic>> setQueueSettings(
    Map<String, dynamic> patch,
  ) async {
    final r = await _dio.post('/api/queue/settings', data: patch);
    return Map<String, dynamic>.from(r.data);
  }

  // ── Notifications inbox (Alerts tab) ────────────────────────────────────────
  Future<({List<AppNotification> items, int unread})> notifications() async {
    final r = await _dio.get('/api/notifications');
    final items = (r.data['items'] as List)
        .map((e) => AppNotification.fromJson(e))
        .toList();
    return (items: items, unread: (r.data['unread'] ?? 0) as int);
  }

  Future<void> markRead(int id) async =>
      _dio.post('/api/notifications/$id/read');
  Future<void> markAllRead() async => _dio.post('/api/notifications/read_all');
  Future<void> dismissNotification(int id) async =>
      _dio.delete('/api/notifications/$id');

  /// Answer a "needs your input" notification; the server re-runs the job with
  /// the answer appended.
  /// [deviceKey] is this phone's paired key: the Mac accepts an approval of a
  /// live trade ticket only with it (the shared token alone is not enough).
  Future<void> respondNotification(int id, String response, {String? deviceKey}) async =>
      _dio.post(
        '/api/notifications/$id/respond',
        data: {'response': response},
        options: deviceKey == null ? null : _shell(deviceKey),
      );
}
