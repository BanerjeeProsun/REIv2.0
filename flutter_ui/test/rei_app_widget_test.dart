import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:rei_ui/app/rei_app.dart';
import 'package:rei_ui/bridge/bridge_client.dart';
import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/core/platform_shell.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/theme_controller.dart';
import 'package:rei_ui/widgets/onboarding_overlay.dart';
import 'package:rei_ui/widgets/rei_orb.dart';

import 'bridge_protocol_test.dart';

Future<({ReiStore store, FakeBridgeTransport transport})> _createTestHarness({
  ReiThemePreference themePref = ReiThemePreference.dark,
  bool reduceMotion = true,
}) async {
  SharedPreferences.setMockInitialValues({
    ThemeController.storageKey: themePref.wireValue,
    'rei.reduce_motion': reduceMotion,
  });
  final prefs = await SharedPreferences.getInstance();
  final transport = FakeBridgeTransport();
  final bridge = ReiBridgeClient(transport);
  await bridge.start();
  final theme = await ThemeController.load(prefs);
  final store = ReiStore(
    bridge: bridge,
    themeController: theme,
    platformShell: NoopPlatformShell(),
    prefs: prefs,
  );
  return (store: store, transport: transport);
}

Future<void> _pumpFrames(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 250));
}

Future<void> _cleanup(
  WidgetTester tester,
  ({ReiStore store, FakeBridgeTransport transport}) h,
) async {
  // Unmount widget tree before disposing store/bridge cleanly.
  await tester.pumpWidget(const SizedBox.shrink());
  await tester.pump();
  h.store.dispose();
  await tester.runAsync(() async {
    await h.store.bridge.dispose();
    await h.transport.dispose();
  });
}

Future<void> _loadTestFonts() async {
  final icons = FontLoader('MaterialIcons');
  icons.addFont(rootBundle.load('fonts/MaterialIcons-Regular.otf'));
  await icons.load();
  final fontFiles = {
    'Inter': [
      'assets/fonts/Inter-Light.ttf',
      'assets/fonts/Inter-Regular.ttf',
      'assets/fonts/Inter-Medium.ttf',
      'assets/fonts/Inter-SemiBold.ttf',
      'assets/fonts/Inter-Bold.ttf',
    ],
    'Segoe UI Variable Display': [
      'assets/fonts/Inter-Regular.ttf',
      'assets/fonts/Inter-SemiBold.ttf',
    ],
    'Segoe UI Variable Text': [
      'assets/fonts/Inter-Regular.ttf',
      'assets/fonts/Inter-Medium.ttf',
      'assets/fonts/Inter-SemiBold.ttf',
    ],
  };
  for (final entry in fontFiles.entries) {
    final loader = FontLoader(entry.key);
    for (final path in entry.value) {
      final bytes = File(path).readAsBytesSync().buffer.asByteData();
      loader.addFont(Future.value(bytes));
    }
    await loader.load();
  }
}

