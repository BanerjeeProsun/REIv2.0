import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';
import 'package:rei_ui/widgets/rei_orb.dart';

class ChatPage extends StatefulWidget {
  const ChatPage({
    super.key,
    required this.store,
  });

  final ReiStore store;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final _inputController = TextEditingController();
  final _inputFocus = FocusNode();
  final _scrollController = ScrollController();
  bool _promptHovered = false;
  bool _promptFocused = false;
  int _lastMsgCount = 0;

  static const _suggestionChips = [
    'What can you do?',
    'Check my battery and time',
    'Open Notepad',
    'Remember my focus goal is shipping v3',
  ];

  @override
  void initState() {
    super.initState();
    _inputController.addListener(() => setState(() {}));
    _inputFocus.addListener(() {
      if (mounted) setState(() => _promptFocused = _inputFocus.hasFocus);
    });
    widget.store.addListener(_onStoreChanged);
  }

  void _onStoreChanged() {
    final draft = widget.store.draftInput;
    if (draft != null && draft.isNotEmpty) {
      _inputController.text = draft;
      _inputController.selection = TextSelection.collapsed(offset: draft.length);
      widget.store.consumeDraftInput();
      _inputFocus.requestFocus();
    }

    final count = widget.store.messages.length;
    if (count != _lastMsgCount) {
      _lastMsgCount = count;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (_scrollController.hasClients) {
          _scrollController.animateTo(
            _scrollController.position.maxScrollExtent,
            duration: ReiMotion.page,
            curve: ReiMotion.curve,
          );
        }
      });
    }
  }

  @override
  void dispose() {
    widget.store.removeListener(_onStoreChanged);
    _inputController.dispose();
    _inputFocus.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  String _greeting(String userName) {
    final hour = DateTime.now().hour;
    final part = hour < 5
        ? 'Good evening'
        : hour < 12
            ? 'Good morning'
            : hour < 18
                ? 'Good afternoon'
                : 'Good evening';
    return userName.isNotEmpty ? '$part, $userName.' : '$part.';
  }

  void _send([String? override]) {
    final text = (override ?? _inputController.text).trim();
    if (text.isEmpty) return;
    widget.store.sendTextMessage(text);
    if (override == null) {
      _inputController.clear();
    }
    _inputFocus.requestFocus();
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final store = widget.store;
    final hasMessages = store.messages.isNotEmpty ||
        store.partialTranscript.isNotEmpty;
    final interruptible = store.coreState.isInterruptible;
    final canSend = _inputController.text.trim().isNotEmpty;

    return Center(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: ReiSpacing.chatMaxWidth),
        child: Padding(
          padding: const EdgeInsets.symmetric(
            horizontal: ReiSpacing.s24,
            vertical: ReiSpacing.s24,
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              if (hasMessages) ...[
                Center(
                  child: Column(
                    children: [
                      ReiOrb(
                        state: store.coreState,
                        size: 72,
                        micRms: store.micRms,
                        ttsRms: store.ttsRms,
                        reduceMotion: store.reduceMotion,
                        onTap: interruptible ? store.interrupt : null,
                      ),
                      const SizedBox(height: ReiSpacing.s10),
                      ReiStatusCapsule(
                        state: store.coreState,
                        text: store.statusText,
                        reduceMotion: store.reduceMotion,
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: ReiSpacing.s16),
              ],

              // Main conversation area or empty stage
              Expanded(
                child: hasMessages
                    ? ListView.separated(
                        controller: _scrollController,
                        padding: const EdgeInsets.only(
                          top: ReiSpacing.s8,
                          bottom: ReiSpacing.s16,
                        ),
                        itemCount: store.messages.length +
                            (store.partialTranscript.isNotEmpty ? 1 : 0),
                        separatorBuilder: (_, _) =>
                            const SizedBox(height: ReiSpacing.s20),
                        itemBuilder: (context, index) {
                          if (index >= store.messages.length) {
                            return _UserBubble(
                              text: '${store.partialTranscript}…',
                              isPartial: true,
                            );
                          }
                          final msg = store.messages[index];
                          return msg.isUser
                              ? _UserBubble(text: msg.text)
                              : _ReiReplyRow(text: msg.text);
                        },
                      )
                    : SingleChildScrollView(
                        child: Padding(
                          padding: const EdgeInsets.symmetric(
                            vertical: ReiSpacing.s24,
                          ),
                          child: Column(
                            mainAxisAlignment: MainAxisAlignment.center,
                            children: [
                              ReiOrb(
                                state: store.coreState,
                                size: 136,
                                micRms: store.micRms,
                                ttsRms: store.ttsRms,
                                reduceMotion: store.reduceMotion,
                                onTap: interruptible ? store.interrupt : null,
                              ),
                              const SizedBox(height: ReiSpacing.s8),
                              ReiStatusCapsule(
                                state: store.coreState,
                                text: store.statusText,
                                reduceMotion: store.reduceMotion,
                              ),
                              const SizedBox(height: ReiSpacing.s24),
                              Text(
                                _greeting(store.userName),
                                textAlign: TextAlign.center,
                                style: ReiTypography.headline(palette.primary),
                              ),
                              Text(
                                "What's on your mind?",
                                textAlign: TextAlign.center,
                                style: ReiTypography.headline(palette.secondary),
                              ),
                              const SizedBox(height: ReiSpacing.s14),
                              Text(
                                'Speak naturally (${store.pttHotkey}) or type below.',
                                textAlign: TextAlign.center,
                                style: ReiTypography.reading(palette.secondary),
                              ),
                              const SizedBox(height: ReiSpacing.s20),
                              Wrap(
                                alignment: WrapAlignment.center,
                                spacing: ReiSpacing.s8,
                                runSpacing: ReiSpacing.s8,
                                children: [
                                  for (final chip in _suggestionChips)
                                    ReiPillButton(
                                      label: chip,
                                      small: true,
                                      variant: ReiButtonVariant.outline,
                                      onPressed: () => _send(chip),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        ),
                      ),
              ),

              // Plain-language error banner from `error.user_message`
              if (store.lastError != null) ...[
                Container(
                  margin: const EdgeInsets.only(bottom: ReiSpacing.s10),
                  padding: const EdgeInsets.symmetric(
                    horizontal: ReiSpacing.s16,
                    vertical: ReiSpacing.s12,
                  ),
                  decoration: BoxDecoration(
                    color: palette.surface,
                    borderRadius: BorderRadius.circular(ReiRadii.notice),
                    border: Border.all(color: palette.error, width: 1),
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Text(
                          store.lastError!.userMessage,
                          style: ReiTypography.body(palette.error),
                        ),
                      ),
                      const SizedBox(width: ReiSpacing.s8),
                      ReiPillButton(
                        label: 'Dismiss',
                        small: true,
                        variant: ReiButtonVariant.ghost,
                        onPressed: store.dismissError,
                      ),
                    ],
                  ),
                ),
              ],

              // Prompt bar
              MouseRegion(
                onEnter: (_) => setState(() => _promptHovered = true),
                onExit: (_) => setState(() => _promptHovered = false),
                child: ReiFocusRing(
                  focused: _promptFocused,
                  borderRadius: ReiRadii.pill,
                  child: AnimatedContainer(
                    duration: ReiMotion.fast,
                    height: 56,
                    padding: const EdgeInsets.only(
                      left: ReiSpacing.s24,
                      right: ReiSpacing.s10,
                    ),
                    decoration: BoxDecoration(
                      color: (_promptHovered && !_promptFocused)
                          ? palette.fieldFillHover
                          : palette.fieldFill,
                      borderRadius: BorderRadius.circular(ReiRadii.pill),
                      border: Border.all(
                        color: (_promptFocused || _promptHovered)
                            ? palette.secondary
                            : palette.borderStrong,
                        width: 1,
                      ),
                    ),
                    child: Row(
                      children: [
                        Container(
                          width: 6,
                          height: 6,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: store.coreState == ReiCoreState.idle
                                ? palette.secondary
                                : store.coreState == ReiCoreState.locked
                                    ? palette.error
                                    : palette.primary,
                          ),
                        ),
                        const SizedBox(width: ReiSpacing.s12),
                        Expanded(
                          child: TextField(
                            controller: _inputController,
                            focusNode: _inputFocus,
                            style: ReiTypography.reading(palette.primary),
                            onSubmitted: (_) => _send(),
                            decoration: InputDecoration(
                              isDense: true,
                              border: InputBorder.none,
                              contentPadding: EdgeInsets.zero,
                              hintText: switch (store.coreState) {
                                ReiCoreState.speaking =>
                                  'Speaking. Press Esc or say “stop”',
                                ReiCoreState.thinking =>
                                  'Thinking. Press Esc to stop',
                                ReiCoreState.listening =>
                                  'Listening… or type a message',
                                ReiCoreState.locked =>
                                  'Session locked — unlock to continue',
                                ReiCoreState.idle => 'Message Rei',
                              },
                              hintStyle:
                                  ReiTypography.reading(palette.secondary),
                            ),
                          ),
                        ),
                        if (interruptible) ...[
                          Container(
                            height: 20,
                            padding: const EdgeInsets.symmetric(
                              horizontal: ReiSpacing.s6,
                            ),
                            decoration: BoxDecoration(
                              borderRadius:
                                  BorderRadius.circular(ReiRadii.keycap),
                              border: Border.all(
                                color: palette.border,
                                width: 1,
                              ),
                            ),
                            child: Center(
                              child: Text(
                                'Esc',
                                style: ReiTypography.utilityNav(
                                  palette.secondary,
                                ),
                              ),
                            ),
                          ),
                          const SizedBox(width: ReiSpacing.s8),
                        ],
                        if (canSend)
                          ReiIconButton(
                            iconAsset: 'assets/icons/send.svg',
                            tooltip: 'Send',
                            variant: ReiButtonVariant.primary,
                            onPressed: _send,
                          )
                        else if (interruptible)
                          ReiIconButton(
                            iconAsset: 'assets/icons/stop.svg',
                            tooltip: 'Stop',
                            variant: ReiButtonVariant.capsule,
                            onPressed: store.interrupt,
                          )
                        else
                          ReiIconButton(
                            iconAsset: 'assets/icons/mic.svg',
                            tooltip: store.pttPressed
                                ? 'Stop listening (${store.pttHotkey})'
                                : 'Push to talk (${store.pttHotkey})',
                            variant: ReiButtonVariant.capsule,
                            active: store.pttPressed ||
                                store.coreState == ReiCoreState.listening,
                            onPressed: store.togglePtt,
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _UserBubble extends StatelessWidget {
  const _UserBubble({required this.text, this.isPartial = false});

  final String text;
  final bool isPartial;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Align(
      alignment: Alignment.centerRight,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: Container(
          padding: const EdgeInsets.symmetric(
            horizontal: ReiSpacing.s20,
            vertical: ReiSpacing.s12,
          ),
          decoration: BoxDecoration(
            color: palette.surfaceAlt,
            borderRadius: BorderRadius.circular(ReiRadii.nav),
            border: Theme.of(context).brightness == Brightness.light
                ? Border.all(color: palette.border, width: 1)
                : null,
          ),
          child: Text(
            text,
            style: ReiTypography.reading(
              isPartial ? palette.secondary : palette.primary,
            ),
          ),
        ),
      ),
    );
  }
}

class _ReiReplyRow extends StatelessWidget {
  const _ReiReplyRow({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Align(
      alignment: Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 640),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              margin: const EdgeInsets.only(top: 6),
              width: 12,
              height: 12,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(color: palette.primary, width: 1.5),
              ),
            ),
            const SizedBox(width: ReiSpacing.s14),
            Expanded(
              child: SelectableText(
                text,
                style: ReiTypography.reading(palette.primary),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
