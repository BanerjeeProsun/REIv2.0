import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:rei_ui/bridge/bridge_client.dart';
import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/core/platform_shell.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/theme/theme_controller.dart';

import 'bridge_protocol_test.dart';

void main() {
  test('ReiPalette exposes frozen dark and light design tokens', () {
    expect(ReiPalette.dark.canvas, const Color(0xFF000000));
    expect(ReiPalette.dark.surface, const Color(0xFF1D1D1F));
    expect(ReiPalette.dark.primary, const Color(0xFFF5F5F7));
    expect(ReiPalette.dark.tertiary, const Color(0xFF2997FF));
    expect(ReiPalette.dark.focus, const Color(0xFF0071E3));
    expect(ReiPalette.dark.border, const Color(0xFF333336));
    expect(ReiPalette.dark.buttonPrimaryFill, const Color(0xFFF5F5F7));
    expect(ReiPalette.dark.buttonPrimaryText, const Color(0xFF1D1D1F));

    expect(ReiPalette.light.canvas, const Color(0xFFFFFFFF));
    expect(ReiPalette.light.subdued, const Color(0xFFF5F5F5));
    expect(ReiPalette.light.primary, const Color(0xFF1D1D1F));
    expect(ReiPalette.light.tertiary, const Color(0xFF0066CC));
    expect(ReiPalette.light.buttonPrimaryFill, const Color(0xFF000000));
    expect(ReiPalette.light.buttonPrimaryText, const Color(0xFFFFFFFF));

    final darkTheme = buildReiTheme(ReiPalette.dark, Brightness.dark);
    expect(darkTheme.cardTheme.elevation, 0);
    expect(darkTheme.dialogTheme.elevation, 0);
    expect(darkTheme.splashFactory, NoSplash.splashFactory);
  });

  test('ThemeController defaults to dark and persists light/system modes', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final ctrl = await ThemeController.load(prefs);
    expect(ctrl.preference, ReiThemePreference.dark);
    expect(ctrl.themeMode, ThemeMode.dark);

    await ctrl.setPreference(ReiThemePreference.light);
    expect(prefs.getString(ThemeController.storageKey), 'light');
    expect(ctrl.themeMode, ThemeMode.light);

    await ctrl.cycle();
    expect(ctrl.preference, ReiThemePreference.system);
    expect(ctrl.themeMode, ThemeMode.system);

    final reloaded = await ThemeController.load(prefs);
    expect(reloaded.preference, ReiThemePreference.system);
  });

  test('ReiStore handles onboarding, locked unlock, and memory delete', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final transport = FakeBridgeTransport();
    final bridge = ReiBridgeClient(transport);
    await bridge.start();
    final theme = await ThemeController.load(prefs);
    final shell = NoopPlatformShell();
    final store = ReiStore(
      bridge: bridge,
      themeController: theme,
      platformShell: shell,
      prefs: prefs,
    );

    transport.pushServerEnvelope('state', {'state': 'locked'});
    await pumpEventQueue();
    expect(store.isLocked, isTrue);

    store.unlockSession();
    expect(transport.sentFrames.last, contains('"action":"unlock"'));

    store.completeOnboarding(
      name: 'Prosun Banerjee',
      purpose: 'coding and research',
      privacyMode: ReiPrivacyMode.localPlusWeb,
      pttHotkey: 'F9',
      autoStart: true,
    );
    await pumpEventQueue();
    expect(store.userName, 'Prosun');
    expect(store.needsSetup, isFalse);
    expect(shell.registeredHotkey, 'F9');
    expect(await shell.isAutoStartEnabled(), isTrue);

    store.deleteMemory('mem-42');
    expect(transport.sentFrames.last, contains('"type":"memory.delete"'));
    expect(transport.sentFrames.last, contains('"id":"mem-42"'));

    store.dispose();
    await bridge.dispose();
    await transport.dispose();
  });
}
