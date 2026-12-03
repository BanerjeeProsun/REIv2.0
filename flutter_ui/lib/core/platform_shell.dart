import 'package:flutter/foundation.dart';

/// Clean Dart boundary for Windows shell integration (`flutter_ui/lib/platform/`).
///
/// `@windows-integration` implements this interface in `lib/platform/windows_platform_shell.dart`.
abstract interface class PlatformShell {
  Future<bool> ensureSingleInstance({VoidCallback? onSecondInstanceFocus});

  Future<void> initTray({
    required VoidCallback onShow,
    required VoidCallback onHide,
    required VoidCallback onQuit,
  });

  Future<void> registerPttHotkey(
    String hotkey, {
    required VoidCallback onPressed,
    required VoidCallback onReleased,
  });

  Future<void> unregisterPttHotkey();

  Future<bool> isAutoStartEnabled();

  Future<void> setAutoStartEnabled(bool enabled);

  Future<void> showNotification({
    required String title,
    required String body,
  });

  Future<void> showWindow();

  Future<void> hideWindow();

  Future<void> dispose();
}

/// Default no-op implementation used in tests and before native shell wiring.
class NoopPlatformShell implements PlatformShell {
  NoopPlatformShell({bool initialAutoStart = false})
      : _autoStart = initialAutoStart;

  bool _autoStart;
  String? registeredHotkey;
  final List<({String title, String body})> notifications = [];

  @override
  Future<bool> ensureSingleInstance({VoidCallback? onSecondInstanceFocus}) async =>
      true;

  @override
  Future<void> initTray({
    required VoidCallback onShow,
    required VoidCallback onHide,
    required VoidCallback onQuit,
  }) async {}

  @override
  Future<void> registerPttHotkey(
    String hotkey, {
    required VoidCallback onPressed,
    required VoidCallback onReleased,
  }) async {
    registeredHotkey = hotkey;
  }

  @override
  Future<void> unregisterPttHotkey() async {
    registeredHotkey = null;
  }

  @override
  Future<bool> isAutoStartEnabled() async => _autoStart;

  @override
  Future<void> setAutoStartEnabled(bool enabled) async {
    _autoStart = enabled;
  }

  @override
  Future<void> showNotification({
    required String title,
    required String body,
  }) async {
    notifications.add((title: title, body: body));
  }

  @override
  Future<void> showWindow() async {}

  @override
  Future<void> hideWindow() async {}

  @override
  Future<void> dispose() async {}
}
