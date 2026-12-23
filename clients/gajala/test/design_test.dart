import 'dart:io';
import 'dart:ui' as ui;
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gajala/core/models.dart';
import 'package:gajala/core/state.dart';
import 'package:gajala/core/theme.dart';
import 'package:gajala/screens/chat_screen.dart';
import 'package:gajala/screens/settings_screen.dart';
import 'package:gajala/screens/notifications_screen.dart';
import 'package:gajala/screens/notes_screen.dart';
import 'package:gajala/screens/tasks_screen.dart';
import 'package:gajala/screens/usage_screen.dart';
import 'package:gajala/core/chat_controller.dart';
import 'package:gajala/widgets/chat_content.dart';

class DemoChat extends ChatController {
  DemoChat(ChatKey key) : super(null, key) {
    state = ChatState(
      loaded: true,
      messages: [
        ChatMessage('user', 'Start MBR fan'),
        ChatMessage('bot', 'The bedroom fan is on.'),
        ChatMessage('user', 'How long did that take?'),
        ChatMessage(
          'bot',
          '1.24 seconds, including confirmation from the fan.',
        ),
        ChatMessage('user', 'Did it use any tokens?'),
        ChatMessage('bot', 'No. The command matched a local automation.'),
      ],
    );
  }
  @override
  Future<void> ensureLoaded({String? welcome}) async {}
}

final pages = <String, Widget>{
  'chat': const ChatScreen(sessionId: 'demo', active: false),
  'notes': const NotesScreen(),
  'work': const TasksScreen(),
  'alerts': const NotificationsScreen(),
  'settings': const SettingsScreen(),
  'codaur': const UsageScreen(),
};

