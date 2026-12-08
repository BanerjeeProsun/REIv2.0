import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:rei_ui/bridge/bridge_client.dart';
import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/core/platform_shell.dart';
import 'package:rei_ui/theme/theme_controller.dart';

enum ReiPage {
  chat(0, 'Chat', 'assets/icons/chat.svg'),
  activity(1, 'Activity', 'assets/icons/activity.svg'),
  memory(2, 'Memory', 'assets/icons/memory.svg'),
  capabilities(3, 'Capabilities', 'assets/icons/capabilities.svg'),
  connectors(4, 'Connectors', 'assets/icons/connectors.svg'),
  settings(5, 'Settings', 'assets/icons/settings.svg');

  const ReiPage(this.tabIndex, this.label, this.iconAsset);
  final int tabIndex;
  final String label;
  final String iconAsset;
}

@immutable
class ChatMessage {
  const ChatMessage({
    required this.id,
    required this.text,
    this.presentation,
    required this.isUser,
    required this.timestamp,
  });

  final String id;
  final String text;
  final Map<String, dynamic>? presentation;
  final bool isUser;
  final DateTime timestamp;
}

class ReiStore extends ChangeNotifier {
  ReiStore({
    required this.bridge,
    required this.themeController,
    required this.platformShell,
    SharedPreferences? prefs,
  }) : _prefs = prefs {
    _reduceMotion = prefs?.getBool(_kReduceMotionKey) ?? false;
    _pttHotkey = prefs?.getString(_kPttHotkeyKey) ?? 'Ctrl+Space';
    _msgSub = bridge.messages.listen(_handleServerMessage);
    _connSub = bridge.connectionState.listen((connected) {
      _bridgeConnected = connected;
      if (connected && _lastError?.code == 'CORE_UNAVAILABLE') _lastError = null;
      if (!connected) {
        startupStatus = 'Reconnecting to Rei…';
        startupReady = false;
        typingReady = false;
        _micActive = false;
      }
      notifyListeners();
    });
    _bridgeConnected = bridge.isConnected;
  }

  static const String _kReduceMotionKey = 'rei.reduce_motion';
  static const String _kPttHotkeyKey = 'rei.ptt_hotkey';

  final ReiBridgeClient bridge;
  final ThemeController themeController;
  final PlatformShell platformShell;
  final SharedPreferences? _prefs;

  StreamSubscription<BridgeServerMessage>? _msgSub;
  StreamSubscription<bool>? _connSub;

  // Navigation & overlay state
  ReiPage _currentPage = ReiPage.chat;
  bool menuOpen = false;
  bool historyOpen = false;
  bool _bridgeConnected = false;
  bool _commandPaletteOpen = false;
  String? _draftInput;

  // Core runtime state
  ReiCoreState _coreState = ReiCoreState.idle;
  String _statusText = ReiCoreState.idle.defaultStatus;
  String startupStatus = 'Warming up systems…';
  bool startupReady = false;
  bool typingReady = false;
  bool micMuted = false;
  bool micFailed = false;
  final levels = ValueNotifier<(double, double)>((0.0, 0.0));
  double _micRms = 0.0;
  double _ttsRms = 0.0;
  String _partialTranscript = '';
  bool _pttPressed = false;

  // Data collections
  final List<ChatMessage> _messages = [];
  final List<ActivityEntry> _activities = [];
  List<MemoryItem> _memories = const [];
  List<CapabilitySpecItem> _capabilities = const [];
  List<ConnectorItem> _connectors = const [];

  // Settings & session state
  ReiPrivacyMode _privacyMode = ReiPrivacyMode.localOnly;
  String _userName = '';
  bool _needsSetup = false;
  bool _micActive = false;
  String _sttBackend = 'faster-whisper (base)';
  String _ttsBackend = 'Preparing voice';
  bool voiceReady = false;
  List<String> voiceOptions = const [];
  String voiceChoice = '', voiceError = '';
  String _llmBackend = 'llama.cpp + NIM';
  NowPlayingInfo _nowPlaying = const NowPlayingInfo(title: '');
  bool _sessionAuthenticated = true;
  String? _authReason;

  // Local UI preferences
  bool _reduceMotion = false;
  String _pttHotkey = 'Ctrl+Space';
  bool _autoStart = false;

