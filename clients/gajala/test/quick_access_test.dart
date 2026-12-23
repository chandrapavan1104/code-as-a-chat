import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:gajala/core/state.dart';
import 'package:gajala/core/storage.dart';
import 'package:gajala/screens/library_screen.dart';
import 'package:gajala/widgets/tool_catalog.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:gajala/widgets/quick_access.dart';

void main() {
  setUp(() => FlutterSecureStorage.setMockInitialValues({}));
  testWidgets('Quick menu fits narrow screens and preserves draft on dismiss', (
    tester,
  ) async {
    await tester.binding.setSurfaceSize(const Size(320, 640));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    final draft = TextEditingController(text: 'Keep this draft');
    addTearDown(draft.dispose);
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          builder: (context, child) => MediaQuery(
            data: MediaQuery.of(
              context,
            ).copyWith(textScaler: const TextScaler.linear(1.5)),
            child: child!,
          ),
          home: MediaQuery(
            data: const MediaQueryData(
              size: Size(320, 640),
              textScaler: TextScaler.linear(1.5),
            ),
            child: Scaffold(
              appBar: AppBar(
                title: const Text('Chats'),
                actions: const [QuickAccessButton()],
              ),
              body: TextField(controller: draft),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.byTooltip('Quick access'));
    await tester.pumpAndSettle();
    expect(find.text('Terminal'), findsOneWidget);
    expect(find.text('Trading'), findsOneWidget);
    expect(tester.takeException(), isNull);
    Navigator.of(tester.element(find.text('Terminal'))).pop();
    await tester.pumpAndSettle();
    expect(find.text('Keep this draft'), findsOneWidget);
  });
  testWidgets('Search matches actions and persists pins in the same order', (
    tester,
  ) async {
    await tester.pumpWidget(
      const ProviderScope(child: MaterialApp(home: LibraryScreen())),
    );
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'upload');
    await tester.pumpAndSettle();
    expect(find.text('Send to Mac'), findsOneWidget);
    await tester.tap(find.byTooltip('Pin Send to Mac'));
    await tester.pumpAndSettle();
    expect((await Storage.favorites())!.last, 'send-mac');
    await tester.tap(find.byTooltip('Clear search'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Edit'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Unpin Terminal'));
    await tester.pumpAndSettle();
    expect(await Storage.favorites(), [
      'home',
      'trade',
      'filemanager',
      'send-mac',
    ]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Existing pin order survives a partial catalog', (tester) async {
    FlutterSecureStorage.setMockInitialValues({
      'fav_skills': 'terminal,notes,home',
    });
    final container = ProviderContainer();
    addTearDown(container.dispose);
    container.read(pinnedToolsProvider);
    await tester.pumpAndSettle();
    expect(container.read(pinnedToolsProvider).map((e) => e.id), [
      'terminal',
      'home',
    ]);
    await container
        .read(favoritesProvider.notifier)
        .reorderVisible(['terminal', 'home'], 1, 0);
    await tester.pumpAndSettle();
    expect(await Storage.favorites(), ['home', 'notes', 'terminal']);
  });

  testWidgets('No shortcuts while typing or after clearing every pin', (
    tester,
  ) async {
    await tester.pumpWidget(
      const ProviderScope(
        child: MaterialApp(home: Scaffold(body: ChatShortcuts())),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Home'), findsOneWidget);
    tester.view.viewInsets = const FakeViewPadding(bottom: 300);
    addTearDown(tester.view.resetViewInsets);
    await tester.pumpAndSettle();
    expect(find.text('Home'), findsNothing);
    await Storage.setFavorites([]);
    expect(await Storage.favorites(), isEmpty);
  });

  testWidgets('Offline catalog retains local controls and retry', (
    tester,
  ) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          skillsProvider.overrideWith(
            (ref) async => throw Exception('offline'),
          ),
        ],
        child: const MaterialApp(home: LibraryScreen()),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Retry'), findsOneWidget);
    expect(find.text('Terminal'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'wake word');
    await tester.pumpAndSettle();
    expect(find.text('Voice & wake'), findsOneWidget);
  });

  testWidgets('Chat shortcut opens its screen and back keeps the draft', (
    tester,
  ) async {
    final draft = TextEditingController(text: 'I was writing this');
    addTearDown(draft.dispose);
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          home: Scaffold(
            body: Column(
              children: [
                const ChatShortcuts(),
                TextField(controller: draft),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Home'));
    await tester.pumpAndSettle();
    expect(find.text('Connect to your Mac first'), findsOneWidget);
    Navigator.of(tester.element(find.text('Connect to your Mac first'))).pop();
    await tester.pumpAndSettle();
    expect(find.text('I was writing this'), findsOneWidget);
  });
}
