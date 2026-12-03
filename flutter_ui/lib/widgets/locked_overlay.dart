import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';
import 'package:rei_ui/widgets/rei_orb.dart';

/// Full-stage lock screen rendered when core state is `locked` pending
/// backend-enforced Windows Hello verification.
class LockedOverlay extends StatelessWidget {
  const LockedOverlay({
    super.key,
    required this.reduceMotion,
    required this.onUnlock,
    this.errorMessage,
  });

  final bool reduceMotion;
  final VoidCallback onUnlock;
  final String? errorMessage;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Container(
      color: palette.canvas,
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: Padding(
            padding: const EdgeInsets.all(ReiSpacing.s32),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                ReiOrb(
                  state: ReiCoreState.locked,
                  size: 130,
                  reduceMotion: reduceMotion,
                ),
                const SizedBox(height: ReiSpacing.s24),
                const ReiStatusCapsule(
                  state: ReiCoreState.locked,
                  text: 'Session locked',
                ),
                const SizedBox(height: ReiSpacing.s24),
                Text(
                  'Verify your identity',
                  textAlign: TextAlign.center,
                  style: ReiTypography.heroName(palette.primary),
                ),
                const SizedBox(height: ReiSpacing.s8),
                Text(
                  'Rei requires Windows Hello or your device PIN before unlocking voice and desktop capabilities.',
                  textAlign: TextAlign.center,
                  style: ReiTypography.reading(palette.secondary),
                ),
                if (errorMessage != null && errorMessage!.isNotEmpty) ...[
                  const SizedBox(height: ReiSpacing.s16),
                  Container(
                    padding: const EdgeInsets.all(ReiSpacing.s12),
                    decoration: BoxDecoration(
                      color: palette.surface,
                      borderRadius: BorderRadius.circular(ReiRadii.notice),
                      border: Border.all(color: palette.error, width: 1),
                    ),
                    child: Text(
                      errorMessage!,
                      textAlign: TextAlign.center,
                      style: ReiTypography.body(palette.error),
                    ),
                  ),
                ],
                const SizedBox(height: ReiSpacing.s28),
                ReiPillButton(
                  label: 'Unlock with Windows Hello',
                  variant: ReiButtonVariant.primary,
                  accentPrimary: true,
                  onPressed: onUnlock,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
