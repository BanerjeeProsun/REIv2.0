import 'dart:math' as math;

import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_orb.dart';

class ChatPage extends StatefulWidget {
  const ChatPage({super.key, required this.store, required this.onPrivacy});
  final ReiStore store;
  final VoidCallback onPrivacy;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final _input = TextEditingController();
  final _focus = FocusNode();
  bool _typing = false;
  bool _expanded = false;
  String? _expandedId;

  @override
  void initState() {
    super.initState();
    widget.store.addListener(_consumeDraft);
  }

  void _consumeDraft() {
    final draft = widget.store.draftInput;
    if (draft == null) return;
    widget.store.consumeDraftInput();
    setState(() {
      _typing = true;
      _input.text = draft;
    });
    _focus.requestFocus();
  }

  @override
  void dispose() {
    widget.store.removeListener(_consumeDraft);
    _input.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _send() {
    if (!widget.store.bridgeConnected ||
        !widget.store.typingReady ||
        _input.text.trim().isEmpty) {
      return;
    }
    widget.store.sendTextMessage(_input.text);
    _input.clear();
    setState(() => _typing = false);
  }

  @override
  Widget build(BuildContext context) {
    final store = widget.store;
    final palette = ReiPalette.of(context);
    final dark = Theme.of(context).brightness == Brightness.dark;
    final canvas = dark ? const Color(0xff101216) : const Color(0xfff3f4f5);
    final last = store.latestMessage;
    final isBusy = store.coreState.isInterruptible;
    final active =
        !store.isLocked && (store.partialTranscript.isNotEmpty || last != null);
    final caption = store.isLocked
        ? 'Verify your identity'
        : store.partialTranscript.isNotEmpty
        ? store.partialTranscript
        : last?.text ?? store.startupStatus;
    final stateLabel = store.statusText == 'Transcribing…' ? store.statusText : store.isLocked
        ? ''
        : store.partialTranscript.isNotEmpty
        ? 'Listening'
        : active
        ? (isBusy
              ? store.statusText
              : last?.isUser == true
              ? 'You'
              : 'Rei')
        : '';
    final battery = store.isLocked ? null : last?.presentation?['battery'];
    final files = store.isLocked ? null : last?.presentation?['files'];
    final percent = battery is Map ? battery['percent'] : null;
    final expanded = _expanded && _expandedId == last?.id;
    return ColoredBox(
      color: canvas,
      child: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(28, 16, 24, 0),
              child: Row(
                children: [
                  Text(
                    'Rei',
                    style: TextStyle(
                      fontFamily: 'Inter',
                      fontSize: 21,
                      letterSpacing: -1.3,
                      fontWeight: FontWeight.w600,
                      color: palette.primary,
                    ),
                  ),
                  const Spacer(),
                  if (!store.isLocked)
                    TextButton.icon(
                      onPressed: widget.onPrivacy,
                      icon: const Icon(Icons.shield_outlined, size: 14),
                      label: Text(store.privacyMode.label),
                      style: TextButton.styleFrom(
                        foregroundColor: palette.secondary,
                      ),
                    ),
                ],
              ),
            ),
            Expanded(
              child: LayoutBuilder(
                builder: (context, bounds) {
                  final size = math
                      .min(
                        bounds.maxWidth * .83,
                        (bounds.maxHeight * (active ? .42 : .58)).clamp(
                          95.0,
                          345.0,
                        ),
                      )
                      .toDouble();
                  return Center(
                    child: SingleChildScrollView(
                      padding: const EdgeInsets.symmetric(horizontal: 28),
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 620),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            AnimatedContainer(
                              duration: store.reduceMotion
                                  ? Duration.zero
                                  : const Duration(milliseconds: 240),
                              curve: Curves.easeOutCubic,
                              width: size,
                              height: size,
                              child: ValueListenableBuilder(
                                valueListenable: store.levels,
                                builder: (_, levels, _) => ReiOrb(
                                  size: size,
                                  state:
                                      !store.isLocked &&
                                          !store.typingReady &&
                                          !isBusy
                                      ? ReiCoreState.thinking
                                      : store.coreState,
                                  micRms: levels.$1,
                                  ttsRms: levels.$2,
                                  reduceMotion: store.reduceMotion,
                                  onTap: isBusy ? store.interrupt : null,
                                ),
                              ),
                            ),
                            if (stateLabel.isNotEmpty)
                              Padding(
                                padding: const EdgeInsets.only(bottom: 8),
                                child: Text(
                                  stateLabel,
                                  style: TextStyle(
                                    fontSize: 12,
                                    color: palette.secondary,
                                  ),
                                ),
                              ),
                            if (percent is int)
                              Text(
                                '$percent%',
                                style: TextStyle(
                                  fontSize: 54,
                                  fontWeight: FontWeight.w300,
                                  color: palette.primary,
                                ),
                              ),
                            Semantics(
                              liveRegion: !isBusy,
                              child: Text(
                                percent is int
                                    ? (battery['plugged_in'] == true
                                          ? 'Connected to power'
                                          : 'On battery')
                                    : caption,
                                textAlign: TextAlign.center,
                                maxLines: expanded ? null : 3,
                                overflow: expanded
                                    ? null
                                    : TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontFamily: 'Inter',
                                  fontSize: active ? 23 : 27,
                                  fontWeight: FontWeight.w400,
                                  letterSpacing: -.85,
                                  height: 1.3,
                                  color: palette.primary,
                                ),
                              ),
                            ),
                            if (store.isLocked)
                              Padding(
                                padding: const EdgeInsets.only(top: 16),
                                child: FilledButton.tonal(
                                  onPressed: store.unlockSession,
                                  child: const Text(
                                    'Unlock with Windows Hello',
                                  ),
                                ),
                              ),
                            if (store.isLocked && store.lastError != null)
                              Text(store.lastError!.userMessage),
                            if (!store.isLocked &&
                                last != null &&
                                (caption.length > 95 || caption.contains('\n')))
                              TextButton(
                                onPressed: () => setState(() {
                                  _expanded = !expanded;
                                  _expandedId = last.id;
                                }),
                                child: Text(
                                  expanded ? 'Show less' : 'Read more',
                                ),
                              ),
                            if (files is List)
                              for (final file in files.whereType<String>())
                                ListTile(
                                  leading: const Icon(
                                    Icons.description_outlined,
                                  ),
                                  title: Text(
                                    file.split(RegExp(r'[\\/]')).last,
                                  ),
                                  subtitle: Text(
                                    file,
                                    maxLines: 1,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                  onTap: () => store.sendTextMessage(
                                    'Open file "$file"',
                                  ),
                                ),
                            if (active && !store.startupReady && !isBusy)
                              Text(
                                store.startupStatus,
                                style: TextStyle(color: palette.secondary),
                              ),
                            if (store.lastError != null && !store.isLocked)
                              TextButton(
                                onPressed: store.dismissError,
                                child: Text(
                                  store.lastError!.userMessage,
                                  textAlign: TextAlign.center,
                                ),
                              ),
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
            if (!store.isLocked)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 28),
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 480),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (_typing)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 12),
                          child: TextField(
                            controller: _input,
                            focusNode: _focus,
                            autofocus: true,
                            onSubmitted: (_) => _send(),
                            decoration: InputDecoration(
                              hintText: 'Ask Rei',
                              filled: true,
                              border: OutlineInputBorder(
                                borderRadius: BorderRadius.circular(16),
                              ),
                              suffixIcon: IconButton(
                                tooltip: 'Send',
                                icon: const Icon(Icons.arrow_upward),
                                onPressed: _send,
                              ),
                            ),
                          ),
                        ),
                      DecoratedBox(
                        decoration: BoxDecoration(
                          color: dark ? const Color(0xff1a1d22) : Colors.white,
                          border: Border.all(color: palette.keyline),
                          borderRadius: BorderRadius.circular(28),
                        ),
                        child: TextButtonTheme(
                          data: TextButtonThemeData(
                            style: TextButton.styleFrom(
                              foregroundColor: palette.primary,
                              padding: const EdgeInsets.symmetric(
                                horizontal: 15,
                                vertical: 14,
                              ),
                            ),
                          ),
                          child: Wrap(
                            alignment: WrapAlignment.center,
                            children: [
                              TextButton.icon(
                                onPressed:
                                    !store.bridgeConnected ||
                                        (!store.micActive &&
                                            !store.micMuted &&
                                            !store.micFailed)
                                    ? null
                                    : () => store.setMicMuted(store.micActive),
                                icon: Icon(
                                  store.micActive
                                      ? Icons.mic_none_rounded
                                      : Icons.mic_off_outlined,
                                  size: 17,
                                ),
                                label: Text(
                                  store.micFailed
                                      ? 'Retry mic'
                                      : store.micMuted
                                      ? 'Unmute'
                                      : 'Mute',
                                ),
                              ),
                              TextButton.icon(
                                onPressed:
                                    store.typingReady && store.bridgeConnected
                                    ? () {
                                        setState(() => _typing = !_typing);
                                        if (_typing) _focus.requestFocus();
                                      }
                                    : null,
                                icon: const Icon(
                                  Icons.keyboard_outlined,
                                  size: 17,
                                ),
                                label: const Text('Type'),
                              ),
                              if (isBusy)
                                TextButton.icon(
                                  onPressed: store.interrupt,
                                  icon: const Icon(
                                    Icons.stop_rounded,
                                    size: 17,
                                  ),
                                  label: const Text('Stop'),
                                ),
                              TextButton.icon(
                                onPressed: store.openMenu,
                                icon: const Icon(Icons.menu_rounded, size: 17),
                                label: const Text('Menu'),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
