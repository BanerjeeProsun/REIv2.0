import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/pages/activity_page.dart';
import 'package:rei_ui/pages/capabilities_page.dart';
import 'package:rei_ui/pages/chat_page.dart';
import 'package:rei_ui/pages/connectors_page.dart';
import 'package:rei_ui/pages/memory_page.dart';
import 'package:rei_ui/pages/settings_page.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/command_palette.dart';
import 'package:rei_ui/widgets/confirm_dialog.dart';
import 'package:rei_ui/widgets/onboarding_overlay.dart';
import 'package:rei_ui/widgets/privacy_mode_dialog.dart';

class ReiApp extends StatelessWidget {
  const ReiApp({super.key, required this.store});

  final ReiStore store;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: store.themeController,
      builder: (context, _) {
        return MaterialApp(
          title: 'Rei',
          debugShowCheckedModeBanner: false,
          theme: buildReiTheme(ReiPalette.light, Brightness.light),
          darkTheme: buildReiTheme(ReiPalette.dark, Brightness.dark),
          themeMode: store.themeController.themeMode,
          home: ListenableBuilder(listenable: store,
            builder: (_, _) => ReiShellScaffold(store: store)) ,
        );
      },
    );
  }
}

class ReiShellScaffold extends StatefulWidget {
  const ReiShellScaffold({super.key, required this.store});

  final ReiStore store;

  @override
  State<ReiShellScaffold> createState() => _ReiShellScaffoldState();
}

class _ReiShellScaffoldState extends State<ReiShellScaffold> {
  final _rootFocus = FocusNode(debugLabel: 'ReiShellRoot');

  ReiStore get store => widget.store;

  @override
  void initState() {
    super.initState();
    HardwareKeyboard.instance.addHandler(_handleGlobalKey);
  }

  @override
  void dispose() {
    HardwareKeyboard.instance.removeHandler(_handleGlobalKey);
    _rootFocus.dispose();
    super.dispose();
  }

  bool _handleGlobalKey(KeyEvent event) {
    if (event is! KeyDownEvent) return false;
    final ctrl = HardwareKeyboard.instance.isControlPressed;
    final key = event.logicalKey;

    if (ctrl) {
      if (key == LogicalKeyboardKey.digit1) {
        store.setPage(ReiPage.chat);
        return true;
      }
      if (key == LogicalKeyboardKey.digit2) {
        store.setPage(ReiPage.activity);
        return true;
      }
      if (key == LogicalKeyboardKey.digit3) {
        store.setPage(ReiPage.memory);
        return true;
      }
      if (key == LogicalKeyboardKey.digit4) {
        store.setPage(ReiPage.capabilities);
        return true;
      }
      if (key == LogicalKeyboardKey.digit5) {
        store.setPage(ReiPage.connectors);
        return true;
      }
      if (key == LogicalKeyboardKey.digit6) {
        store.setPage(ReiPage.settings);
        return true;
      }
      if (key == LogicalKeyboardKey.keyK &&
          !store.needsSetup &&
          !store.isLocked) {
        if (store.commandPaletteOpen) {
          store.closeCommandPalette();
        } else {
          store.openCommandPalette();
        }
        return true;
      }
    }

    if (key == LogicalKeyboardKey.escape) {
      if (store.pendingConfirm != null) {
        store.answerConfirmation(store.pendingConfirm!.id, false);
        return true;
      }
      if (store.commandPaletteOpen) {
        store.closeCommandPalette();
        return true;
      }
      if (store.menuOpen) {
        store.setPage(ReiPage.chat);
        return true;
      }
      if (!store.needsSetup &&
          !store.isLocked &&
          store.coreState.isInterruptible) {
        store.interrupt();
        return true;
      }
    }
    return false;
  }

  void _openPrivacyDialog(
    BuildContext context, [
    ReiPrivacyMode? initialSelected,
  ]) {
    showPrivacyModeDialog(
      context,
      currentMode: store.privacyMode,
      initialSelected: initialSelected,
      onConfirm: store.setPrivacyMode,
    );
  }

