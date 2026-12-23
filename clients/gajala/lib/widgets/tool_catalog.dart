import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/models.dart';
import '../core/state.dart';
import '../screens/dashboard_screen.dart';
import '../screens/home_screen.dart';
import '../screens/phone_abilities_screen.dart';
import '../screens/phone_inbox_screen.dart';
import '../screens/settings_screen.dart';
import '../screens/skills_screen.dart';
import '../screens/terminal_screen.dart';
import '../screens/trading_screen.dart';
import '../screens/voice_sheet.dart';

/// One set of destinations for chat shortcuts, the sheet and the Tools tab.
/// Opening a destination never executes a command.
class ToolEntry {
  final String id, label, keywords;
  final IconData icon;
  final Skill? skill;
  const ToolEntry(this.id, this.label, this.icon, this.keywords, [this.skill]);

  bool matches(String query) {
    final text = '$label $id $keywords ${skill?.command ?? ''}'.toLowerCase();
    return query.toLowerCase().split(RegExp(r'\s+')).every(text.contains);
  }

  Future<void> open(BuildContext context) async {
    FocusManager.instance.primaryFocus?.unfocus();
    if (id == 'voice-settings') {
      await showVoiceSettings(context);
      return;
    }
    Navigator.of(context).push(
      MaterialPageRoute(
        builder: (_) => switch (id) {
          'terminal' => const TerminalScreen(),
          'trade' => const TradingScreen(),
          'home' => homeScreenRoute(),
          'send-mac' => Consumer(
            builder: (_, ref, _) {
              final api = ref.watch(apiProvider);
              return api == null
                  ? const Scaffold(
                      body: Center(child: Text('Connect to your Mac first')),
                    )
                  : PhoneInboxScreen(api: api);
            },
          ),
          'phone' => const PhoneAbilitiesScreen(),
          'settings' => const SettingsScreen(),
          'skills' => const SkillsScreen(),
          'overview' => const DashboardScreen(),
          _ => screenForSkill(skill!),
        },
      ),
    );
  }
}

const toolGroups = {
  'Personal': ['notes', 'diary', 'reminders', 'filemanager', 'send-mac'],
  'Home & devices': ['home', 'mac', 'phone', 'voice-settings'],
  'Development': [
    'terminal',
    'projects',
    'sessions',
    'queue',
    'context',
    'build',
    'fix',
  ],
  'Trading': ['trade'],
  'AI models': [
    'usage',
    'claude',
    'codex',
    'antigravity',
    'qwen',
    'quick',
    'auth',
  ],
  'System': ['sysmon', 'ports', 'errors', 'firebase', 'overview'],
  'Preferences': ['settings', 'skills'],
};

const _local = [
  ToolEntry(
    'home',
    'Home',
    Icons.home_rounded,
    'house automation gogon devices lights fan thermostat garage',
  ),
  ToolEntry(
    'terminal',
    'Terminal',
    Icons.terminal_rounded,
    'mac shell ssh command',
  ),
  ToolEntry(
    'trade',
    'Trading',
    Icons.show_chart_rounded,
    'stocks trades watchlist tickets reports',
  ),
  ToolEntry(
    'send-mac',
    'Send to Mac',
    Icons.drive_folder_upload_outlined,
    'phone files upload share transfer inbox',
  ),
  ToolEntry(
    'voice-settings',
    'Voice & wake',
    Icons.graphic_eq_rounded,
    'assistant microphone speech gajala locked word',
  ),
  ToolEntry(
    'phone',
    'Phone access',
    Icons.phonelink_lock_rounded,
    'device permissions phone abilities',
  ),
  ToolEntry(
    'settings',
    'Settings',
    Icons.settings_outlined,
    'preferences appearance theme app lock connection widgets diagnostics',
  ),
  ToolEntry(
    'skills',
    'Manage skills',
    Icons.tune_rounded,
    'enable disable marketplace',
  ),
  ToolEntry(
    'overview',
    'Overview',
    Icons.dashboard_outlined,
    'dashboard quick actions system stats',
  ),
];

const _labels = {
  'notes': ('Notes', Icons.sticky_note_2_outlined, 'brain dump todos'),
  'diary': ('Diary', Icons.auto_stories_outlined, 'anna journal'),
  'reminders': ('Reminders', Icons.alarm_rounded, 'schedule alarms'),
  'filemanager': (
    'Files',
    Icons.folder_open_rounded,
    'mac browse documents attachments download markdown',
  ),
  'projects': (
    'Projects',
    Icons.work_outline_rounded,
    'folders switch model agents',
  ),
  'sessions': (
    'Sessions',
    Icons.history_rounded,
    'cli history continue resume',
  ),
  'queue': ('Work', Icons.checklist_rounded, 'tasks night shift jobs results'),
  'mac': ('Mac', Icons.desktop_mac_rounded, 'lock wake bluetooth controls'),
  'usage': (
    'Codaur',
    Icons.bar_chart_rounded,
    'usage codeaur tokens quota cost limits',
  ),
  'ports': ('Ports', Icons.lan_outlined, 'listeners processes'),
  'sysmon': ('System', Icons.memory_rounded, 'monitor cpu ram disk battery'),
  'auth': ('Sign-ins', Icons.key_outlined, 'login authentication'),
  'claude': ('Claude', Icons.code_rounded, 'anthropic'),
  'codex': ('Codex', Icons.data_object_rounded, 'openai'),
  'antigravity': ('Antigravity', Icons.auto_awesome_outlined, 'gemini'),
  'quick': ('Quick chat', Icons.bolt_outlined, 'gemini'),
  'errors': ('Errors', Icons.bug_report_outlined, 'logs'),
  'context': ('Context', Icons.description_outlined, 'project memory'),
};

const _aliases = {'device': 'phone', 'model': 'projects'};
final toolCatalogProvider = Provider((ref) {
  final items = ref.watch(skillsProvider).valueOrNull ?? const <Skill>[];
  final entries = {for (final entry in _local) entry.id: entry};
  for (final s in items) {
    if (s.name.isEmpty || !s.enabled || entries.containsKey(s.name)) continue;
    final id = _aliases[s.name] ?? s.name;
    if (entries.containsKey(id) ||
        (_aliases.containsKey(s.name) &&
            items.any((other) => other.name == id && other.enabled))) {
      continue;
    }
    final data = _labels[id];
    entries[id] = ToolEntry(
      id,
      data?.$1 ?? '${id[0].toUpperCase()}${id.substring(1)}',
      data?.$2 ?? Icons.extension_outlined,
      data?.$3 ?? s.description,
      s,
    );
  }
  return entries;
});

final pinnedToolsProvider = Provider((ref) {
  final catalog = ref.watch(toolCatalogProvider);
  return [
    for (final id
        in ref.watch(favoritesProvider).map((id) => _aliases[id] ?? id).toSet())
      ?catalog[id],
  ];
});
