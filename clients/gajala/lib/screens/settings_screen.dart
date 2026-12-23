import '../widgets/screen_parts.dart';
import '../widgets/brand.dart';
import '../core/theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../core/widget_bridge.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/app_lock.dart';
import '../core/state.dart';
import 'phone_abilities_screen.dart';
import 'voice_sheet.dart';
import 'skills_screen.dart';

final _lockState = FutureProvider.autoDispose<bool>((ref) => AppLock.enabled());

class SettingsScreen extends ConsumerWidget {
  const SettingsScreen({super.key});
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mode = ref.watch(themeModeProvider);
    final config = ref.watch(configProvider);
    return Scaffold(
      appBar: AppBar(title: const Text('Settings')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 28),
        children: [
          Row(
            children: [
              const GajalaMark(size: 46),
              const SizedBox(width: 12),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Gajala',
                      style: Theme.of(context).textTheme.titleLarge,
                    ),
                    Text(
                      config == null
                          ? 'No Mac configured'
                          : 'Personal assistant',
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SectionLabel('Appearance'),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: Row(
                children: [
                  for (final m in ThemeMode.values)
                    Expanded(
                      child: Semantics(
                        selected: m == mode,
                        button: true,
                        child: Material(
                          color: mode == m
                              ? Theme.of(context).colorScheme.primaryContainer
                              : Colors.transparent,
                          borderRadius: BorderRadius.circular(12),
                          child: InkWell(
                            borderRadius: BorderRadius.circular(12),
                            onTap: () =>
                                ref.read(themeModeProvider.notifier).set(m),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(
                                vertical: 12,
                                horizontal: 3,
                              ),
                              child: Column(
                                children: [
                                  Icon(
                                    switch (m) {
                                      ThemeMode.system =>
                                        Icons.brightness_auto_outlined,
                                      ThemeMode.dark =>
                                        Icons.dark_mode_outlined,
                                      _ => Icons.light_mode_outlined,
                                    },
                                    color: m == mode
                                        ? Theme.of(
                                            context,
                                          ).colorScheme.onPrimaryContainer
                                        : context.pal.textDim,
                                  ),
                                  const SizedBox(height: 6),
                                  Text(
                                    switch (m) {
                                      ThemeMode.system => 'System',
                                      ThemeMode.dark => 'Dark',
                                      _ => 'Light',
                                    },
                                    textAlign: TextAlign.center,
                                    style: Theme.of(context)
                                        .textTheme
                                        .labelLarge
                                        ?.copyWith(
                                          color: m == mode
                                              ? Theme.of(
                                                  context,
                                                ).colorScheme.onPrimaryContainer
                                              : context.pal.textDim,
                                        ),
                                  ),
                                ],
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SectionLabel('Assistant'),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.mic_none),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  title: const Text('Voice and wake word'),
                  onTap: () => showVoiceSettings(context),
                ),
                ListTile(
                  leading: const Icon(Icons.toggle_on),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  title: const Text('Manage skills'),
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute(builder: (_) => const SkillsScreen()),
                  ),
                ),
              ],
            ),
          ),
          const SectionLabel('Privacy & access'),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.phonelink_lock),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  title: const Text('Phone permissions'),
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute(
                      builder: (_) => const PhoneAbilitiesScreen(),
                    ),
                  ),
                ),
                ListTile(
                  leading: const Icon(Icons.fingerprint),
                  title: const Text('App lock'),
                  trailing: Text(switch (ref.watch(_lockState).valueOrNull) {
                    true => 'On',
                    false => 'Off',
                    null => '…',
                  }, style: Theme.of(context).textTheme.labelLarge),
                  onTap: () async {
                    final enabled = await AppLock.enabled();
                    final why = await AppLock.setEnabled(!enabled);
                    if (!context.mounted) return;
                    ref.invalidate(_lockState);
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(
                        content: Text(
                          why ??
                              (enabled ? 'App lock is off' : 'App lock is on'),
                        ),
                      ),
                    );
                  },
                ),
              ],
            ),
          ),
          const SectionLabel('Mac & diagnostics'),
          Card(
            child: Column(
              children: [
                ListTile(
                  leading: const Icon(Icons.widgets_outlined),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  title: const Text('Widget diagnostics'),
                  subtitle: const Text('Check recent refreshes and errors'),
                  onTap: () async {
                    final report = await widgetDiagnosticsReport();
                    if (!context.mounted) return;
                    showDialog<void>(
                      context: context,
                      builder: (dialog) => AlertDialog(
                        title: const Text('Widget diagnostics'),
                        content: SingleChildScrollView(
                          child: SelectableText(report),
                        ),
                        actions: [
                          TextButton(
                            onPressed: () =>
                                Clipboard.setData(ClipboardData(text: report)),
                            child: const Text('Copy'),
                          ),
                          TextButton(
                            onPressed: () => Navigator.pop(dialog),
                            child: const Text('Close'),
                          ),
                        ],
                      ),
                    );
                  },
                ),

                ListTile(
                  leading: const Icon(Icons.link),
                  title: const Text('Connection'),
                  subtitle: Text(config?.url ?? 'Not connected'),
                ),
                if (config != null)
                  ListTile(
                    leading: const Icon(Icons.logout),
                    title: Text(
                      'Disconnect',
                      style: TextStyle(
                        color: Theme.of(context).colorScheme.error,
                      ),
                    ),
                    onTap: () async {
                      final yes = await showDialog<bool>(
                        context: context,
                        builder: (ctx) => AlertDialog(
                          title: const Text('Disconnect this phone?'),
                          content: const Text(
                            'Your conversations and work stay on the Mac.',
                          ),
                          actions: [
                            TextButton(
                              onPressed: () => Navigator.pop(ctx, false),
                              child: const Text('Cancel'),
                            ),
                            TextButton(
                              onPressed: () => Navigator.pop(ctx, true),
                              child: const Text('Disconnect'),
                            ),
                          ],
                        ),
                      );
                      if (yes == true) {
                        await ref.read(configProvider.notifier).disconnect();
                        if (context.mounted) Navigator.pop(context);
                      }
                    },
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
