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
import 'package:rei_ui/widgets/locked_overlay.dart';
import 'package:rei_ui/widgets/onboarding_overlay.dart';
import 'package:rei_ui/widgets/privacy_mode_dialog.dart';
import 'package:rei_ui/widgets/top_bar.dart';

class ReiApp extends StatelessWidget {
  const ReiApp({
    super.key,
    required this.store,
  });

  final ReiStore store;

  @override
  Widget build(BuildContext context) {
    return ListenableBuilder(
      listenable: Listenable.merge([store, store.themeController]),
      builder: (context, _) {
        return MaterialApp(
          title: 'Rei',
          debugShowCheckedModeBanner: false,
          theme: buildReiTheme(ReiPalette.light, Brightness.light),
          darkTheme: buildReiTheme(ReiPalette.dark, Brightness.dark),
          themeMode: store.themeController.themeMode,
          home: ReiShellScaffold(store: store),
        );
      },
    );
  }
}

class ReiShellScaffold extends StatefulWidget {
  const ReiShellScaffold({
    super.key,
    required this.store,
  });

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
            Column(
              children: [
                ReiTopBar(
                  currentPage: store.currentPage,
                  coreState: store.coreState,
                  privacyMode: store.privacyMode,
                  nowPlaying: store.nowPlaying,
                  themePreference: store.themeController.preference,
                  onSelectPage: store.setPage,
                  onOpenPrivacyDialog: () => _openPrivacyDialog(context),
                  onCycleTheme: store.cycleTheme,
                  onOpenCommandPalette: store.openCommandPalette,
                  onPlayerCommand: store.sendPlayerCommand,
                ),
                Expanded(
                  child: IndexedStack(
                    index: store.currentPage.tabIndex,
                    children: [
                      ChatPage(store: store),
                      ActivityPage(activities: store.activities),
                      MemoryPage(
                        memories: store.memories,
                        onRefresh: store.refreshMemories,
                        onDelete: store.deleteMemory,
                      ),
                      CapabilitiesPage(
                        capabilities: store.capabilities,
                        onTryCapability: store.populateChatDraft,
                      ),
                      ConnectorsPage(
                        connectors: store.connectors,
                        privacyMode: store.privacyMode,
                        pendingConnectorId: store.pendingConnectorId,
                        connectorError: store.connectorError,
                        onRequestPrivacyMode: (mode) =>
                            _openPrivacyDialog(context, mode),
                        onConnect: store.connectConnector,
                        onDisconnect: store.disconnectConnector,
                        onClearError: store.clearConnectorError,
                      ),
                      SettingsPage(
                        store: store,
                        onRequestPrivacyMode: (mode) =>
                            _openPrivacyDialog(context, mode),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            if (store.needsSetup)
              OnboardingOverlay(
                initialPrivacyMode: store.privacyMode,
                initialPttHotkey: store.pttHotkey,
                initialAutoStart: store.autoStart,
                micRms: store.micRms,
                coreState: store.coreState,
                reduceMotion: store.reduceMotion,
                onStartMicTest: store.startPtt,
                onStopMicTest: store.stopPtt,
                onComplete: ({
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
            if (store.isLocked)
              LockedOverlay(
                reduceMotion: store.reduceMotion,
                onUnlock: store.unlockSession,
                errorMessage: store.authReason ?? store.lastError?.userMessage,
              ),
            if (store.commandPaletteOpen)
              CommandPaletteOverlay(
                capabilities: store.capabilities,
                onClose: store.closeCommandPalette,
                onPickPhrase: store.populateChatDraft,
                onNavigatePage: store.setPage,
              ),
            if (store.pendingConfirm != null)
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
