import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../core/api.dart';
import '../core/state.dart';
import '../core/theme.dart';
import '../widgets/screen_parts.dart';

String _tokens(dynamic value) {
  if (value is! num) return '—';
  for (final (scale, unit) in [(1e9, 'B'), (1e6, 'M'), (1e3, 'K')]) {
    if (value >= scale) return '${(value / scale).toStringAsFixed(1)}$unit';
  }
  return value.toStringAsFixed(0);
}

class UsageScreen extends ConsumerStatefulWidget {
  const UsageScreen({super.key});
  @override
  ConsumerState<UsageScreen> createState() => _UsageScreenState();
}

class _UsageScreenState extends ConsumerState<UsageScreen>
    with WidgetsBindingObserver {
  Timer? _timer, _pending;
  bool active = true;
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _timer = Timer.periodic(const Duration(seconds: 30), (_) {
      if (active && mounted && ModalRoute.of(context)?.isCurrent == true)
        _refresh();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _pending?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    active = state == AppLifecycleState.resumed;
    if (active && mounted) _refresh();
  }

  Future<void> _refresh() async {
    if (ref.read(usageProvider).isLoading) return;
    try {
      ref.invalidate(usageProvider);
      await ref.read(usageProvider.future);
    } catch (_) {
      // The AsyncValue renders failures, including unsuccessful automatic polls.
    }
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(usageProvider, (_, result) {
      if (result.isLoading) return;
      _pending?.cancel();
      if (result.valueOrNull?.any((p) => p['quota_refreshing'] == true) ==
          true) {
        _pending = Timer(const Duration(seconds: 5), () {
          if (mounted && active && ModalRoute.of(context)?.isCurrent == true)
            _refresh();
        });
      }
    });
    final result = ref.watch(usageProvider);
    final data = result.valueOrNull ?? const <Map<String, dynamic>>[];
    final pending = data.any((p) => p['quota_refreshing'] == true);
    return Scaffold(
      appBar: AppBar(
        title: const Text('Codaur'),
        actions: [
          IconButton(
            tooltip: 'Refresh usage',
            onPressed: result.isLoading ? null : _refresh,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
          children: [
            if (result.isLoading) const LinearProgressIndicator(),
            if (result.hasError)
              EmptyPanel(
                Icons.cloud_off_outlined,
                'Couldn’t refresh usage',
                friendlyError(result.error!),
                retry: _refresh,
              )
            else if (data.isEmpty && !result.isLoading)
              EmptyPanel(
                Icons.bar_chart_rounded,
                'No usage data',
                'Check your Mac connection and try again.',
                retry: _refresh,
              )
            else ...[
              const SectionLabel('Usage by provider'),
              if (pending)
                const Padding(
                  padding: EdgeInsets.only(bottom: 12),
                  child: Text('Checking Claude limits…'),
                ),
              for (final p in data) _ProviderCard(p),
            ],
          ],
        ),
      ),
    );
  }
}

class _ProviderCard extends StatelessWidget {
  final Map<String, dynamic> p;
  const _ProviderCard(this.p);
  @override
  Widget build(BuildContext context) {
    final type = Theme.of(context).textTheme;
    final name = p['provider']?.toString() ?? '';
    final stale = p['quota_stale'] == true;
    final limits = stale
        ? <Map>[]
        : (p['limits'] is List
              ? (p['limits'] as List)
                    .whereType<Map>()
                    .where((l) => l['pct'] is num && (l['pct'] as num).isFinite)
                    .toList()
              : <Map>[]);
    if (!stale && limits.isEmpty) {
      for (final (key, label) in [
        ('primary_pct', '5-hour'),
        ('secondary_pct', 'weekly'),
      ]) {
        if (p[key] is num) limits.add({'label': label, 'pct': p[key]});
      }
    }
    final tokens = p['today_tokens'] is num || p['total_tokens'] is num;
    final updated = p['quota_updated_at'];
    final captured = updated is num
        ? DateTime.fromMillisecondsSinceEpoch((updated * 1000).round())
        : null;
    final stats = tokens
        ? {
            'Today': _tokens(p['today_tokens']),
            'Total tokens': _tokens(p['total_tokens']),
            'Threads': p['threads'] ?? '—',
          }
        : {'Threads': p['threads'] ?? '—', 'Events': p['events'] ?? '—'};
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 10,
              runSpacing: 5,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(
                  name.isEmpty
                      ? 'Provider'
                      : name[0].toUpperCase() + name.substring(1),
                  style: type.titleMedium,
                ),
                if (p['plan'] != null)
                  StatusTag(p['plan'].toString(), GajalaColors.accent),
              ],
            ),
            const SizedBox(height: 12),
            if (limits.isEmpty)
              Text(
                p['quota_refreshing'] == true
                    ? 'Waiting for a fresh reading'
                    : p['quota_error']?.toString() ??
                          (name == 'qwen'
                              ? 'Runs locally without a quota'
                              : 'Live limits unavailable'),
                style: type.bodySmall?.copyWith(
                  color: stale
                      ? context.tone(GajalaColors.amber)
                      : context.pal.textDim,
                ),
              ),
            for (final limit in limits) _Limit(limit),
            if (captured != null)
              Text(
                '${stale ? "Last reading" : "Checked"} · ${MaterialLocalizations.of(context).formatShortMonthDay(captured)}, ${TimeOfDay.fromDateTime(captured).format(context)}',
                style: type.bodySmall,
              ),
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 12),
              child: Divider(),
            ),
            Wrap(
              spacing: 20,
              runSpacing: 10,
              children: [
                for (final stat in stats.entries)
                  Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(stat.value.toString(), style: type.titleMedium),
                      Text(stat.key, style: type.bodySmall),
                    ],
                  ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

class _Limit extends StatelessWidget {
  final Map limit;
  const _Limit(this.limit);
  @override
  Widget build(BuildContext context) {
    final pct = limit['pct'] as num;
    final value = (pct / 100).clamp(0.0, 1.0);
    final color = value >= .85
        ? context.tone(GajalaColors.danger)
        : value >= .6
        ? context.tone(GajalaColors.amber)
        : context.ink;
    final label = switch (limit['label']) {
      '5-hour' => '5 hours',
      'weekly' => 'Weekly',
      'daily requests' => 'Daily requests',
      _ => limit['label']?.toString() ?? 'Usage',
    };
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            spacing: 8,
            children: [
              Text(label, style: Theme.of(context).textTheme.bodyMedium),
              Text(
                '${pct.toStringAsFixed(pct % 1 == 0 ? 0 : 1)}% used',
                style: TextStyle(color: color, fontWeight: FontWeight.w700),
              ),
            ],
          ),
          const SizedBox(height: 6),
          LinearProgressIndicator(
            value: value,
            borderRadius: BorderRadius.circular(6),
            minHeight: 7,
            color: color,
            backgroundColor: context.pal.surfaceAlt,
          ),
          if (limit['detail'] != null)
            Text(
              limit['detail'].toString(),
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ],
      ),
    );
  }
}
