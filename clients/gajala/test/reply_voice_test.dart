import 'dart:async';
import 'package:dio/dio.dart' show CancelToken;
import 'package:gajala/core/api.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gajala/core/storage.dart';
import 'package:gajala/core/voice.dart';
import 'package:gajala/widgets/voice_picker.dart';

class SpeechApi extends GajalaApi {
  SpeechApi() : super('https://test.invalid', 'fake');
  int requests = 0;
  final started = Completer<void>();
  Completer<Uint8List?>? pending;
  @override
  Future<Uint8List?> speech(
    String voice,
    String text,
    String? runId,
    CancelToken cancel,
  ) async {
    requests++;
    if (pending != null) started.complete();
    return pending?.future;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  testWidgets('Orus default, switch persists separately from offline voice', (
    tester,
  ) async {
    await Storage.setVoiceSelection(name: 'Local', locale: 'en-IN');
    expect(await Storage.replyVoice(), 'Orus');
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(body: SingleChildScrollView(child: ReplyVoicePicker())),
      ),
    );
    await tester.pumpAndSettle();
    for (final label in ['Charon', 'Puck', 'Offline only', 'Orus']) {
      await tester.tap(find.text(label));
      await tester.pumpAndSettle();
      expect(await Storage.replyVoice(), label.split(' ').first);
      expect((await Storage.voiceSelection()).name, 'Local');
    }
  });
  test('previews play locally without switching the saved voice', () async {
    final messenger =
        TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
    int plays = 0;
    messenger.setMockMethodCallHandler(EverydayVoice.channel, (call) async {
      if (call.method == 'playReply') {
        expect(call.arguments, isA<Uint8List>());
        plays++;
        return true;
      }
      return null;
    });
    addTearDown(
      () => messenger.setMockMethodCallHandler(EverydayVoice.channel, null),
    );
    for (final name in Storage.replyVoices.take(3)) {
      await Voice.instance.previewReply(name);
      expect(await Storage.replyVoice(), 'Orus');
    }
    expect(plays, 3);
  });
  test(
    'quota fallback speaks once, local calls stay local, cancellation drops late audio',
    () async {
      final api = SpeechApi();
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      const offline = MethodChannel('flutter_tts');
      int spoken = 0;
      int played = 0;
      messenger.setMockMethodCallHandler(offline, (call) async {
        if (call.method == 'getVoices')
          return [
            {'name': 'Local', 'locale': 'en-IN'},
          ];
        if (call.method == 'speak') spoken++;
        return 1;
      });
      messenger.setMockMethodCallHandler(EverydayVoice.channel, (call) async {
        if (call.method == 'playReply') played++;
        if (call.method == 'stopReply') return null;
        return true;
      });
      addTearDown(() {
        messenger.setMockMethodCallHandler(EverydayVoice.channel, null);
        messenger.setMockMethodCallHandler(offline, null);
      });
      await Voice.instance.speak('The sky is blue.', api: api, runId: 'test');
      await Voice.instance.speak('Call PSS?', api: api);
      expect(api.requests, 1);
      expect(spoken, 2);
      await Voice.instance.speak('Flashlight on.', api: api);
      expect(played, 1);
      api.pending = Completer();
      final future = Voice.instance.speak(
        'Another answer.',
        api: api,
        runId: 'test2',
      );
      await api.started.future.timeout(const Duration(seconds: 2));
      expect(api.requests, 2);
      await Voice.instance.stopSpeaking();
      api.pending!.complete(Uint8List(70));
      await future;
      expect(spoken, 2);
      expect(played, 1);
    },
  );
}