  Widget _drawerContent(BuildContext context) {
    switch (store.currentPage) {
      case ReiPage.chat:
        if (store.historyOpen) {
          final messages = store.messages;
          if (messages.isEmpty) {
            return const Center(child: Text('No conversation yet'));
          }
          return ListView.builder(
            itemCount: messages.length,
            itemBuilder: (_, i) => ListTile(
              title: Text(messages[i].isUser ? 'You' : 'Rei'),
              subtitle: SelectableText(messages[i].text),
            ),
          );
        }
        return ListView(
          padding: const EdgeInsets.symmetric(horizontal: 18),
          children: [
            ListTile(
              title: const Text('History'),
              onTap: () => store.openMenu(history: true),
            ),
            if (store.voiceOptions.isNotEmpty)
              ExpansionTile(title: const Text('Voice'), children: [VoicePicker(store: store)]),
            for (final page in ReiPage.values.where(
              (page) => page != ReiPage.chat,
            ))
              ListTile(
                title: Text(page.label),
                onTap: () => store.setPage(page),
              ),
            if (store.nowPlaying.active)
              ListTile(
                title: Text(store.nowPlaying.title),
                trailing: IconButton(
                  tooltip: store.nowPlaying.paused ? 'Resume' : 'Pause',
                  icon: Icon(
                    store.nowPlaying.paused ? Icons.play_arrow : Icons.pause,
                  ),
                  onPressed: () => store.sendPlayerCommand(
                    store.nowPlaying.paused ? 'play' : 'pause',
                  ),
                ),
              ),
          ],
        );
      case ReiPage.activity:
        return ActivityPage(activities: store.activities);
      case ReiPage.memory:
        return MemoryPage(
          memories: store.memories,
          onRefresh: store.refreshMemories,
          onDelete: store.deleteMemory,
        );
      case ReiPage.capabilities:
        return CapabilitiesPage(
          capabilities: store.capabilities,
          onTryCapability: store.populateChatDraft,
        );
      case ReiPage.connectors:
        return ConnectorsPage(
          connectors: store.connectors,
          privacyMode: store.privacyMode,
          pendingConnectorId: store.pendingConnectorId,
          connectorError: store.connectorError,
          onRequestPrivacyMode: (mode) => _openPrivacyDialog(context, mode),
          onConnect: store.connectConnector,
          onDisconnect: store.disconnectConnector,
          onClearError: store.clearConnectorError,
        );
      case ReiPage.settings:
        return SettingsPage(
          store: store,
          onRequestPrivacyMode: (mode) => _openPrivacyDialog(context, mode),
        );
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);

    return Focus(
      focusNode: _rootFocus,
      autofocus: true,
      child: Scaffold(
        backgroundColor: palette.canvas,
        body: Stack(
          fit: StackFit.expand,
          children: [
            TickerMode(
              enabled: store.isLocked || (!store.needsSetup && !store.menuOpen),
              child: ChatPage(
                store: store,
                onPrivacy: () => _openPrivacyDialog(context),
              ),
            ),
            if (store.menuOpen && !store.isLocked && !store.needsSetup) ...[
              ModalBarrier(
                color: palette.scrim,
                onDismiss: () => store.setPage(ReiPage.chat),
              ),
              Align(
                alignment: Alignment.centerRight,
                child: ConstrainedBox(
                  constraints: BoxConstraints(
                    maxWidth: store.currentPage == ReiPage.chat ? 400 : 800,
                  ),
                  child: Material(
                    color: palette.canvas,
                    child: Column(
                      children: [
                        Padding(
                          padding: const EdgeInsets.all(12),
                          child: Row(
                            children: [
                              if (store.currentPage != ReiPage.chat ||
                                  store.historyOpen)
                                IconButton(
                                  tooltip: 'Back to menu',
                                  onPressed: store.openMenu,
                                  icon: const Icon(Icons.arrow_back),
                                ),
                              const Spacer(),
                              IconButton(
                                tooltip: 'Close menu',
                                onPressed: () => store.setPage(ReiPage.chat),
                                icon: const Icon(Icons.close),
                              ),
                            ],
                          ),
                        ),
                        Expanded(child: _drawerContent(context)),
                      ],
                    ),
                  ),
                ),
              ),
            ],
            if (store.needsSetup && !store.isLocked)
              ValueListenableBuilder(
                valueListenable: store.levels,
                builder: (_, levels, _) => OnboardingOverlay(
                  initialPrivacyMode: store.privacyMode,
                  initialPttHotkey: store.pttHotkey,
                  initialAutoStart: store.autoStart,
                  micRms: levels.$1,
                  coreState: store.coreState,
                  reduceMotion: store.reduceMotion,
                  onStartMicTest: store.startPtt,
                  onStopMicTest: store.stopPtt,
                  onComplete:
                      ({
                        required name,
                        required purpose,
                        required privacyMode,
                        required pttHotkey,
                        required autoStart,
                      }) {
                        store.completeOnboarding(
                          name: name,
                          purpose: purpose,
                          privacyMode: privacyMode,
                          pttHotkey: pttHotkey,
                          autoStart: autoStart,
                        );
                      },
                ),
              ),
            if (store.commandPaletteOpen && !store.isLocked)
              CommandPaletteOverlay(
                capabilities: store.capabilities,
                onClose: store.closeCommandPalette,
                onPickPhrase: store.populateChatDraft,
                onNavigatePage: store.setPage,
              ),
            if (store.pendingConfirm != null && !store.isLocked)
              ReiConfirmDialogOverlay(
                request: store.pendingConfirm!,
                onAnswer: store.answerConfirmation,
                reduceMotion: store.reduceMotion,
              ),
          ],
        ),
      ),
    );
  }
}
