import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/state.dart';
import 'tool_catalog.dart';

class QuickAccessButton extends StatelessWidget {
  const QuickAccessButton({super.key});

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: 'Quick access',
    icon: const Icon(Icons.apps_rounded),
    onPressed: () => showTools(context),
  );
}

Future<void> showTools(BuildContext context) async {
  final target = await showModalBottomSheet<ToolEntry>(
    context: context,
    useSafeArea: true,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (sheet) => Padding(
      padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(sheet).bottom),
      child: FractionallySizedBox(
        heightFactor: .86,
        child: SafeArea(
          top: false,
          child: ToolDirectory(onOpen: (tool) => Navigator.pop(sheet, tool)),
        ),
      ),
    ),
  );
  if (context.mounted && target != null) await target.open(context);
}

class ChatShortcuts extends StatelessWidget {
  const ChatShortcuts({super.key});

  // The nested chat Scaffold consumes keyboard insets before laying out its body.
  @override
  Widget build(BuildContext context) =>
      MediaQuery.fromView(view: View.of(context), child: const _ChatPins());
}

class _ChatPins extends ConsumerWidget {
  const _ChatPins();
  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final pins = ref.watch(pinnedToolsProvider).take(4).toList();
    if (pins.isEmpty ||
        MediaQuery.sizeOf(context).height < 500 ||
        MediaQuery.viewInsetsOf(context).bottom > 0) {
      return const SizedBox.shrink();
    }
    return Padding(
      padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
      child: _Pins(
        items: pins,
        compact: true,
        onOpen: (tool) => tool.open(context),
      ),
    );
  }
}

Color _accent(BuildContext context, String id) {
  final dark = Theme.of(context).brightness == Brightness.dark;
  final pair = switch (id) {
    'home' || 'notes' || 'ports' => (0xff087761, 0xff6bdfbf),
    'terminal' ||
    'diary' ||
    'voice-settings' ||
    'projects' => (0xff6544b0, 0xffc6aeff),
    'filemanager' || 'usage' || 'send-mac' => (0xff99550b, 0xffffc373),
    'reminders' || 'errors' => (0xffac3b57, 0xffff99b4),
    _ => (0xff255dae, 0xff98bdff),
  };
  return Color(dark ? pair.$2 : pair.$1);
}

class _Pins extends StatelessWidget {
  final List<ToolEntry> items;
  final ValueChanged<ToolEntry> onOpen;
  final bool compact;
  const _Pins({
    required this.items,
    required this.onOpen,
    this.compact = false,
  });

  @override
  Widget build(BuildContext context) {
    final colors = Theme.of(context).colorScheme;
    final scale = MediaQuery.textScalerOf(context).scale(12) / 12;
    return LayoutBuilder(
      builder: (context, constraints) {
        final cols = (constraints.maxWidth / (72 * scale)).floor().clamp(2, 4);
        final scroll =
            compact &&
            (cols < items.length || items.any((e) => e.label.length > 9));
        Widget tile(ToolEntry item) {
          final ink = _accent(context, item.id);
          return Material(
            color: compact
                ? colors.surfaceContainerLow
                : ink.withValues(alpha: .095),
            borderRadius: BorderRadius.circular(16),
            child: InkWell(
              borderRadius: BorderRadius.circular(16),
              onTap: () => onOpen(item),
              child: ConstrainedBox(
                constraints: BoxConstraints(minHeight: compact ? 52 : 86),
                child: Padding(
                  padding: EdgeInsets.symmetric(
                    horizontal: 4,
                    vertical: compact ? 5 : 10,
                  ),
                  child: Column(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Icon(item.icon, size: compact ? 20 : 26, color: ink),
                      SizedBox(height: compact ? 3 : 7),
                      Text(
                        item.label,
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: compact ? 11.5 : 12.5,
                          height: 1.16,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          );
        }

        if (scroll) {
          return SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(
              children: [
                for (final item in items)
                  Padding(
                    padding: const EdgeInsets.only(right: 6),
                    child: SizedBox(width: 96 * scale, child: tile(item)),
                  ),
              ],
            ),
          );
        }
        final count = compact ? items.length : cols;
        return Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final item in items)
              SizedBox(
                width: (constraints.maxWidth - 6 * (count - 1)) / count,
                child: tile(item),
              ),
          ],
        );
      },
    );
  }
}

class ToolDirectory extends ConsumerStatefulWidget {
  final ValueChanged<ToolEntry> onOpen;
  const ToolDirectory({super.key, required this.onOpen});
  @override
  ConsumerState<ToolDirectory> createState() => _DirectoryState();
}

class _DirectoryState extends ConsumerState<ToolDirectory> {
  final search = TextEditingController();
  final scroll = ScrollController();
  bool edit = false;

  @override
  void dispose() {
    search.dispose();
    scroll.dispose();
    super.dispose();
  }

