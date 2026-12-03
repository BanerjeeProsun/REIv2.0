import 'dart:async';
import 'dart:io';

import 'package:flutter/foundation.dart';
import 'package:hotkey_manager/hotkey_manager.dart';
import 'package:local_notifier/local_notifier.dart';
import 'package:rei_ui/core/platform_shell.dart';
import 'package:rei_ui/platform/hotkey_parser.dart';
import 'package:rei_ui/platform/single_instance.dart';
import 'package:rei_ui/platform/windows_registry.dart';
import 'package:tray_manager/tray_manager.dart';
import 'package:win32/win32.dart' show GetAsyncKeyState;
import 'package:window_manager/window_manager.dart';

/// Windows desktop shell integration implementing [PlatformShell].
///
/// Provides:
/// - Single-instance mutex + focus-existing-window
/// - System tray icon with Show / Hide / Quit menu
/// - Configurable global push-to-talk hotkey with release detection
/// - Opt-in HKCU Run start-at-logon toggle
/// - Windows toast notifications via `local_notifier`
class WindowsPlatformShell implements PlatformShell {
  WindowsPlatformShell({
    this.trayIconAssetPath = 'assets/icons/app_icon.ico',
    this.appName = 'Rei',
    WindowsSingleInstance? singleInstance,
    WindowsAutoStartRegistry? autoStartRegistry,
  })  : _singleInstance = singleInstance ?? WindowsSingleInstance(),
        _autoStartRegistry = autoStartRegistry ?? WindowsAutoStartRegistry();

  final String trayIconAssetPath;
  final String appName;
  final WindowsSingleInstance _singleInstance;
  final WindowsAutoStartRegistry _autoStartRegistry;

  TrayIcon? _trayIcon;
  Menu? _trayMenu;
  ListenerId? _trayListenerId;
  final List<({MenuItem item, ListenerId listenerId})> _menuEntries = [];

  HotKey? _registeredHotKey;
  Timer? _releasePollTimer;
  bool _pttPressed = false;
  bool _notifierInitialized = false;

  @override
  Future<bool> ensureSingleInstance({VoidCallback? onSecondInstanceFocus}) async {
    return _singleInstance.acquire(
      onSecondInstanceFocus: () {
        unawaited(showWindow());
        onSecondInstanceFocus?.call();
      },
    );
  }

  @override
  Future<void> initTray({
    required VoidCallback onShow,
    required VoidCallback onHide,
    required VoidCallback onQuit,
  }) async {
    if (!Platform.isWindows) return;
    await _disposeTray();

    final trayIcon = TrayIcon.create();
    if (trayIcon == null) {
      throw StateError('Unable to create Windows system tray icon.');
    }

    final assetIcon = ImageAsset.fromAsset(trayIconAssetPath);
    if (assetIcon != null) {
      trayIcon.icon = assetIcon;
    }
    trayIcon.setTooltip(appName);

    final menu = Menu.create();
    if (menu != null) {
      final showItem = MenuItem.createWithLabelAndType(
        'Show Rei',
        MenuItemType.normal,
      );
      if (showItem != null) {
        final id = showItem.addListener((event) {
          if (event is MenuItemClickedEvent) {
            onShow();
          }
        });
        menu.addItem(showItem);
        _menuEntries.add((item: showItem, listenerId: id));
      }

      final hideItem = MenuItem.createWithLabelAndType(
        'Hide',
        MenuItemType.normal,
      );
      if (hideItem != null) {
        final id = hideItem.addListener((event) {
          if (event is MenuItemClickedEvent) {
            onHide();
          }
        });
        menu.addItem(hideItem);
        _menuEntries.add((item: hideItem, listenerId: id));
      }

      menu.addSeparator();

      final quitItem = MenuItem.createWithLabelAndType(
        'Quit',
        MenuItemType.normal,
      );
      if (quitItem != null) {
        final id = quitItem.addListener((event) {
          if (event is MenuItemClickedEvent) {
            onQuit();
          }
        });
        menu.addItem(quitItem);
        _menuEntries.add((item: quitItem, listenerId: id));
      }

      trayIcon.setContextMenu(menu);
      trayIcon.setContextMenuTrigger(ContextMenuTrigger.rightClicked);
      _trayMenu = menu;
    }

    _trayListenerId = trayIcon.addListener((event) {
      if (event is TrayIconClickedEvent ||
          event is TrayIconDoubleClickedEvent) {
        onShow();
      }
    });
    trayIcon.setVisible(true);
    _trayIcon = trayIcon;
  }