  // Active modals / errors
  ConfirmRequestPayload? _pendingConfirm;
  BridgeErrorPayload? _lastError;
  String? _pendingConnectorId;
  String? _connectorError;

  // Getters
  ReiPage get currentPage => _currentPage;
  bool get bridgeConnected => _bridgeConnected;
  bool get commandPaletteOpen => _commandPaletteOpen;
  String? get draftInput => _draftInput;

  ReiCoreState get coreState => _coreState;
  String get statusText => _statusText;
  double get micRms => _micRms;
  double get ttsRms => _ttsRms;
  String get partialTranscript => _partialTranscript;
  bool get pttPressed => _pttPressed;
  bool get isLocked => _coreState == ReiCoreState.locked;

  ChatMessage? get latestMessage => _messages.lastOrNull;
  List<ChatMessage> get messages => List.unmodifiable(_messages);
  List<ActivityEntry> get activities => List.unmodifiable(_activities);
  List<MemoryItem> get memories => _memories;
  List<CapabilitySpecItem> get capabilities => _capabilities;
  List<ConnectorItem> get connectors => _connectors;

  ReiPrivacyMode get privacyMode => _privacyMode;
  String get userName => _userName;
  bool get needsSetup => _needsSetup;
  bool get micActive => _micActive;
  String get sttBackend => _sttBackend;
  String get ttsBackend => _ttsBackend;
  String get llmBackend => _llmBackend;
  NowPlayingInfo get nowPlaying => _nowPlaying;
  bool get sessionAuthenticated => _sessionAuthenticated;
  String? get authReason => _authReason;

  bool get reduceMotion => _reduceMotion;
  String get pttHotkey => _pttHotkey;
  bool get autoStart => _autoStart;

  ConfirmRequestPayload? get pendingConfirm => _pendingConfirm;
  BridgeErrorPayload? get lastError => _lastError;
  String? get pendingConnectorId => _pendingConnectorId;
  String? get connectorError => _connectorError;

  Future<void> initPlatform() async {
    _autoStart = await platformShell.isAutoStartEnabled();
    await platformShell.initTray(
      onShow: () => platformShell.showWindow(),
      onHide: () => platformShell.hideWindow(),
      onQuit: () async {
        await bridge.dispose();
        await platformShell.dispose();
      },
    );
    await _registerHotkey();
    notifyListeners();
  }

  Future<void> _registerHotkey() async {
    await platformShell.registerPttHotkey(
      _pttHotkey,
      onPressed: startPtt,
      onReleased: stopPtt,
    );
  }

  void setPage(ReiPage page) {
    menuOpen = page != ReiPage.chat;
    historyOpen = false;
    _currentPage = page;
    notifyListeners();
  }

  void openMenu({bool history = false}) {
    _currentPage = ReiPage.chat;
    menuOpen = true;
    historyOpen = history;
    notifyListeners();
  }

  void setMicMuted(bool muted) => bridge.setSettings({'mic_muted': muted});

  void openCommandPalette() {
    if (_commandPaletteOpen) return;
    _commandPaletteOpen = true;
    notifyListeners();
  }

  void closeCommandPalette() {
    if (!_commandPaletteOpen) return;
    _commandPaletteOpen = false;
    notifyListeners();
  }

  void consumeDraftInput() {
    _draftInput = null;
  }

  void populateChatDraft(String text) {
    menuOpen = false;
    historyOpen = false;
    _draftInput = text;
    _currentPage = ReiPage.chat;
    _commandPaletteOpen = false;
    notifyListeners();
  }

  void sendTextMessage(String text) {
    final trimmed = text.trim();
    if (trimmed.isEmpty) return;
    _lastError = null;
    _messages.add(
      ChatMessage(
        id: 'u-${DateTime.now().microsecondsSinceEpoch}',
        text: trimmed,
        isUser: true,
        timestamp: DateTime.now(),
      ),
    );
    bridge.sendTextInput(trimmed);
    notifyListeners();
  }

  void startPtt() {
    if (_pttPressed || isLocked) return;
    _pttPressed = true;
    bridge.startPtt();
    notifyListeners();
  }