Widget sample(
  Widget page,
  Brightness brightness, {
  double scale = 1,
  GlobalKey? capture,
}) => ProviderScope(
  overrides: [
    chatControllerProvider.overrideWith((ref, key) => DemoChat(key)),
    skillsProvider.overrideWith(
      (ref) async => [
        Skill(
          name: 'filemanager',
          command: 'files',
          description: '',
          helpLine: '',
          exposeToAgent: true,
          enabled: true,
        ),
      ],
    ),
    notesProvider.overrideWith(
      (ref, status) async => [
        for (final (id, kind, title, body) in [
          (
            1,
            'todo',
            'Test the new voice shortcuts',
            'Try the bedroom fan with the phone locked.',
          ),
          (
            2,
            'idea',
            'Weekend playlist',
            'A mix of Hindi film music and acoustic covers.',
          ),
          (
            3,
            'bug',
            'Check the wake timer',
            'Compare battery use before and after the update.',
          ),
        ])
          Note(
            id: id,
            kind: kind,
            title: title,
            body: body,
            project: id == 1 ? 'Gajala' : null,
            status: status,
          ),
      ],
    ),
    queueProvider.overrideWith(
      (ref) async => (
        settings: <String, dynamic>{},
        health: <String, dynamic>{},
        jobs: [
          for (final (id, status, title, summary) in [
            (
              42,
              'running',
              'Review wake detection',
              'Comparing quiet and noisy room recordings.',
            ),
            (
              43,
              'queued',
              'Improve the project picker',
              'Keep the selected conversation when changing models.',
            ),
            (
              44,
              'queued',
              'Check the overnight report',
              'Verify the daily summary and download links.',
            ),
          ])
            QueueJob.fromJson({
              'id': id,
              'status': status,
              'title': title,
              'engine': 'Codex',
              'project_name': 'Code-as-a-chat',
              'readiness': 'refined',
              'summary': summary,
            }),
        ],
      ),
    ),
    notificationsProvider.overrideWith(
      (ref) async => (
        unread: 2,
        items: [
          for (final (id, type, title, body) in [
            (
              1,
              'queue_input',
              'Which folder should I use?',
              'Choose a project to continue the voice assistant tests.',
            ),
            (
              2,
              'queue_status',
              'Research report is ready',
              'Your comparison of local speech models is available in Work.',
            ),
            (
              3,
              'reminder',
              'Call the electrician',
              'Ask about the new bedroom fan switch.',
            ),
          ])
            AppNotification(
              id: id,
              type: type,
              title: title,
              body: body,
              status: id == 3 ? 'read' : 'unread',
              needsResponse: id == 1,
              createdAt: DateTime(2026, 1, 4).millisecondsSinceEpoch / 1000,
            ),
        ],
      ),
    ),
    usageProvider.overrideWith(
      (ref) async => [
        {
          'provider': 'codex',
          'plan': 'Plus',
          'primary_pct': 47,
          'secondary_pct': 39,
          'today_tokens': 14000000,
          'total_tokens': 1010000000,
          'threads': 153,
        },
        {
          'provider': 'claude',
          'plan': 'Pro',
          'limits': [
            {'pct': 0, 'label': '5-hour'},
            {'pct': 5, 'label': 'weekly'},
          ],
          'threads': 120,
          'today_tokens': 0,
          'total_tokens': 20500000,
        },
        {
          'provider': 'gemini',
          'quota_stale': true,
          'primary_pct': 93,
          'quota_error': 'Waiting for a new reading',
          'today_tokens': 2500,
        },
      ],
    ),
  ],
  child: RepaintBoundary(
    key: capture,
    child: MaterialApp(
      debugShowCheckedModeBanner: false,
      theme: buildTheme(brightness),
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(
          context,
        ).copyWith(textScaler: TextScaler.linear(scale)),
        child: child!,
      ),
      home: page,
    ),
  ),
);

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  for (final brightness in Brightness.values) {
    for (final entry in pages.entries) {
      testWidgets('${entry.key} ${brightness.name} narrow with large type', (
        tester,
      ) async {
        tester.view.physicalSize = const Size(320, 680);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        await tester.pumpWidget(sample(entry.value, brightness, scale: 1.45));
        await tester.pumpAndSettle();
        if (entry.key == 'chat') {
          final bubble = tester.widget<ChatContent>(
            find.byWidgetPredicate(
              (w) => w is ChatContent && w.text == 'Did it use any tokens?',
            ),
          );
          final contrast =
              (bubble.style!.color!.computeLuminance() + .05) /
              (GajalaColors.userBubble.computeLuminance() + .05);
          expect(contrast, greaterThan(4.5));
        }
        if (entry.key == 'notes') {
          expect(find.text('Move to queue'), findsNothing);
          for (final (label, title) in [
            ('Move to queue', 'Move to queue?'),
            ('Close', 'Close note'),
          ]) {
            final action = find.byTooltip(label).first;
            expect(
              tester.getCenter(action).dy,
              lessThan(
                tester.getTopLeft(find.text('Test the new voice shortcuts')).dy,
              ),
            );
            await tester.tap(action);
            await tester.pumpAndSettle();
            expect(find.text(title), findsOneWidget);
            await tester.tap(find.text('Cancel'));
            await tester.pumpAndSettle();
          }
          await tester.enterText(find.byType(TextField), 'playlist');
          await tester.pumpAndSettle();
          expect(find.text('Weekend playlist'), findsOneWidget);
          expect(find.text('Test the new voice shortcuts'), findsNothing);
        }
        if (entry.key == 'codaur') {
          expect(find.text('0% used'), findsOneWidget);
          expect(find.text('5% used'), findsOneWidget);
          expect(find.text('93% used'), findsNothing);
        }
        if (entry.key == 'alerts') {
          await tester.tap(find.textContaining('Unread').first);
          await tester.pumpAndSettle();
          expect(find.text('Call the electrician'), findsNothing);
        }
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox());
        await tester.pumpAndSettle();
      });
    }
  }
  const out = String.fromEnvironment('DESIGN_PREVIEW');
  if (out.isNotEmpty)
    testWidgets('render design samples', (tester) async {
      for (final (family, file) in [
        ('PlusJakartaSans', 'assets/fonts/PlusJakartaSans.ttf'),
        ('MaterialIcons', 'fonts/MaterialIcons-Regular.otf'),
      ]) {
        final loader = FontLoader(family)..addFont(rootBundle.load(file));
        await loader.load();
      }
      tester.view.physicalSize = const Size(390, 830);
      tester.view.devicePixelRatio = 1;
      for (final entry in pages.entries) {
        final key = GlobalKey();
        final dark = ['work', 'settings', 'codaur'].contains(entry.key);
        await tester.pumpWidget(
          sample(
            entry.value,
            dark ? Brightness.dark : Brightness.light,
            capture: key,
          ),
        );
        await tester.pumpAndSettle();
        await tester.runAsync(() async {
          final img =
              await (key.currentContext!.findRenderObject()
                      as RenderRepaintBoundary)
                  .toImage();
          final data = await img.toByteData(format: ui.ImageByteFormat.png);
          File(
            '$out/${entry.key}.png',
          ).writeAsBytesSync(data!.buffer.asUint8List());
        });
        await tester.pumpWidget(const SizedBox());
        await tester.pumpAndSettle();
      }
    });
}