  @override
  Future<void> registerPttHotkey(
    String hotkey, {
    required VoidCallback onPressed,
    required VoidCallback onReleased,
  }) async {
    await unregisterPttHotkey();
    if (!Platform.isWindows || hotkey.trim().isEmpty) return;

    final parsed = parseHotkeySpec(hotkey);
    _registeredHotKey = parsed.hotKey;

    await HotKeyManager.instance.register(
      parsed.hotKey,
      keyDownHandler: (_) {
        if (_pttPressed) return;
        _pttPressed = true;
        onPressed();
        _startReleaseWatch(parsed.virtualKey, onReleased);
      },
      keyUpHandler: (_) {
        _finishPttPress(onReleased);
      },
    );
  }

  void _startReleaseWatch(int virtualKey, VoidCallback onReleased) {
    _releasePollTimer?.cancel();
    _releasePollTimer = Timer.periodic(
      const Duration(milliseconds: 30),
      (_) {
        // Windows RegisterHotKey does not dispatch WM_KEYUP, so poll key state.
        final down = (GetAsyncKeyState(virtualKey) & 0x8000) != 0;
        if (!down) {
          _finishPttPress(onReleased);
        }
      },
    );
  }

  void _finishPttPress(VoidCallback onReleased) {
    _releasePollTimer?.cancel();
    _releasePollTimer = null;
    if (!_pttPressed) return;
    _pttPressed = false;
    onReleased();
  }

  @override
  Future<void> unregisterPttHotkey() async {
    _releasePollTimer?.cancel();
    _releasePollTimer = null;
    _pttPressed = false;
    final hk = _registeredHotKey;
    _registeredHotKey = null;
    if (hk != null) {
      await HotKeyManager.instance.unregister(hk);
    }
  }

  @override
  Future<bool> isAutoStartEnabled() async {
    return _autoStartRegistry.isEnabled();
  }

  @override
  Future<void> setAutoStartEnabled(bool enabled) async {
    _autoStartRegistry.setEnabled(enabled);
  }

  @override
  Future<void> showNotification({
    required String title,
    required String body,
  }) async {
    if (!Platform.isWindows) return;
    if (!_notifierInitialized) {
      await localNotifier.setup(appName: appName);
      _notifierInitialized = true;
    }
    final notification = LocalNotification(
      title: title,
      body: body,
    );
    await notification.show();
  }

  @override
  Future<void> showWindow() async {
    if (!Platform.isWindows) return;
    final win = WindowManager.instance.getCurrent();
    win?.show();
    win?.focus();
  }

  @override
  Future<void> hideWindow() async {
    if (!Platform.isWindows) return;
    WindowManager.instance.getCurrent()?.hide();
  }

  Future<void> _disposeTray() async {
    final listenerId = _trayListenerId;
    if (listenerId != null) {
      _trayIcon?.removeListener(listenerId);
      _trayListenerId = null;
    }
    for (final entry in _menuEntries) {
      entry.item.removeListener(entry.listenerId);
      entry.item.dispose();
    }
    _menuEntries.clear();
    _trayMenu?.dispose();
    _trayMenu = null;
    _trayIcon?.dispose();
    _trayIcon = null;
  }

  @override
  Future<void> dispose() async {
    await unregisterPttHotkey();
    await _disposeTray();
    _singleInstance.dispose();
  }
}
