import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';
import 'package:rei_ui/widgets/rei_orb.dart';

/// First-run onboarding overlay covering display name, primary purpose, privacy
/// mode, live mic test, autostart opt-in, and push-to-talk hotkey.
class OnboardingOverlay extends StatefulWidget {
  const OnboardingOverlay({
    super.key,
    required this.initialPrivacyMode,
    required this.initialPttHotkey,
    required this.initialAutoStart,
    required this.micRms,
    required this.coreState,
    required this.reduceMotion,
    required this.onStartMicTest,
    required this.onStopMicTest,
    required this.onComplete,
  });

  final ReiPrivacyMode initialPrivacyMode;
  final String initialPttHotkey;
  final bool initialAutoStart;
  final double micRms;
  final ReiCoreState coreState;
  final bool reduceMotion;
  final VoidCallback onStartMicTest;
  final VoidCallback onStopMicTest;
  final void Function({
    required String name,
    required String purpose,
    required ReiPrivacyMode privacyMode,
    required String pttHotkey,
    required bool autoStart,
  }) onComplete;

  @override
  State<OnboardingOverlay> createState() => _OnboardingOverlayState();
}

class _OnboardingOverlayState extends State<OnboardingOverlay> {
  final _nameController = TextEditingController();
  final _purposeController = TextEditingController();
  final _purposeFocus = FocusNode();

  late ReiPrivacyMode _privacyMode = widget.initialPrivacyMode;
  late String _pttHotkey = widget.initialPttHotkey;
  late bool _autoStart = widget.initialAutoStart;
  bool _testingMic = false;

  static const _hotkeyChoices = ['Ctrl+Space', 'Alt+Space', 'F9'];

  @override
  void initState() {
    super.initState();
    _nameController.addListener(() => setState(() {}));
    _purposeController.addListener(() => setState(() {}));
  }

  @override
  void dispose() {
    if (_testingMic) widget.onStopMicTest();
    _nameController.dispose();
    _purposeController.dispose();
    _purposeFocus.dispose();
    super.dispose();
  }

  bool get _ready =>
      _nameController.text.trim().isNotEmpty &&
      _purposeController.text.trim().isNotEmpty;

  void _toggleMicTest() {
    setState(() {
      _testingMic = !_testingMic;
      if (_testingMic) {
        widget.onStartMicTest();
      } else {
        widget.onStopMicTest();
      }
    });
  }

