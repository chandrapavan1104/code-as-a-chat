import '../widgets/screen_parts.dart';
import '../widgets/quick_access.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/api.dart';
import '../core/models.dart';
import '../core/state.dart';
import '../core/storage.dart';
import '../core/theme.dart';
import '../core/update.dart';
import 'home_shell.dart';
import 'trading_screen.dart';
import 'work_result_screen.dart';

/// Alerts tab — the durable inbox of everything Gajala tells you: needs-input
/// questions, job status, night reports, "new build ready", reminders.
class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});

  @override
  ConsumerState<NotificationsScreen> createState() => _AlertsState();
}

class _AlertsState extends ConsumerState<NotificationsScreen> {
  int filter = 0;
  @override
  Widget build(BuildContext context) {
    final data = ref.watch(notificationsProvider);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Alerts'),
        actions: [
          const QuickAccessButton(),
          if ((data.valueOrNull?.unread ?? 0) > 0)
            IconButton(
              tooltip: 'Mark all read',
              onPressed: () async {
                await ref.read(apiProvider)?.markAllRead();
                ref.invalidate(notificationsProvider);
                ref.invalidate(unreadCountProvider);
              },
              icon: const Icon(Icons.done_all_rounded),
            ),
        ],
      ),
      body: data.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => Center(
          child: Text(
            friendlyError(e),
            style: const TextStyle(color: GajalaColors.danger),
          ),
        ),
        data: (d) {
          final items = d.items.where((n) => n.status != 'dismissed').toList();
          final groups = [
            items,
            items.where((n) => n.isUnread).toList(),
            items
                .where((n) => n.needsResponse && n.status != 'answered')
                .toList(),
          ];
          final visible = groups[filter];
          return Column(
            children: [
              SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.symmetric(horizontal: 16),
                child: Row(
                  children: [
                    for (final (index, label) in [
                      'All',
                      'Unread',
                      'Needs reply',
                    ].indexed)
                      Padding(
                        padding: const EdgeInsets.only(right: 6),
                        child: ChoiceChip(
                          label: Text(
                            index == 0
                                ? label
                                : '$label  ${groups[index].length}',
                          ),
                          selected: filter == index,
                          showCheckmark: false,
                          onSelected: (_) => setState(() => filter = index),
                        ),
                      ),
                  ],
                ),
              ),
              Expanded(
                child: RefreshIndicator(
                  onRefresh: () async {
                    ref.invalidate(notificationsProvider);
                    ref.invalidate(unreadCountProvider);
                  },
                  child: ListView.builder(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 10, 16, 24),
                    itemCount: visible.isEmpty ? 1 : visible.length,
                    itemBuilder: (_, i) => visible.isEmpty
                        ? EmptyPanel(
                            Icons.notifications_none_rounded,
                            [
                              'No alerts yet',
                              'All caught up',
                              'No replies needed',
                            ][filter],
                            filter == 0
                                ? 'Reminders and work updates appear here.'
                                : 'Check All for earlier alerts.',
                          )
                        : _NotifTile(visible[i], key: ValueKey(visible[i].id)),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}

({Color color, IconData icon}) _typeStyle(String type) {
  switch (type) {
    case 'queue_input':
      return (color: GajalaColors.amber, icon: Icons.help_outline);
    case 'queue_status':
      return (color: GajalaColors.violet, icon: Icons.task_alt);
    case 'night_report':
      return (color: GajalaColors.blue, icon: Icons.nightlight_round);
    case 'gajala_update':
      return (color: GajalaColors.green, icon: Icons.system_update);
    case 'reminder':
      return (color: GajalaColors.pink, icon: Icons.alarm);
    case 'trade_ticket':
      return (color: GajalaColors.warn, icon: Icons.request_quote_outlined);
    case 'trade_status':
      return (color: GajalaColors.teal, icon: Icons.show_chart);
    default:
      return (color: GajalaColors.teal, icon: Icons.notifications);
  }
}

class _NotifTile extends ConsumerWidget {
  final AppNotification n;
  const _NotifTile(this.n, {super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final st = _typeStyle(n.type);
    final pal = context.pal;
    final answered = n.status == 'answered';
    return Dismissible(
      key: ValueKey('notif-${n.id}'),
      direction: DismissDirection.endToStart,
      background: Container(
        alignment: Alignment.centerRight,
        padding: const EdgeInsets.symmetric(horizontal: 20),
        margin: const EdgeInsets.only(bottom: 8),
        decoration: BoxDecoration(
          color: GajalaColors.danger.withValues(alpha: .16),
          borderRadius: BorderRadius.circular(12),
        ),
        child: const Icon(Icons.delete, color: GajalaColors.danger),
      ),
      onDismissed: (_) async {
        await ref.read(apiProvider)?.dismissNotification(n.id);
        ref.invalidate(notificationsProvider);
        ref.invalidate(unreadCountProvider);
      },
      child: Card(
        margin: const EdgeInsets.only(bottom: 10),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => _onTap(context, ref),
          child: Padding(
            padding: const EdgeInsets.all(15),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Align(
                        alignment: Alignment.centerLeft,
                        child: StatusTag(
                          switch (n.type) {
                            'queue_input' => 'Work request',
                            'queue_status' => 'Work',
                            'night_report' => 'Night shift',
                            'trade_ticket' || 'trade_status' => 'Trading',
                            'gajala_update' => 'App update',
                            'reminder' => 'Reminder',
                            _ => 'Notification',
                          },
                          st.color,
                          icon: st.icon,
                        ),
                      ),
                    ),
                    if (n.createdAt != null)
                      Text(
                        _stamp(context, n.createdAt!),
                        style: Theme.of(context).textTheme.bodySmall,
                      ),
                    if (n.isUnread) ...[
                      const SizedBox(width: 8),
                      Semantics(
                        label: 'Unread',
                        child: CircleAvatar(
                          radius: 4,
                          backgroundColor: context.ink,
                        ),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 10),
                Text(
                  n.title,
                  style: Theme.of(context).textTheme.titleMedium?.copyWith(
                    fontWeight: n.isUnread ? FontWeight.w800 : FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 5),
                Text(
                  answered && n.response?.isNotEmpty == true
                      ? 'Your reply · ${n.response}'
                      : n.body,
                  style: Theme.of(
                    context,
                  ).textTheme.bodyMedium?.copyWith(color: pal.textDim),
                  maxLines: 4,
                  overflow: TextOverflow.ellipsis,
                ),
                if (n.needsResponse && !answered)
                  Padding(
                    padding: const EdgeInsets.only(top: 10),
                    child: Text(
                      'Reply →',
                      style: Theme.of(
                        context,
                      ).textTheme.labelLarge?.copyWith(color: context.ink),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  String _stamp(BuildContext context, double epoch) {
    final at = DateTime.fromMillisecondsSinceEpoch((epoch * 1000).round());
    final locale = MaterialLocalizations.of(context);
    return DateUtils.isSameDay(at, DateTime.now())
        ? TimeOfDay.fromDateTime(at).format(context)
        : locale.formatShortMonthDay(at);
  }

  Future<void> _onTap(BuildContext context, WidgetRef ref) async {
    final api = ref.read(apiProvider);
    if (n.isUnread) {
      await api?.markRead(n.id);
      ref.invalidate(notificationsProvider);
      ref.invalidate(unreadCountProvider);
    }
    if (!context.mounted) return;
    switch (n.type) {
      case 'queue_input':
        if (n.status != 'answered') await _answerSheet(context, ref);
        break;
      case 'queue_status':
        if (n.refId != null) {
          await showWorkResult(context, n.refId!);
        } else {
          context.findAncestorStateOfType<HomeShellState>()?.go(1);
        }
        break;
      case 'night_report':
        context.findAncestorStateOfType<HomeShellState>()?.go(1); // Tasks
        break;
      case 'gajala_update':
        await _runUpdate(context, ref);
        break;
      case 'trade_ticket':
        if (n.refId != null) await showTicketSheet(context, ref, n.refId!);
        ref.invalidate(notificationsProvider);
        break;
      case 'trade_status':
        await Navigator.of(
          context,
        ).push(MaterialPageRoute(builder: (_) => const TradingScreen()));
        break;
    }
  }

  Future<void> _answerSheet(BuildContext context, WidgetRef ref) async {
    final reply = TextEditingController();
    await showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: context.pal.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
      ),
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(
          20,
          18,
          20,
          MediaQuery.of(ctx).viewInsets.bottom + 20,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(n.title, style: Theme.of(ctx).textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(
              n.body,
              style: TextStyle(color: context.pal.textDim, fontSize: 13),
            ),
            const SizedBox(height: 14),
            TextField(
              controller: reply,
              autofocus: true,
              minLines: 1,
              maxLines: 4,
              decoration: const InputDecoration(
                hintText: 'Your answer — the agent continues with it',
              ),
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                icon: const Icon(Icons.send),
                label: const Text('Send & re-run'),
                onPressed: () async {
                  if (reply.text.trim().isEmpty) return;
                  try {
                    await ref
                        .read(apiProvider)
                        ?.respondNotification(
                          n.id,
                          reply.text.trim(),
                          deviceKey: await Storage.shellDeviceKey(),
                        );
                    ref.invalidate(notificationsProvider);
                    ref.invalidate(unreadCountProvider);
                    ref.invalidate(queueProvider);
                    if (ctx.mounted) Navigator.pop(ctx);
                    if (context.mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(
                          content: Text(
                            'Sent — the task is running with your answer.',
                          ),
                        ),
                      );
                    }
                  } catch (e) {
                    if (ctx.mounted) {
                      ScaffoldMessenger.of(ctx).showSnackBar(
                        SnackBar(
                          content: Text(friendlyError(e)),
                          backgroundColor: GajalaColors.danger,
                        ),
                      );
                    }
                  }
                },
              ),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _runUpdate(BuildContext context, WidgetRef ref) async {
    final api = ref.read(apiProvider);
    if (api == null) return;
    final messenger = ScaffoldMessenger.of(context);
    final info = await UpdateService.check(api);
    if (info == null) {
      messenger.showSnackBar(
        const SnackBar(content: Text('Already up to date.')),
      );
      return;
    }
    messenger.showSnackBar(
      const SnackBar(content: Text('Downloading update…')),
    );
    final err = await UpdateService.downloadAndInstall(api, info, (_) {});
    if (err != null) {
      messenger.showSnackBar(
        SnackBar(
          content: Text('Update failed: $err'),
          backgroundColor: GajalaColors.danger,
        ),
      );
    }
  }
}