  void stopPtt() {
    if (!_pttPressed) return;
    _pttPressed = false;
    bridge.stopPtt();
    notifyListeners();
  }

  void togglePtt() {
    if (_pttPressed) {
      stopPtt();
    } else {
      startPtt();
    }
  }

  void interrupt() {
    bridge.interrupt();
  }

  void answerConfirmation(String id, bool approved) {
    bridge.sendConfirmationResponse(id, approved);
    if (_pendingConfirm?.id == id) {
      _pendingConfirm = null;
      notifyListeners();
    }
  }

  void setPrivacyMode(ReiPrivacyMode mode) {
    bridge.setPrivacyMode(mode);
  }

  void deleteMemory(String id) {
    bridge.deleteMemory(id);
  }

  void refreshMemories() {
    // Re-sync snapshot/memory state via settings/auth refresh when needed.
    bridge.sendAuthRequest(action: 'refresh');
  }

  void connectConnector(String connectorId, Map<String, String> params) {
    _pendingConnectorId = connectorId;
    _connectorError = null;
    bridge.sendAuthRequest(
      action: 'connect',
      connectorId: connectorId,
      params: params,
    );
    notifyListeners();
  }

  void disconnectConnector(String connectorId) {
    _pendingConnectorId = connectorId;
    _connectorError = null;
    bridge.sendAuthRequest(
      action: 'disconnect',
      connectorId: connectorId,
    );
    notifyListeners();
  }

  void clearConnectorError() {
    _connectorError = null;
    _pendingConnectorId = null;
    notifyListeners();
  }

  void unlockSession() {
    _authReason = null;
    _lastError = null;
    bridge.sendAuthRequest(action: 'unlock');
    notifyListeners();
  }

  void completeOnboarding({
    required String name,
    required String purpose,
    ReiPrivacyMode? privacyMode,
    String? pttHotkey,
    bool? autoStart,
  }) {
    final trimmedName = name.trim();
    final trimmedPurpose = purpose.trim();
    if (trimmedName.isEmpty || trimmedPurpose.isEmpty) return;

    _userName = trimmedName.split(' ').first;
    _needsSetup = false;

    bridge.setSettings({
      'onboarding': {
        'name': trimmedName,
        'purpose': trimmedPurpose,
      },
      'display_name': trimmedName,
      'theme_mode': themeController.preference.wireValue,
    });

    if (privacyMode != null && privacyMode != _privacyMode) {
      bridge.setPrivacyMode(privacyMode);
    }
    if (pttHotkey != null && pttHotkey.isNotEmpty) {
      unawaited(setPttHotkey(pttHotkey));
    }
    if (autoStart != null) {
      unawaited(setAutoStart(autoStart));
    }
    notifyListeners();
  }

  void sendPlayerCommand(String command) {
    bridge.setSettings({
      'player_command': {'command': command},
    });
  }

  void setThemePreference(ReiThemePreference pref) {
    unawaited(
      themeController.setPreference(
        pref,
        onSyncToCore: (wire) => bridge.setSettings({'theme_mode': wire}),
      ),
    );
  }

  void cycleTheme() {
    unawaited(
      themeController.cycle(
        onSyncToCore: (wire) => bridge.setSettings({'theme_mode': wire}),
      ),
    );
  }

  Future<void> setReduceMotion(bool value) async {
    if (_reduceMotion == value) return;
    _reduceMotion = value;
    notifyListeners();
    await _prefs?.setBool(_kReduceMotionKey, value);
  }

  Future<void> setPttHotkey(String hotkey) async {
    final normalized = hotkey.trim();
    if (normalized.isEmpty || normalized == _pttHotkey) return;
    _pttHotkey = normalized;
    notifyListeners();
    await _prefs?.setString(_kPttHotkeyKey, normalized);
    await _registerHotkey();
  }

  Future<void> setAutoStart(bool enabled) async {
    _autoStart = enabled;
    notifyListeners();
    await platformShell.setAutoStartEnabled(enabled);
  }

  void dismissError() {
    if (_lastError == null) return;
    _lastError = null;
    notifyListeners();
  }

