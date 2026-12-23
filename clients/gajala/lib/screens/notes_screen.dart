import '../widgets/screen_parts.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/api.dart';
import '../core/models.dart';
import '../core/state.dart';
import '../core/theme.dart';

const _kinds = ['all', 'bug', 'feature', 'idea', 'todo', 'question', 'note'];
const _names = {
  'all': 'All types',
  'todo': 'To-do',
  'bug': 'Bug',
  'feature': 'Feature',
  'idea': 'Idea',
  'note': 'Note',
  'question': 'Question',
};
const _kindColor = {
  'bug': GajalaColors.danger,
  'feature': GajalaColors.accent,
  'idea': GajalaColors.warn,
  'todo': GajalaColors.ok,
  'question': Color(0xFFB57EDC),
};

class NotesScreen extends ConsumerStatefulWidget {
  /// When true (e.g. opened from the Brain-dump home widget), pop the note
  /// composer open right away for a fast capture.
  final bool openComposer;
  const NotesScreen({super.key, this.openComposer = false});
  @override
  ConsumerState<NotesScreen> createState() => _NotesScreenState();
}

class _NotesScreenState extends ConsumerState<NotesScreen> {
  String _filter = 'all';
  String _query = '';
  String _tabFilter = 'open'; // open | closed

  @override
  void initState() {
    super.initState();
    if (widget.openComposer) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _addDialog(context);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final notesAsync = ref.watch(notesProvider(_tabFilter));
    return Scaffold(
      appBar: AppBar(
        title: const Text('Notes'),
        actions: [
          IconButton.filled(
            tooltip: 'New note',
            onPressed: () => _addDialog(context),
            icon: Icon(
              Icons.add,
              color: Theme.of(context).colorScheme.onPrimary,
            ),
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 16, 8),
            child: TextField(
              onChanged: (v) => setState(() => _query = v.trim().toLowerCase()),
              decoration: const InputDecoration(
                hintText: 'Search notes',
                prefixIcon: Icon(Icons.search_rounded),
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: Row(
              children: [
                Expanded(
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: Row(
                      children: [
                        for (final key in ['open', 'closed'])
                          Padding(
                            padding: const EdgeInsets.only(right: 6),
                            child: ChoiceChip(
                              showCheckmark: false,
                              label: Text(key == 'open' ? 'Open' : 'Closed'),
                              selected: _tabFilter == key,
                              onSelected: (_) =>
                                  setState(() => _tabFilter = key),
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
                PopupMenuButton<String>(
                  tooltip: 'Filter by type',
                  initialValue: _filter,
                  onSelected: (k) => setState(() => _filter = k),
                  itemBuilder: (_) => [
                    for (final k in _kinds)
                      PopupMenuItem(value: k, child: Text(_names[k]!)),
                  ],
                  child: Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 4,
                      vertical: 12,
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Icon(Icons.tune_rounded, color: context.ink, size: 19),
                        const SizedBox(width: 6),
                        Text(
                          _names[_filter]!,
                          style: Theme.of(context).textTheme.labelLarge,
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
          Expanded(
            child: notesAsync.when(
              data: (notes) {
                final shown = notes
                    .where(
                      (n) =>
                          (_filter == 'all' || n.kind == _filter) &&
                          '${n.title} ${n.body} ${n.project ?? ''} ${n.tags ?? ''}'
                              .toLowerCase()
                              .contains(_query),
                    )
                    .toList();
                final filtered = _query.isNotEmpty || _filter != 'all';
                if (shown.isEmpty)
                  return ListView(
                    children: [
                      EmptyPanel(
                        Icons.sticky_note_2_outlined,
                        filtered
                            ? 'No matching notes'
                            : _tabFilter == 'open'
                            ? 'No open notes'
                            : 'No closed notes',
                        filtered
                            ? 'Try another word or change the type.'
                            : _tabFilter == 'open'
                            ? 'Tap + to capture an idea or a task.'
                            : 'Notes you close will appear here.',
                      ),
                    ],
                  );
                return RefreshIndicator(
                  onRefresh: () async =>
                      ref.invalidate(notesProvider(_tabFilter)),
                  child: ListView.builder(
                    physics: const AlwaysScrollableScrollPhysics(),
                    keyboardDismissBehavior:
                        ScrollViewKeyboardDismissBehavior.onDrag,
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
                    itemCount: shown.length,
                    itemBuilder: (_, i) => _NoteCard(shown[i], ref),
                  ),
                );
              },
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (e, _) => Center(
                child: Text(
                  friendlyError(e),
                  style: const TextStyle(color: GajalaColors.danger),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _addDialog(BuildContext context) async {
    final title = TextEditingController();
    final body = TextEditingController();
    var kind = 'todo';
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setLocal) => AlertDialog(
          backgroundColor: context.pal.surface,
          scrollable: true,
          title: const Text('New note'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: title,
                decoration: const InputDecoration(hintText: 'Title'),
                autofocus: true,
              ),
              const SizedBox(height: 10),
              TextField(
                controller: body,
                decoration: const InputDecoration(
                  hintText: 'Details (optional)',
                ),
                maxLines: 3,
              ),
              const SizedBox(height: 10),
              Wrap(
                spacing: 6,
                children: ['bug', 'feature', 'idea', 'todo', 'question']
                    .map(
                      (k) => ChoiceChip(
                        label: Text(_names[k]!),
                        selected: kind == k,
                        onSelected: (_) => setLocal(() => kind = k),
                      ),
                    )
                    .toList(),
              ),
            ],
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('Save note'),
            ),
          ],
        ),
      ),
    );
    if (ok == true && title.text.trim().isNotEmpty) {
      final api = ref.read(apiProvider);
      try {
        await api!.createNote(
          kind: kind,
          title: title.text.trim(),
          body: body.text.trim(),
        );
        ref.invalidate(notesProvider('open'));
        ref.invalidate(notesProvider('closed'));
      } catch (e) {
        if (context.mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(friendlyError(e)),
              backgroundColor: GajalaColors.danger,
            ),
          );
        }
      }
    }
  }
}

class _NoteCard extends StatelessWidget {
  final Note note;
  final WidgetRef ref;
  const _NoteCard(this.note, this.ref);

  @override
  Widget build(BuildContext context) {
    final color = _kindColor[note.kind] ?? context.pal.textDim;
    final isClosed = note.status == 'closed';

    return Dismissible(
      key: ValueKey(note.id),
      direction: isClosed ? DismissDirection.none : DismissDirection.startToEnd,
      background: _swipeBg(
        Alignment.centerLeft,
        Icons.check,
        GajalaColors.ok,
        'Done',
      ),
      // No secondary (right) background: close requires explicit action with reason
      confirmDismiss: isClosed ? (_) async => false : null,
      onDismissed: (dir) async {
        if (dir == DismissDirection.startToEnd) {
          final api = ref.read(apiProvider);
          await api?.setNoteStatus(note.id, 'done');
          ref.invalidate(notesProvider('open'));
          ref.invalidate(notesProvider('closed'));
          if (context.mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              SnackBar(
                content: Text('#${note.id} done'),
                duration: const Duration(seconds: 1),
              ),
            );
          }
        }
      },
      child: Card(
        margin: const EdgeInsets.only(bottom: 8),
        child: InkWell(
          onTap: note.body.isEmpty
              ? null
              : () => showDialog(
                  context: context,
                  builder: (c) => AlertDialog(
                    backgroundColor: context.pal.surface,
                    title: Text(note.title),
                    content: SingleChildScrollView(
                      child: SelectableText(note.body),
                    ),
                    actions: [
                      TextButton(
                        onPressed: () => Navigator.pop(c),
                        child: const Text('Close'),
                      ),
                    ],
                  ),
                ),

          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 2, 8, 14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Wrap(
                        spacing: 10,
                        runSpacing: 6,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          StatusTag(_names[note.kind] ?? note.kind, color),
                          if (note.project?.isNotEmpty == true)
                            Text(
                              note.project!,
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                        ],
                      ),
                    ),
                    if (isClosed)
                      IconButton(
                        tooltip: 'Reopen',
                        icon: const Icon(Icons.unarchive_outlined, size: 21),
                        onPressed: () => _reopen(context),
                      )
                    else ...[
                      if (note.kind == 'todo' && note.queueJobId == null)
                        IconButton(
                          tooltip: 'Move to queue',
                          color: Theme.of(context).colorScheme.primary,
                          icon: const Icon(
                            Icons.playlist_add_rounded,
                            size: 24,
                          ),
                          onPressed: () => _convertToQueue(context),
                        ),
                      IconButton(
                        tooltip: 'Close',
                        icon: const Icon(Icons.archive_outlined, size: 21),
                        onPressed: () => _closeDialog(context),
                      ),
                    ],
                  ],
                ),
                Padding(
                  padding: const EdgeInsets.only(right: 8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        note.title,
                        style: Theme.of(context).textTheme.titleMedium,
                      ),
                      if (note.body.trim().isNotEmpty)
                        Padding(
                          padding: const EdgeInsets.only(top: 4),
                          child: Text(
                            note.body,
                            maxLines: 3,
                            overflow: TextOverflow.ellipsis,
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                      if (isClosed && note.closeReason != null) ...[
                        const SizedBox(height: 6),
                        Text(
                          'Closed: ${note.closeReason}',
                          style: TextStyle(
                            color: context.pal.textDim,
                            fontSize: 11,
                            fontStyle: FontStyle.italic,
                          ),
                        ),
                      ],

                      if (note.queueJobId != null)
                        Padding(
                          padding: const EdgeInsets.only(top: 4),
                          child: Text(
                            'Queue #${note.queueJobId} · ${note.queueJobStatus ?? 'linked'}',
                            style: Theme.of(context).textTheme.bodySmall,
                          ),
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _closeDialog(BuildContext context) async {
    final reasonCtrl = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        backgroundColor: context.pal.surface,
        title: const Text('Close note'),
        content: TextField(
          controller: reasonCtrl,
          decoration: const InputDecoration(
            hintText: 'Reason for closing (optional)',
          ),
          maxLines: 3,
          autofocus: true,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(c, true),
            child: const Text('Close'),
          ),
        ],
      ),
    );
    if (ok == true) {
      try {
        final api = ref.read(apiProvider);
        await api?.closeNote(note.id, reason: reasonCtrl.text.trim());
        ref.invalidate(notesProvider('open'));
        ref.invalidate(notesProvider('closed'));
        if (context.mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text('#${note.id} closed'),
              duration: const Duration(seconds: 1),
            ),
          );
        }
      } catch (e) {
        if (context.mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(friendlyError(e)),
              backgroundColor: GajalaColors.danger,
            ),
          );
        }
      }
    }
  }

  Future<void> _reopen(BuildContext context) async {
    try {
      final api = ref.read(apiProvider);
      await api?.reopenNote(note.id);
      ref.invalidate(notesProvider('open'));
      ref.invalidate(notesProvider('closed'));
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('#${note.id} reopened'),
            duration: const Duration(seconds: 1),
          ),
        );
      }
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(friendlyError(e)),
            backgroundColor: GajalaColors.danger,
          ),
        );
      }
    }
  }

  Future<void> _convertToQueue(BuildContext context) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        backgroundColor: context.pal.surface,
        title: const Text('Move to queue?'),
        content: const Text(
          'This creates a draft in Work and moves the '
          'note to Closed. Both remain recoverable.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(c, false),
            child: const Text('Cancel'),
          ),
          FilledButton.icon(
            onPressed: () => Navigator.pop(c, true),
            icon: const Icon(Icons.arrow_forward),
            label: const Text('Move'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    try {
      final job = await ref.read(apiProvider)?.convertNoteToQueue(note.id);
      ref.invalidate(notesProvider('open'));
      ref.invalidate(notesProvider('closed'));
      ref.invalidate(queueProvider);
      if (context.mounted && job != null) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Moved to Draft task #${job.id} · refine when ready'),
          ),
        );
      }
    } catch (e) {
      if (context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(friendlyError(e)),
            backgroundColor: GajalaColors.danger,
          ),
        );
      }
    }
  }

  Widget _swipeBg(Alignment a, IconData i, Color c, String label) => Container(
    color: c.withValues(alpha: .25),
    alignment: a,
    padding: const EdgeInsets.symmetric(horizontal: 20),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Icon(i, color: c),
        const SizedBox(width: 6),
        Text(
          label,
          style: TextStyle(color: c, fontWeight: FontWeight.w600),
        ),
      ],
    ),
  );
}