  void _submit() {
    if (!_ready) return;
    if (_testingMic) {
      _testingMic = false;
      widget.onStopMicTest();
    }
    widget.onComplete(
      name: _nameController.text.trim(),
      purpose: _purposeController.text.trim(),
      privacyMode: _privacyMode,
      pttHotkey: _pttHotkey,
      autoStart: _autoStart,
    );
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Container(
      color: palette.canvas,
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(
            horizontal: ReiSpacing.s32,
            vertical: ReiSpacing.s32,
          ),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Center(
                  child: ReiOrb(
                    state: _testingMic
                        ? ReiCoreState.listening
                        : widget.coreState,
                    size: 112,
                    micRms: widget.micRms,
                    reduceMotion: widget.reduceMotion,
                  ),
                ),
                const SizedBox(height: ReiSpacing.s24),
                Text(
                  "Hello, I'm Rei.",
                  textAlign: TextAlign.center,
                  style: ReiTypography.display(palette.primary),
                ),
                Text(
                  "Let's get acquainted.",
                  textAlign: TextAlign.center,
                  style: ReiTypography.display(palette.secondary),
                ),
                const SizedBox(height: ReiSpacing.s32),
                ReiInputField(
                  controller: _nameController,
                  label: 'What should I call you?',
                  placeholder: 'Your name',
                  autofocus: true,
                  onSubmitted: (_) => _purposeFocus.requestFocus(),
                ),
                const SizedBox(height: ReiSpacing.s20),
                ReiInputField(
                  controller: _purposeController,
                  focusNode: _purposeFocus,
                  label: 'What will you mostly use me for?',
                  placeholder: 'e.g. research, writing, staying organised',
                  onSubmitted: (_) => _submit(),
                ),
                const SizedBox(height: ReiSpacing.s24),
                Text(
                  'Privacy mode',
                  style: ReiTypography.bodyStrong(palette.secondary),
                ),
                const SizedBox(height: ReiSpacing.s8),
                for (int i = 0; i < ReiPrivacyMode.values.length; i++) ...[
                  if (i > 0) const SizedBox(height: ReiSpacing.s8),
                  ReiOptionTile(
                    title: ReiPrivacyMode.values[i].label,
                    description: ReiPrivacyMode.values[i].description,
                    iconAsset: ReiPrivacyMode.values[i].iconAsset,
                    selected: _privacyMode == ReiPrivacyMode.values[i],
                    onTap: () => setState(
                      () => _privacyMode = ReiPrivacyMode.values[i],
                    ),
                  ),
                ],
                const SizedBox(height: ReiSpacing.s20),
                ReiSurfaceCard(
                  padding: const EdgeInsets.all(ReiSpacing.s16),
                  outlined: true,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Microphone test',
                                  style: ReiTypography.bodyStrong(
                                    palette.primary,
                                  ),
                                ),
                                Text(
                                  _testingMic
                                      ? 'Speak a short phrase to verify input level.'
                                      : 'Optional: test your microphone before starting.',
                                  style: ReiTypography.utilityNav(
                                    palette.secondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          ReiPillButton(
                            label: _testingMic ? 'Stop test' : 'Test mic',
                            iconAsset: 'assets/icons/mic.svg',
                            small: true,
                            variant: _testingMic
                                ? ReiButtonVariant.primary
                                : ReiButtonVariant.outline,
                            onPressed: _toggleMicTest,
                          ),
                        ],
                      ),
                      const SizedBox(height: ReiSpacing.s12),
                      Container(
                        height: 6,
                        decoration: BoxDecoration(
                          color: palette.subdued,
                          borderRadius: BorderRadius.circular(3),
                          border: Border.all(color: palette.border, width: 1),
                        ),
                        alignment: Alignment.centerLeft,
                        child: FractionallySizedBox(
                          widthFactor:
                              _testingMic ? widget.micRms.clamp(0.04, 1.0) : 0.02,
                          child: Container(
                            decoration: BoxDecoration(
                              color: palette.tertiary,
                              borderRadius: BorderRadius.circular(3),
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: ReiSpacing.s16),
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              'Push-to-talk hotkey',
                              style: ReiTypography.bodyStrong(palette.primary),
                            ),
                          ),
                          ReiSegmentedControl(
                            options: _hotkeyChoices,
                            segmentWidth: 94,
                            currentIndex: _hotkeyChoices
                                .indexOf(_pttHotkey)
                                .clamp(0, _hotkeyChoices.length - 1),
                            onSelected: (idx) => setState(
                              () => _pttHotkey = _hotkeyChoices[idx],
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: ReiSpacing.s12),
                      Row(
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'Start Rei at Windows sign-in',
                                  style: ReiTypography.bodyStrong(
                                    palette.primary,
                                  ),
                                ),
                                Text(
                                  'Launch quietly into the system tray.',
                                  style: ReiTypography.utilityNav(
                                    palette.secondary,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          Switch(
                            value: _autoStart,
                            activeThumbColor: palette.buttonPrimaryText,
                            activeTrackColor: palette.focus,
                            onChanged: (v) => setState(() => _autoStart = v),
                          ),
                        ],
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: ReiSpacing.s28),
                Center(
                  child: ReiPillButton(
                    label: 'Initialize',
                    variant: ReiButtonVariant.primary,
                    accentPrimary: true,
                    onPressed: _ready ? _submit : null,
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
