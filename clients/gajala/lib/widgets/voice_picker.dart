import 'package:flutter/material.dart';

import '../core/voice_preferences.dart';
import '../core/storage.dart';
import '../core/voice.dart';

class VoicePicker extends StatefulWidget {
  final VoicePreferences preferences;
  const VoicePicker({super.key, required this.preferences});

  @override
  State<VoicePicker> createState() => _VoicePickerState();
}

class _VoicePickerState extends State<VoicePicker> {
  List<VoiceOption> voices = const [];
  VoiceOption? selected;
  String? error;
  bool loading = true;
  bool previewing = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final found = await widget.preferences.available();
      final chosen = await widget.preferences.selected(found);
      if (!mounted) return;
      setState(() {
        voices = found;
        selected = chosen;
        loading = false;
      });
    } catch (e) {
      if (mounted)
        setState(() {
          loading = false;
          error = 'Could not read phone voices: $e';
        });
    }
  }

  Future<void> _select(VoiceOption? voice) async {
    if (voice == null) return;
    setState(() => selected = voice);
  }

  Future<void> _preview() async {
    final voice = selected;
    if (voice == null || previewing) return;
    setState(() {
      previewing = true;
      error = null;
    });
    try {
      await widget.preferences.preview(voice);
    } catch (e) {
      if (mounted) setState(() => error = 'Preview failed: $e');
    } finally {
      if (mounted) setState(() => previewing = false);
    }
  }

  Future<void> _openSettings() async {
    try {
      await widget.preferences.openEngineSettings();
    } catch (e) {
      if (mounted) setState(() => error = 'Could not open voice settings: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    if (loading) return const Center(child: CircularProgressIndicator());
    if (voices.isEmpty) {
      return Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text(
            'No Indian English voice is installed on this phone.',
            textAlign: TextAlign.center,
          ),
          const SizedBox(height: 10),
          OutlinedButton.icon(
            onPressed: _openSettings,
            icon: const Icon(Icons.settings_voice),
            label: const Text('Install or manage voices'),
          ),
          if (error != null)
            Text(
              error!,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
        ],
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (!voices.any((voice) => voice.isIndianEnglish))
          TextButton(
            onPressed: _openSettings,
            child: const Text('Install Indian English voices'),
          ),
        DropdownButtonFormField<VoiceOption>(
          isExpanded: true,
          value: selected,
          decoration: const InputDecoration(
            labelText: 'Offline speaking voice',
          ),
          items: [
            for (final voice in voices)
              DropdownMenuItem(
                value: voice,
                child: Text(voice.label, overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: _select,
        ),
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton.icon(
            onPressed: selected == null || previewing ? null : _preview,
            icon: previewing
                ? const SizedBox(
                    width: 16,
                    height: 16,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.volume_up),
            label: Text(previewing ? 'Speaking…' : 'Preview voice'),
          ),
        ),
        TextButton(
          onPressed: selected == null || previewing
              ? null
              : () async {
                  try {
                    await widget.preferences.select(selected!);
                    if (mounted)
                      ScaffoldMessenger.of(context).showSnackBar(
                        const SnackBar(content: Text('Voice saved.')),
                      );
                  } catch (e) {
                    if (mounted) setState(() => error = e.toString());
                  }
                },
          child: const Text('Save voice'),
        ),
        if (error != null)
          Text(
            error!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
      ],
    );
  }
}

class ReplyVoicePicker extends StatefulWidget {
  const ReplyVoicePicker({super.key});
  @override
  State<ReplyVoicePicker> createState() => _ReplyVoicePickerState();
}

class _ReplyVoicePickerState extends State<ReplyVoicePicker> {
  String? selected, playing, error;
  bool saving = false;

  @override
  void initState() {
    super.initState();
    Storage.replyVoice()
        .then((value) {
          if (mounted) setState(() => selected = value);
        })
        .catchError((_) {
          if (mounted)
            setState(() => error = 'Could not load the saved voice.');
        });
  }

  @override
  void dispose() {
    if (playing != null) Voice.instance.stopSpeaking();
    super.dispose();
  }

  Future<void> select(String name) async {
    setState(() {
      saving = true;
      error = null;
    });
    try {
      await Storage.setReplyVoice(name);
      if (mounted) setState(() => selected = name);
    } catch (_) {
      if (mounted) setState(() => error = 'Could not save the voice.');
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Future<void> preview(String name) async {
    if (playing != null) {
      await Voice.instance.stopSpeaking();
      return;
    }
    setState(() {
      playing = name;
      error = null;
    });
    try {
      await Voice.instance.previewReply(name);
    } catch (_) {
      if (mounted) setState(() => error = 'Could not play the sample.');
    } finally {
      if (mounted) setState(() => playing = null);
    }
  }

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(12, 14, 12, 4),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text('Reply voice', style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 6),
        Text(
          'Google reads short public Gemini answers and selected fixed phrases. Private replies, locked sessions and connection or quota failures use your phone’s offline voice.',
          style: Theme.of(context).textTheme.bodySmall,
        ),
        for (final name in Storage.replyVoices)
          ListTile(
            contentPadding: EdgeInsets.zero,
            selected: selected == name,
            leading: Icon(
              selected == name
                  ? Icons.radio_button_checked
                  : Icons.radio_button_off,
            ),
            title: Text(name == 'Offline' ? 'Offline only' : name),
            onTap: saving || selected == null ? null : () => select(name),
            trailing: name == 'Offline'
                ? null
                : IconButton(
                    tooltip: playing == name ? 'Stop sample' : 'Preview $name',
                    icon: Icon(
                      playing == name
                          ? Icons.stop_circle_outlined
                          : Icons.play_circle_outline,
                    ),
                    onPressed: playing != null && playing != name
                        ? null
                        : () => preview(name),
                  ),
          ),
        if (error != null)
          Text(
            error!,
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
      ],
    ),
  );
}
