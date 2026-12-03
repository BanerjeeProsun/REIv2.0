import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

Future<void> showPrivacyModeDialog(
  BuildContext context, {
  required ReiPrivacyMode currentMode,
  ReiPrivacyMode? initialSelected,
  required ValueChanged<ReiPrivacyMode> onConfirm,
}) {
  return showGeneralDialog<void>(
    context: context,
    barrierDismissible: true,
    barrierLabel: 'Close privacy mode dialog',
    barrierColor: ReiPalette.of(context).scrim,
    transitionDuration: ReiMotion.page,
    pageBuilder: (dialogContext, _, _) => _PrivacyModeDialog(
      currentMode: currentMode,
      initialSelected: initialSelected ?? currentMode,
      onConfirm: onConfirm,
    ),
    transitionBuilder: (_, anim, _, child) {
      final curved = CurvedAnimation(parent: anim, curve: ReiMotion.curve);
      return FadeTransition(
        opacity: curved,
        child: ScaleTransition(
          scale: Tween<double>(begin: 0.98, end: 1.0).animate(curved),
          child: child,
        ),
      );
    },
  );
}

class _PrivacyModeDialog extends StatefulWidget {
  const _PrivacyModeDialog({
    required this.currentMode,
    required this.initialSelected,
    required this.onConfirm,
  });

  final ReiPrivacyMode currentMode;
  final ReiPrivacyMode initialSelected;
  final ValueChanged<ReiPrivacyMode> onConfirm;

  @override
  State<_PrivacyModeDialog> createState() => _PrivacyModeDialogState();
}

class _PrivacyModeDialogState extends State<_PrivacyModeDialog> {
  late int _selectedIndex =
      ReiPrivacyMode.values.indexOf(widget.initialSelected).clamp(0, 2);

  ReiPrivacyMode get _selectedMode => ReiPrivacyMode.values[_selectedIndex];
  bool get _changed => _selectedMode != widget.currentMode;

  void _move(int step) {
    final len = ReiPrivacyMode.values.length;
    setState(() {
      _selectedIndex = (_selectedIndex + step + len) % len;
    });
  }

  void _confirm() {
    if (_changed) {
      widget.onConfirm(_selectedMode);
    }
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final showCloudNotice =
        _selectedMode == ReiPrivacyMode.cloudAssisted && _changed;

    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.arrowUp): () => _move(-1),
        const SingleActivator(LogicalKeyboardKey.arrowDown): () => _move(1),
        const SingleActivator(LogicalKeyboardKey.enter): _confirm,
        const SingleActivator(LogicalKeyboardKey.escape): () =>
            Navigator.of(context).pop(),
      },
      child: Focus(
        autofocus: true,
        child: ReiDialogFrame(
          title: 'Privacy mode',
          subtitle: 'Choose where Rei thinks and what it can reach.',
          maxWidth: 540,
          body: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              for (int i = 0; i < ReiPrivacyMode.values.length; i++) ...[
                if (i > 0) const SizedBox(height: ReiSpacing.s8),
                ReiOptionTile(
                  title: ReiPrivacyMode.values[i].label,
                  description: ReiPrivacyMode.values[i].description,
                  iconAsset: ReiPrivacyMode.values[i].iconAsset,
                  selected: _selectedIndex == i,
                  trailingLabel:
                      widget.currentMode == ReiPrivacyMode.values[i]
                          ? 'Current'
                          : '',
                  onTap: () => setState(() => _selectedIndex = i),
                ),
              ],
              if (showCloudNotice) ...[
                const SizedBox(height: ReiSpacing.s12),
                Container(
                  padding: const EdgeInsets.all(ReiSpacing.s14),
                  decoration: BoxDecoration(
                    color: palette.canvas,
                    borderRadius: BorderRadius.circular(ReiRadii.notice),
                    border: Border.all(color: palette.border, width: 1),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(top: 1),
                        child: ReiSvgIcon(
                          asset: 'assets/icons/cloud.svg',
                          size: 16,
                          color: palette.primary,
                        ),
                      ),
                      const SizedBox(width: ReiSpacing.s12),
                      Expanded(
                        child: Text(
                          'Complex requests may be sent to the cloud planner. Names, emails and secrets are anonymised on-device first.',
                          style: ReiTypography.body(palette.primary),
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ],
          ),
          buttons: [
            ReiPillButton(
              label: 'Cancel',
              variant: ReiButtonVariant.outline,
              onPressed: () => Navigator.of(context).pop(),
            ),
            ReiPillButton(
              label: _changed ? 'Switch to ${_selectedMode.label}' : 'Switch',
              variant: ReiButtonVariant.primary,
              accentPrimary: true,
              onPressed: _changed ? _confirm : null,
            ),
          ],
        ),
      ),
    );
  }
}