  void refresh() {
    if (scroll.hasClients) scroll.jumpTo(0);
    setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final c = theme.colorScheme;
    final tools = ref.watch(toolCatalogProvider);
    final available = ref.watch(skillsProvider);
    final pins = ref.watch(pinnedToolsProvider);
    final query = search.text.trim();
    final matches = tools.values.where((tool) => tool.matches(query)).toList();
    final grouped = toolGroups.values.expand((list) => list).toSet();
    final groups = <String, List<String>>{
      ...toolGroups,
      'More skills': tools.keys.where((id) => !grouped.contains(id)).toList(),
    };
    Widget heading(String text) => Padding(
      padding: const EdgeInsets.fromLTRB(3, 17, 0, 8),
      child: Text(
        text,
        style: theme.textTheme.titleSmall?.copyWith(
          fontWeight: FontWeight.w700,
        ),
      ),
    );
    Widget row(ToolEntry tool, {int? index}) {
      final pinned = pins.contains(tool);
      final pin = edit || query.isNotEmpty;
      final color = _accent(context, tool.id);
      return ListTile(
        key: ValueKey(tool.id),
        dense: true,
        minTileHeight: 50,
        minLeadingWidth: 30,
        horizontalTitleGap: 12,
        contentPadding: const EdgeInsets.only(left: 12, right: 6),
        leading: Container(
          width: 32,
          height: 32,
          decoration: BoxDecoration(
            color: color.withValues(alpha: .10),
            borderRadius: BorderRadius.circular(10),
          ),
          child: Icon(tool.icon, size: 19, color: color),
        ),
        title: Text(
          tool.label,
          style: theme.textTheme.bodyMedium?.copyWith(
            fontWeight: FontWeight.w500,
          ),
        ),
        trailing: pin
            ? Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  IconButton(
                    tooltip: '${pinned ? "Unpin" : "Pin"} ${tool.label}',
                    icon: Icon(
                      pinned ? Icons.push_pin_rounded : Icons.push_pin_outlined,
                      size: 19,
                      color: pinned ? c.primary : c.onSurfaceVariant,
                    ),
                    onPressed: () =>
                        ref.read(favoritesProvider.notifier).toggle(tool.id),
                  ),
                  if (index != null)
                    ReorderableDragStartListener(
                      index: index,
                      child: const SizedBox.square(
                        dimension: 48,
                        child: Icon(Icons.drag_handle_rounded),
                      ),
                    ),
                ],
              )
            : Icon(Icons.chevron_right_rounded, size: 20, color: c.outline),
        onTap: edit
            ? () => ref.read(favoritesProvider.notifier).toggle(tool.id)
            : () => widget.onOpen(tool),
      );
    }

    Widget panel(List<ToolEntry> entries) => Material(
      color: c.surface,
      clipBehavior: Clip.antiAlias,
      borderRadius: BorderRadius.circular(18),
      child: Column(
        children: [
          for (final tool in entries) ...[
            if (tool != entries.first)
              Divider(
                indent: 56,
                height: 1,
                color: c.outlineVariant.withValues(alpha: .45),
              ),
            row(tool),
          ],
        ],
      ),
    );
    final sections = {
      for (final group in groups.entries)
        group.key: [
          for (final id in group.value)
            if (tools[id] case final tool?)
              if (!pins.contains(tool)) tool,
        ],
    };
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 4),
          child: TextField(
            controller: search,
            textInputAction: TextInputAction.search,
            onChanged: (_) => refresh(),
            onSubmitted: (_) {
              if (matches.length == 1 && !edit) widget.onOpen(matches.single);
            },
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search_rounded),
              hintText: 'Search tools',
              filled: true,
              fillColor: c.surfaceContainerHighest.withValues(alpha: .6),
              contentPadding: const EdgeInsets.symmetric(vertical: 12),
              enabledBorder: OutlineInputBorder(
                borderSide: BorderSide.none,
                borderRadius: BorderRadius.circular(16),
              ),
              border: OutlineInputBorder(
                borderSide: BorderSide.none,
                borderRadius: BorderRadius.circular(16),
              ),
              suffixIcon: search.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: 'Clear search',
                      icon: const Icon(Icons.close_rounded),
                      onPressed: () {
                        search.clear();
                        refresh();
                      },
                    ),
            ),
          ),
        ),
        Expanded(
          child: ListView(
            controller: scroll,
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
            children: [
              if (query.isEmpty) ...[
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        'Pinned',
                        style: theme.textTheme.titleMedium?.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    TextButton.icon(
                      icon: Icon(
                        edit ? Icons.check_rounded : Icons.edit_outlined,
                        size: 16,
                      ),
                      label: Text(edit ? 'Done' : 'Edit'),
                      onPressed: () {
                        FocusManager.instance.primaryFocus?.unfocus();
                        setState(() => edit = !edit);
                      },
                    ),
                  ],
                ),
                if (edit) ...[
                  Text(
                    'Drag to reorder. The first four appear in chat.',
                    style: theme.textTheme.bodySmall,
                  ),
                  const SizedBox(height: 8),
                  ReorderableListView(
                    shrinkWrap: true,
                    physics: const NeverScrollableScrollPhysics(),
                    buildDefaultDragHandles: false,
                    onReorderItem: (from, to) => ref
                        .read(favoritesProvider.notifier)
                        .reorderVisible(
                          pins.map((t) => t.id).toList(),
                          from,
                          to,
                        ),
                    children: [
                      for (var i = 0; i < pins.length; i++)
                        row(pins[i], index: i),
                    ],
                  ),
                ] else if (pins.isNotEmpty)
                  _Pins(items: pins, onOpen: widget.onOpen)
                else
                  const Text('Tap Edit to pin shortcuts here and in chat.'),
              ],
              if (available.isLoading) const LinearProgressIndicator(),
              if (available.hasError)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  title: const Text('Some tools could not load.'),
                  trailing: TextButton(
                    onPressed: () => ref.invalidate(skillsProvider),
                    child: const Text('Retry'),
                  ),
                ),
              if (query.isNotEmpty) ...[
                heading(edit ? 'Choose pins' : 'Results'),
                if (matches.isNotEmpty)
                  panel(matches)
                else if (!available.isLoading)
                  const Text('No matching tools. Try a different name.'),
              ] else
                for (final section in sections.entries)
                  if (section.value.isNotEmpty) ...[
                    heading(section.key),
                    panel(section.value),
                  ],
            ],
          ),
        ),
      ],
    );
  }
}
