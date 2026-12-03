import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:rei_ui/app/rei_app.dart';
import 'package:rei_ui/bridge/bridge_client.dart';
import 'package:rei_ui/core/platform_shell.dart';
import 'package:rei_ui/platform/windows_platform_shell.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/theme_controller.dart';

Future<void> main(List<String> args) async {
  WidgetsFlutterBinding.ensureInitialized();

  final platformShell =
      Platform.isWindows ? WindowsPlatformShell() : NoopPlatformShell();
  final isPrimary = await platformShell.ensureSingleInstance(
    onSecondInstanceFocus: () => unawaited(platformShell.showWindow()),
  );
  if (!isPrimary) {
    exit(0);
  }

  final prefs = await SharedPreferences.getInstance();
  final themeController = await ThemeController.load(prefs);

  final minimalCore = args.contains('--minimal-core');
  final transport = ProcessReiCoreTransport(
    arguments: minimalCore ? const ['--minimal'] : const [],
  );
  final bridge = ReiBridgeClient(transport);

  final store = ReiStore(
    bridge: bridge,
    themeController: themeController,
    platformShell: platformShell,
    prefs: prefs,
  );

  await store.initPlatform();
  unawaited(bridge.start());

  runApp(ReiApp(store: store));
}