void main() {
  setUpAll(() async {
    TestWidgetsFlutterBinding.ensureInitialized();
    await _loadTestFonts();
  });

  setUp(() {
    ReiOrb.debugForceFallbackPainter = true;
  });

  tearDown(() {
    ReiOrb.debugForceFallbackPainter = false;
  });

  testWidgets('Navigates all 6 pages with Ctrl+1..6 and opens Ctrl+K palette', (tester) async {
    tester.view.physicalSize = const Size(1180, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final h = await _createTestHarness();
    h.transport.pushServerEnvelope('capabilities.list', {
      'items': [
        {
          'id': 'apps.open',
          'version': 1,
          'summary': 'Open an application',
          'tier': 'R1',
          'network': false,
          'reversible': true,
          'modes': ['local_only'],
        },
        {
          'id': 'system.power',
          'version': 1,
          'summary': 'Shutdown or restart',
          'tier': 'R3',
          'network': false,
          'reversible': false,
          'modes': ['local_only'],
        },
      ]
    });
    h.transport.pushServerEnvelope('settings.snapshot', {
      'privacy_mode': 'local_only',
      'user_name': 'Prosun',
      'needs_setup': false,
      'mic_active': false,
      'stt_backend': 'faster-whisper (base)',
      'tts_backend': 'qwen3-tts',
      'llm_backend': 'llama.cpp',
      'theme_mode': 'dark',
    });

    await tester.pumpWidget(ReiApp(store: h.store));
    await _pumpFrames(tester);

    expect(find.text('Warming up systems…'), findsOneWidget);
    expect(find.byType(TextField), findsNothing);
    expect(find.text('Menu'), findsOneWidget);

    // Ctrl+2 -> Activity
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit2);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.text('A live, auditable record of every action Rei takes.'), findsOneWidget);

    // Ctrl+3 -> Memory
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit3);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.text('No memories yet'), findsOneWidget);

    // Ctrl+4 -> Capabilities
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit4);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.text('Open an application'), findsOneWidget);
    expect(find.text('Needs review'), findsOneWidget);

    // Ctrl+5 -> Connectors
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit5);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.text("You're in Local Only mode, so connectors can't go online."), findsOneWidget);

    // Ctrl+6 -> Settings
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.digit6);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.text('Reduce motion'), findsOneWidget);

    // Ctrl+K -> Command Palette
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyK);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await _pumpFrames(tester);
    expect(find.textContaining('Open Notepad'), findsOneWidget);

    // Esc closes command palette
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pumpFrames(tester);
    expect(find.textContaining('Say: "Open Notepad"'), findsNothing);

    await _cleanup(tester, h);
  });

  testWidgets('Ready controls, streaming replies, history and battery result', (tester) async {
    final h = await _createTestHarness();
    await tester.pumpWidget(ReiApp(store: h.store));
    h.transport.pushServerEnvelope('settings.snapshot', {
      'startup_status': 'Systems online. Ready when you are.',
      'startup_ready': true, 'typing_ready': true, 'mic_active': true,
    });
    await _pumpFrames(tester);
    expect(find.text('Systems online. Ready when you are.'), findsOneWidget);
    await tester.tap(find.text('Type'));
    await _pumpFrames(tester);
    await tester.enterText(find.byType(TextField), 'Explain gravity');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _pumpFrames(tester);
    expect(h.transport.sentFrames.last, contains('Explain gravity'));
    for (final text in ['Mass', 'Mass attracts mass.']) {
      h.transport.pushServerEnvelope('reply', {'turn_id':'answer', 'text':text});
    }
    await _pumpFrames(tester);
    expect(h.store.messages.length, 2);
    expect(find.text('Mass attracts mass.'), findsOneWidget);
    await tester.tap(find.text('Mute'));
    expect(h.transport.sentFrames.last, contains('"mic_muted":true'));
    h.transport.pushServerEnvelope('reply', {
      'turn_id':'battery', 'text':'Battery is at 82%, plugged in.',
      'presentation': {'battery': {'percent':82,'plugged_in':true}},
    });
    await _pumpFrames(tester);
    expect(find.text('82%'), findsOneWidget);
    await tester.tap(find.text('Menu'));
    await _pumpFrames(tester);
    await tester.tap(find.text('History'));
    await _pumpFrames(tester);
    expect(find.text('Explain gravity'), findsOneWidget);
    await _cleanup(tester, h);
  });

  testWidgets('Confirmation dialog handles R2 and R3 strict modes + Esc interrupt', (tester) async {
    tester.view.physicalSize = const Size(1180, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final h = await _createTestHarness();
    await tester.pumpWidget(ReiApp(store: h.store));
    await _pumpFrames(tester);

    h.transport.pushServerEnvelope('confirm.request', {
      'id': 'req-r3',
      'capability': 'system.power',
      'tier': 'R3',
      'args_summary': 'Restart the workstation',
      'mode': 'click',
      'timeout_s': 20.0,
      'strict': true,
      'hint': 'Click Confirm or say "confirm".',
    });
    await _pumpFrames(tester);

    expect(find.text('Review & confirm'), findsOneWidget);
    expect(find.text('Restart the workstation'), findsOneWidget);
    expect(find.text('Confirm'), findsOneWidget);

    await tester.tap(find.text('Confirm'));
    await _pumpFrames(tester);
    expect(h.transport.sentFrames.last, contains('"approved":true'));
    expect(find.text('Review & confirm'), findsNothing);

    // Esc interrupts when thinking/speaking
    h.transport.pushServerEnvelope('state', {'state': 'speaking'});
    await _pumpFrames(tester);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _pumpFrames(tester);
    expect(h.transport.sentFrames.last, contains('"type":"interrupt"'));

    await _cleanup(tester, h);
  });

  testWidgets('Onboarding, PrivacyModeDialog, and Locked overlay flows work', (tester) async {
    tester.view.physicalSize = const Size(1180, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final h = await _createTestHarness();
    h.transport.pushServerEnvelope('settings.snapshot', {
      'privacy_mode': 'local_only',
      'user_name': '',
      'needs_setup': true,
      'mic_active': false,
      'stt_backend': 'faster-whisper',
      'tts_backend': 'qwen3-tts',
      'llm_backend': 'llama.cpp',
      'theme_mode': 'dark',
    });

    await tester.pumpWidget(ReiApp(store: h.store));
    await _pumpFrames(tester);

    expect(find.text("Hello, I'm Rei."), findsOneWidget);
    final fields = find.descendant(
      of: find.byType(OnboardingOverlay),
      matching: find.byType(TextField),
    );
    await tester.enterText(fields.at(0), 'Prosun');
    await tester.enterText(fields.at(1), 'Engineering');
    await _pumpFrames(tester);
    final initBtn = find.text('Initialize');
    await tester.ensureVisible(initBtn);
    await _pumpFrames(tester);
    await tester.tap(initBtn);
    await _pumpFrames(tester);
    expect(find.text("Hello, I'm Rei."), findsNothing);
    expect(h.transport.sentFrames.any((f) => f.contains('"type":"settings.set"')), isTrue);

    // Open PrivacyModeDialog from TopBar
    await tester.tap(find.text('Local Only'));
    await _pumpFrames(tester);
    expect(find.text('Privacy mode'), findsOneWidget);
    await tester.tap(find.text('Cloud Assisted'));
    await _pumpFrames(tester);
    expect(find.text('Switch to Cloud Assisted'), findsOneWidget);
    await tester.tap(find.text('Switch to Cloud Assisted'));
    await _pumpFrames(tester);
    expect(h.transport.sentFrames.last, contains('"mode":"cloud_assisted"'));

    // Locked overlay
    h.transport.pushServerEnvelope('state', {'state': 'locked'});
    await _pumpFrames(tester);
    expect(find.text('Verify your identity'), findsOneWidget);
    await tester.tap(find.text('Unlock with Windows Hello'));
    await _pumpFrames(tester);
    expect(h.transport.sentFrames.last, contains('"action":"unlock"'));

    await _cleanup(tester, h);
  });

  testWidgets('ReiOrb fallback CustomPainter and reduce motion render cleanly', (tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          backgroundColor: Colors.black,
          body: Center(
            child: ReiOrb(
              state: ReiCoreState.listening,
              size: 140,
              micRms: 0.65,
              reduceMotion: true,
              forceFallbackPainter: true,
            ),
          ),
        ),
      ),
    );
    await tester.pump();
    expect(find.byType(ReiOrb), findsOneWidget);
  });

  testWidgets('Golden: Dark theme Chat stage', (tester) async {
    ReiOrb.debugForceFallbackPainter = false;
    tester.view.physicalSize = const Size(1180, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final h = await _createTestHarness(
      themePref: ReiThemePreference.dark,
      reduceMotion: true,
    );
    h.transport.pushServerEnvelope('settings.snapshot', {
      'privacy_mode': 'local_only',
      'user_name': 'Prosun',
      'needs_setup': false,
      'mic_active': true,
      'typing_ready': true,
      'startup_ready': true,
      'startup_status': 'Systems online. Ready when you are.',
      'stt_backend': 'faster-whisper (base)',
      'tts_backend': 'qwen3-tts',
      'llm_backend': 'llama.cpp',
      'theme_mode': 'dark',
    });

    await tester.pumpWidget(ReiApp(store: h.store));
    await _pumpFrames(tester);

    await expectLater(
      find.byType(ReiApp),
      matchesGoldenFile('goldens/chat_dark.png'),
    );

    await _cleanup(tester, h);
  });

  testWidgets('Golden: Light theme Chat stage', (tester) async {
    ReiOrb.debugForceFallbackPainter = false;
    tester.view.physicalSize = const Size(1180, 780);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);

    final h = await _createTestHarness(
      themePref: ReiThemePreference.light,
      reduceMotion: true,
    );
    h.transport.pushServerEnvelope('settings.snapshot', {
      'privacy_mode': 'local_plus_web',
      'user_name': 'Prosun',
      'needs_setup': false,
      'mic_active': true,
      'typing_ready': true,
      'startup_ready': true,
      'startup_status': 'Systems online. Ready when you are.',
      'stt_backend': 'faster-whisper (base)',
      'tts_backend': 'qwen3-tts',
      'llm_backend': 'llama.cpp',
      'theme_mode': 'light',
    });

    await tester.pumpWidget(ReiApp(store: h.store));
    await _pumpFrames(tester);

    await expectLater(
      find.byType(ReiApp),
      matchesGoldenFile('goldens/chat_light.png'),
    );

    await _cleanup(tester, h);
  });
}
