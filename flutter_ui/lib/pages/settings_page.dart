import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/theme/theme_controller.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class SettingsPage extends StatelessWidget {
  const SettingsPage({
    super.key,
    required this.store,
    required this.onRequestPrivacyMode,
  });

  final ReiStore store;
  final ValueChanged<ReiPrivacyMode> onRequestPrivacyMode;

  static const _hotkeyOptions = ['Ctrl+Space', 'Alt+Space', 'F9'];

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final mode = store.privacyMode;
    final themePref = store.themeController.preference;

    return ReiPageScaffold(
      title: 'Settings',
      subtitle: 'Control what Rei can see, where it thinks, and how it sounds.',
      children: [
        const ReiSectionLabel(text: 'Appearance'),
        ReiSettingRow(
          title: 'Theme',
          description: 'Midnight hardware gallery (dark), Paper editorial (light), or follow Windows.',
          iconAsset: 'assets/icons/settings.svg',
          trailing: ReiSegmentedControl(
            options: ReiThemePreference.values.map((e) => e.label).toList(),
            segmentWidth: 88,
            currentIndex: ReiThemePreference.values.indexOf(themePref),
            onSelected: (index) =>
                store.setThemePreference(ReiThemePreference.values[index]),
          ),
        ),
        ReiSettingRow(
          title: 'Reduce motion',
          description:
              'Minimise orb and transition animations across the interface.',
          iconAsset: 'assets/icons/activity.svg',
          trailing: Switch(
            value: store.reduceMotion,
            activeThumbColor: palette.buttonPrimaryText,
            activeTrackColor: palette.focus,
            onChanged: store.setReduceMotion,
          ),
        ),
        const ReiSectionLabel(text: 'Privacy'),
        ReiSettingRow(
          title: mode.label,
          description: mode.description,
          iconAsset: mode.iconAsset,
          trailing: ReiSegmentedControl(
            options: ReiPrivacyMode.values.map((m) => m.shortLabel).toList(),
            segmentWidth: 104,
            currentIndex: ReiPrivacyMode.values.indexOf(mode),
            onSelected: (index) =>
                onRequestPrivacyMode(ReiPrivacyMode.values[index]),
          ),
        ),
        const ReiSectionLabel(text: 'Voice & Input'),
        ReiSettingRow(
          title: 'Speech recognition',
          description:
              '${store.sttBackend}. Background noise is filtered out, and you can say “stop” to interrupt Rei.',
          iconAsset: 'assets/icons/mic.svg',
          trailing: ReiTag(
            text: store.coreState == ReiCoreState.idle ? 'Mic off' : 'Mic live',
            dot: true,
            dotColor: store.coreState == ReiCoreState.idle
                ? palette.secondary
                : palette.primary,
          ),
        ),
        if (store.voiceOptions.isNotEmpty) ...[VoicePicker(store: store)],
        ReiSettingRow(
          title: 'Push-to-talk hotkey',
          description: 'Hold or press globally on Windows to talk to Rei.',
          iconAsset: 'assets/icons/mic.svg',
          trailing: ReiSegmentedControl(
            options: _hotkeyOptions,
            segmentWidth: 96,
            currentIndex: _hotkeyOptions
                .indexOf(store.pttHotkey)
                .clamp(0, _hotkeyOptions.length - 1),
            onSelected: (idx) => store.setPttHotkey(_hotkeyOptions[idx]),
          ),
        ),
        const ReiSectionLabel(text: 'Windows'),
        ReiSettingRow(
          title: 'Start at sign-in',
          description: 'Launch Rei automatically when you sign in to Windows.',
          iconAsset: 'assets/icons/local.svg',
          trailing: Switch(
            value: store.autoStart,
            activeThumbColor: palette.buttonPrimaryText,
            activeTrackColor: palette.focus,
            onChanged: store.setAutoStart,
          ),
        ),
        const ReiSectionLabel(text: 'Models'),
        ReiSettingRow(
          title: 'LLM backend',
          description: 'Active intent planner and local model acceleration.',
          iconAsset: 'assets/icons/capabilities.svg',
          trailing: ReiTag(text: store.llmBackend, ink: palette.primary),
        ),
      ],
    );
  }
}

class VoicePicker extends StatelessWidget {
  const VoicePicker({super.key, required this.store});
  final ReiStore store;

  @override
  Widget build(BuildContext context) => Column(
    mainAxisSize: MainAxisSize.min,
    children: [
      ListTile(
        title: const Text('Voice'),
        subtitle: DropdownButton<String>(
          isExpanded: true,
          value: store.voiceOptions.contains(store.voiceChoice)
              ? store.voiceChoice
              : null,
          items: [
            for (final voice in store.voiceOptions)
              DropdownMenuItem(value: voice, child: Text(voice)),
          ],
          onChanged: (voice) {
            if (voice != null) {
              store.bridge.setSettings({'voice_choice': voice});
            }
          },
        ),
      ),
      Wrap(
        children: [
          TextButton(
            onPressed: store.voiceReady
                ? () => store.bridge.setSettings({'voice_preview': true})
                : null,
            child: const Text('Preview voice'),
          ),
          if (store.voiceError.isNotEmpty)
            TextButton(
              onPressed: () =>
                  store.bridge.setSettings({'voice_choice': store.voiceChoice}),
              child: const Text('Retry voice'),
            ),
        ],
      ),
      if (store.voiceError.isNotEmpty) SelectableText(store.voiceError),
    ],
  );
}
