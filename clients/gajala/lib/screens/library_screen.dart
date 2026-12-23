import 'package:flutter/material.dart';
import '../widgets/quick_access.dart';
import 'settings_screen.dart';

/// Keep the tab identity stable for existing deep links.
class LibraryScreen extends StatelessWidget {
  const LibraryScreen({super.key});
  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('Tools'),
      actions: [
        IconButton(
          tooltip: 'Settings',
          icon: const Icon(Icons.settings_outlined),
          onPressed: () => Navigator.of(
            context,
          ).push(MaterialPageRoute(builder: (_) => const SettingsScreen())),
        ),
      ],
    ),
    body: ToolDirectory(onOpen: (tool) => tool.open(context)),
  );
}