  void _handleServerMessage(BridgeServerMessage message) {
    switch (message) {
      case BridgeStateMessage(:final data):
        _coreState = data.state;
        _statusText = (data.status != null && data.status!.isNotEmpty)
            ? data.status!
            : data.state.defaultStatus;
        if (_coreState != ReiCoreState.listening) {
          _partialTranscript = '';
        }
        notifyListeners();

      case BridgeLevelMessage(:final data):
        _micRms = data.micRms;
        _ttsRms = data.ttsRms;
        levels.value = (_micRms, _ttsRms);

      case BridgeTranscriptMessage(:final data):
        if (data.kind == TranscriptKind.partial) {
          _partialTranscript = data.text;
        } else {
          _partialTranscript = '';
          if (data.text.trim().isNotEmpty) {
            _messages.add(
              ChatMessage(
                id: data.utteranceId ?? 't-${DateTime.now().microsecondsSinceEpoch}',
                text: data.text.trim(),
                isUser: true,
                timestamp: DateTime.now(),
              ),
            );
          }
        }
        notifyListeners();

      case BridgeReplyMessage(:final data):
        if (data.text.trim().isNotEmpty) {
          final previous = data.turnId == null ? -1 : _messages.lastIndexWhere((m) => m.id == data.turnId);
          if (previous != -1) {
            final entry = _messages[previous];
            _messages[previous] = ChatMessage(id: entry.id, text: data.text, isUser: false, timestamp: entry.timestamp, presentation: data.presentation);
            notifyListeners();
            return;
          }
          _messages.add(
            ChatMessage(
              presentation: data.presentation,
              id: data.turnId ?? 'r-${DateTime.now().microsecondsSinceEpoch}',
              text: data.text,
              isUser: false,
              timestamp: DateTime.now(),
            ),
          );
        }
        notifyListeners();

      case BridgeConfirmRequestMessage(:final data):
        _pendingConfirm = data;
        notifyListeners();

      case BridgeActivityMessage(:final data):
        _activities.insert(0, data);
        if (_activities.length > 250) {
          _activities.removeLast();
        }
        notifyListeners();

      case BridgeMemoryListMessage(:final items):
        _memories = items;
        notifyListeners();

      case BridgeCapabilitiesListMessage(:final items):
        _capabilities = items;
        notifyListeners();

      case BridgeConnectorsListMessage(:final items):
        _connectors = items;
        if (_pendingConnectorId != null) {
          final match = items.where((c) => c.id == _pendingConnectorId).firstOrNull;
          if (match != null && match.error.isNotEmpty) {
            _connectorError = match.error;
          } else {
            _connectorError = null;
          }
          _pendingConnectorId = null;
        }
        notifyListeners();

      case BridgeSettingsSnapshotMessage(:final data):
        _privacyMode = data.privacyMode;
        if (data.userName.isNotEmpty) {
          _userName = data.userName;
        }
        _needsSetup = data.needsSetup;
        _micActive = data.micActive;
        startupStatus = data.startupStatus;
        startupReady = data.startupReady;
        typingReady = data.typingReady;
        micMuted = data.micMuted;
        micFailed = data.micFailed;
        _sttBackend = data.sttBackend;
        _ttsBackend = data.ttsBackend;
        voiceReady = data.voiceReady;
        voiceChoice = data.voiceChoice;
        voiceError = data.voiceError;
        voiceOptions = data.voiceOptions;
        _llmBackend = data.llmBackend;
        if (data.nowPlaying != null) {
          _nowPlaying = data.nowPlaying!;
        }
        unawaited(themeController.applyCoreSnapshot(data.themeMode));
        notifyListeners();

      case BridgePrivacyModeMessage(:final data):
        _privacyMode = data.mode;
        notifyListeners();

      case BridgeAuthStateMessage(:final data):
        _sessionAuthenticated = data.authenticated;
        _authReason = data.reason;
        notifyListeners();

      case BridgeErrorMessage(:final data):
        _lastError = data;
        if (data.code == 'CONNECTOR_AUTH_FAILED' ||
            data.code == 'CONNECTOR_DISCONNECT_FAILED') {
          _connectorError = data.userMessage;
          _pendingConnectorId = null;
        }
        notifyListeners();
    }
  }

  @override
  void dispose() {
    levels.dispose();
    _msgSub?.cancel();
    _connSub?.cancel();
    super.dispose();
  }
}
