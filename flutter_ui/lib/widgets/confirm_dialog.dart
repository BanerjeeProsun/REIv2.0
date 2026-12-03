import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

/// Modal policy confirmation dialog for R2 (`voice_or_click`) and R3 / tainted
/// (`click`, `click_with_review`, `strict: true`). Esc answers Deny.
class ReiConfirmDialogOverlay extends StatefulWidget {
  const ReiConfirmDialogOverlay({
    super.key,
    required this.request,
    required this.onAnswer,
    this.reduceMotion = false,
  });

  final ConfirmRequestPayload request;
  final void Function(String id, bool approved) onAnswer;
  final bool reduceMotion;

  @override
  State<ReiConfirmDialogOverlay> createState() =>
      _ReiConfirmDialogOverlayState();
}

class _ReiConfirmDialogOverlayState extends State<ReiConfirmDialogOverlay>
    with TickerProviderStateMixin {
  late AnimationController _countdownController;
  late final AnimationController _micPulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 650),
  );

  @override
  void initState() {
    super.initState();
    _initCountdown();
    if (widget.request.hint != null &&
        widget.request.hint!.isNotEmpty &&
        !widget.reduceMotion) {
      _micPulse.repeat(reverse: true);
    }
  }

  void _initCountdown() {
    final secs = widget.request.timeoutS.clamp(1.0, 120.0);
    _countdownController = AnimationController(
      vsync: this,
      duration: Duration(milliseconds: (secs * 1000).round()),
    )..forward();
  }

  @override
  void didUpdateWidget(covariant ReiConfirmDialogOverlay oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.request.id != widget.request.id) {
      _countdownController.dispose();
      _initCountdown();
    }
  }

  @override
  void dispose() {
    _countdownController.dispose();
    _micPulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final req = widget.request;
    final strict = req.strict || req.mode != ConfirmMode.voiceOrClick;
    final hasHint = req.hint != null && req.hint!.isNotEmpty;

    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () =>
            widget.onAnswer(req.id, false),
      },
      child: Focus(
        autofocus: true,
        child: Container(
          color: palette.scrim,
          alignment: Alignment.center,
          child: ReiDialogFrame(
            title: strict ? 'Review & confirm' : 'Confirmation required',
            subtitle: '${req.capability} · ${req.tier}',
            maxWidth: 480,
            body: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Text(
                  req.argsSummary,
                  style: ReiTypography.reading(palette.primary),
                ),
                if (hasHint) ...[
                  const SizedBox(height: ReiSpacing.s16),
                  Row(
                    children: [
                      FadeTransition(
                        opacity:
                            Tween<double>(begin: 0.45, end: 1.0).animate(_micPulse),
                        child: Container(
                          width: 28,
                          height: 28,
                          decoration: BoxDecoration(
                            color: palette.capsule,
                            shape: BoxShape.circle,
                          ),
                          child: Center(
                            child: ReiSvgIcon(
                              asset: 'assets/icons/mic.svg',
                              size: 14,
                              color: palette.primary,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(width: ReiSpacing.s10),
                      Expanded(
                        child: Text(
                          req.hint!,
                          style: ReiTypography.bodyStrong(palette.primary),
                        ),
                      ),
                    ],
                  ),
                ],
                const SizedBox(height: ReiSpacing.s16),
                AnimatedBuilder(
                  animation: _countdownController,
                  builder: (context, _) {
                    final remaining =
                        (1.0 - _countdownController.value).clamp(0.0, 1.0);
                    return Container(
                      height: 3,
                      decoration: BoxDecoration(
                        color: palette.border,
                        borderRadius: BorderRadius.circular(1.5),
                      ),
                      alignment: Alignment.centerLeft,
                      child: FractionallySizedBox(
                        widthFactor: remaining,
                        child: Container(
                          height: 3,
                          decoration: BoxDecoration(
                            color: strict ? palette.error : palette.primary,
                            borderRadius: BorderRadius.circular(1.5),
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ],
            ),
            buttons: [
              ReiPillButton(
                label: 'Deny',
                variant: ReiButtonVariant.outline,
                onPressed: () => widget.onAnswer(req.id, false),
              ),
              ReiPillButton(
                label: strict ? 'Confirm' : 'Allow',
                variant: ReiButtonVariant.primary,
                accentPrimary: true,
                onPressed: () => widget.onAnswer(req.id, true),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
