import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_svg/flutter_svg.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';

class ReiSvgIcon extends StatelessWidget {
  const ReiSvgIcon({
    super.key,
    required this.asset,
    this.size = 18,
    this.color,
  });

  final String asset;
  final double size;
  final Color? color;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return SvgPicture.asset(
      asset,
      width: size,
      height: size,
      colorFilter: ColorFilter.mode(color ?? palette.primary, BlendMode.srcIn),
    );
  }
}

/// 1px `#0071E3` focus ring offset 2px outside the child's border radius.
class ReiFocusRing extends StatelessWidget {
  const ReiFocusRing({
    super.key,
    required this.focused,
    required this.borderRadius,
    required this.child,
  });

  final bool focused;
  final double borderRadius;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Container(
      padding: const EdgeInsets.all(2),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(
          borderRadius >= 9000 ? 9999 : borderRadius + 2,
        ),
        border: Border.all(
          color: focused ? palette.focus : Colors.transparent,
          width: 1,
        ),
      ),
      child: child,
    );
  }
}

class ReiSectionLabel extends StatelessWidget {
  const ReiSectionLabel({super.key, required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: ReiSpacing.s12, bottom: ReiSpacing.s4),
      child: Text(
        text,
        style: ReiTypography.caption(palette.secondary),
      ),
    );
  }
}

class ReiSurfaceCard extends StatefulWidget {
  const ReiSurfaceCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(ReiSpacing.cardPadding),
    this.hoverable = false,
    this.outlined = false,
    this.onTap,
  });

  final Widget child;
  final EdgeInsetsGeometry padding;
  final bool hoverable;
  final bool outlined;
  final VoidCallback? onTap;

  @override
  State<ReiSurfaceCard> createState() => _ReiSurfaceCardState();
}

class _ReiSurfaceCardState extends State<ReiSurfaceCard> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final isLight = Theme.of(context).brightness == Brightness.light;
    final showBorder = widget.outlined || isLight || (widget.hoverable && _hovered);
    final bg = (widget.hoverable && _hovered)
        ? palette.surfaceHover
        : palette.surface;

    Widget card = AnimatedContainer(
      duration: ReiMotion.fast,
      padding: widget.padding,
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(ReiRadii.card),
        border: Border.all(
          color: showBorder ? palette.border : Colors.transparent,
          width: 1,
        ),
      ),
      child: widget.child,
    );

    if (widget.onTap != null) {
      card = FocusableActionDetector(
        onShowFocusHighlight: (v) => setState(() => _focused = v),
        onShowHoverHighlight: (v) => setState(() => _hovered = v),
        mouseCursor: SystemMouseCursors.click,
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
          SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        },
        actions: {
          ActivateIntent: CallbackAction<ActivateIntent>(
            onInvoke: (_) {
              widget.onTap?.call();
              return null;
            },
          ),
        },
        child: GestureDetector(
          onTap: widget.onTap,
          child: ReiFocusRing(
            focused: _focused,
            borderRadius: ReiRadii.card,
            child: card,
          ),
        ),
      );
    } else if (widget.hoverable) {
      card = MouseRegion(
        onEnter: (_) => setState(() => _hovered = true),
        onExit: (_) => setState(() => _hovered = false),
        child: card,
      );
    }

    return card;
  }
}

enum ReiButtonVariant { primary, outline, capsule, ghost }

class ReiPillButton extends StatefulWidget {
  const ReiPillButton({
    super.key,
    required this.label,
    this.onPressed,
    this.variant = ReiButtonVariant.outline,
    this.small = false,
    this.iconAsset,
    this.accentPrimary = false,
  });

  final String label;
  final VoidCallback? onPressed;
  final ReiButtonVariant variant;
  final bool small;
  final String? iconAsset;
  final bool accentPrimary;

  @override
  State<ReiPillButton> createState() => _ReiPillButtonState();
}

class _ReiPillButtonState extends State<ReiPillButton> {
  bool _hovered = false;
  bool _pressed = false;
  bool _focused = false;

  bool get _enabled => widget.onPressed != null;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final height = widget.small ? 30.0 : 38.0;
    final hPad = widget.small ? 14.0 : 18.0;

    final Color bg;
    final Color fg;
    final Color border;

    switch (widget.variant) {
      case ReiButtonVariant.primary:
        final baseFill =
            widget.accentPrimary ? palette.focus : palette.buttonPrimaryFill;
        final baseText =
            widget.accentPrimary ? Colors.white : palette.buttonPrimaryText;
        bg = _pressed
            ? baseFill.withValues(alpha: 0.85)
            : _hovered
                ? baseFill.withValues(alpha: 0.92)
                : baseFill;
        fg = baseText;
        border = Colors.transparent;
      case ReiButtonVariant.capsule:
        bg = _hovered ? palette.capsuleHover : palette.capsule;
        fg = _hovered ? palette.primary : palette.navInactive;
        border = Colors.transparent;
      case ReiButtonVariant.outline:
        bg = _hovered ? palette.hoverFill : Colors.transparent;
        fg = palette.buttonSecondaryText;
        border = _hovered ? palette.primary : palette.buttonSecondaryBorder;
      case ReiButtonVariant.ghost:
        bg = Colors.transparent;
        fg = palette.tertiary;
        border = Colors.transparent;
    }

    final textStyle =
        (widget.small ? ReiTypography.utilityNav(fg) : ReiTypography.body(fg))
            .copyWith(
      fontWeight: (widget.variant == ReiButtonVariant.primary ||
              widget.variant == ReiButtonVariant.outline)
          ? FontWeight.w500
          : FontWeight.w400,
      decoration: widget.variant == ReiButtonVariant.ghost && _hovered
          ? TextDecoration.underline
          : TextDecoration.none,
      decorationColor: fg,
    );

    return Semantics(
      button: true,
      enabled: _enabled,
      label: widget.label,
      child: FocusableActionDetector(
        enabled: _enabled,
        onShowFocusHighlight: (v) => setState(() => _focused = v),
        onShowHoverHighlight: (v) => setState(() => _hovered = v),
        mouseCursor:
            _enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
          SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        },
        actions: {
          ActivateIntent: CallbackAction<ActivateIntent>(
            onInvoke: (_) {
              if (_enabled) widget.onPressed?.call();
              return null;
            },
          ),
        },
        child: GestureDetector(
          onTapDown: _enabled ? (_) => setState(() => _pressed = true) : null,
          onTapUp: _enabled ? (_) => setState(() => _pressed = false) : null,
          onTapCancel: () => setState(() => _pressed = false),
          onTap: _enabled ? widget.onPressed : null,
          child: Opacity(
            opacity: _enabled ? 1.0 : 0.40,
            child: AnimatedScale(
              scale: _pressed ? 0.97 : 1.0,
              duration: ReiMotion.exit,
              curve: ReiMotion.curve,
              child: ReiFocusRing(
                focused: _focused,
                borderRadius: ReiRadii.pill,
                child: AnimatedContainer(
                  duration: ReiMotion.fast,
                  height: height,
                  padding: EdgeInsets.symmetric(horizontal: hPad),
                  decoration: BoxDecoration(
                    color: bg,
                    borderRadius: BorderRadius.circular(ReiRadii.pill),
                    border: Border.all(
                      color: border,
                      width: widget.variant == ReiButtonVariant.outline ? 1 : 0,
                    ),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (widget.iconAsset != null) ...[
                        ReiSvgIcon(
                          asset: widget.iconAsset!,
                          size: widget.small ? 13 : 15,
                          color: fg,
                        ),
                        if (widget.label.isNotEmpty)
                          const SizedBox(width: ReiSpacing.s6),
                      ],
                      if (widget.label.isNotEmpty)
                        Text(widget.label, style: textStyle),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class ReiIconButton extends StatefulWidget {
  const ReiIconButton({
    super.key,
    required this.iconAsset,
    required this.tooltip,
    this.onPressed,
    this.variant = ReiButtonVariant.capsule,
    this.size = 36,
    this.iconSize = 15,
    this.active = false,
  });

  final String iconAsset;
  final String tooltip;
  final VoidCallback? onPressed;
  final ReiButtonVariant variant;
  final double size;
  final double iconSize;
  final bool active;

  @override
  State<ReiIconButton> createState() => _ReiIconButtonState();
}

class _ReiIconButtonState extends State<ReiIconButton> {
  bool _hovered = false;
  bool _pressed = false;
  bool _focused = false;

  bool get _enabled => widget.onPressed != null;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final Color bg;
    final Color fg;
    final Color border;

    switch (widget.variant) {
      case ReiButtonVariant.primary:
        bg = widget.active ? palette.focus : palette.buttonPrimaryFill;
        fg = widget.active ? Colors.white : palette.buttonPrimaryText;
        border = Colors.transparent;
      case ReiButtonVariant.outline:
        bg = _hovered ? palette.hoverFill : Colors.transparent;
        fg = palette.primary;
        border = _hovered ? palette.primary : palette.borderStrong;
      case ReiButtonVariant.capsule:
        bg = widget.active
            ? palette.focus
            : _hovered
                ? palette.capsuleHover
                : palette.capsule;
        fg = widget.active ? Colors.white : palette.primary;
        border = Colors.transparent;
      case ReiButtonVariant.ghost:
        bg = _hovered ? palette.hoverFill : Colors.transparent;
        fg = _hovered ? palette.primary : palette.secondary;
        border = Colors.transparent;
    }

    return Tooltip(
      message: widget.tooltip,
      child: Semantics(
        button: true,
        enabled: _enabled,
        label: widget.tooltip,
        child: FocusableActionDetector(
          enabled: _enabled,
          onShowFocusHighlight: (v) => setState(() => _focused = v),
          onShowHoverHighlight: (v) => setState(() => _hovered = v),
          mouseCursor:
              _enabled ? SystemMouseCursors.click : SystemMouseCursors.basic,
          shortcuts: const {
            SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
            SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
          },
          actions: {
            ActivateIntent: CallbackAction<ActivateIntent>(
              onInvoke: (_) {
                if (_enabled) widget.onPressed?.call();
                return null;
              },
            ),
          },
          child: GestureDetector(
            onTapDown: _enabled ? (_) => setState(() => _pressed = true) : null,
            onTapUp: _enabled ? (_) => setState(() => _pressed = false) : null,
            onTapCancel: () => setState(() => _pressed = false),
            onTap: _enabled ? widget.onPressed : null,
            child: AnimatedScale(
              scale: _pressed ? 0.96 : 1.0,
              duration: ReiMotion.exit,
              curve: ReiMotion.curve,
              child: ReiFocusRing(
                focused: _focused,
                borderRadius: ReiRadii.pill,
                child: AnimatedContainer(
                  duration: ReiMotion.fast,
                  width: widget.size,
                  height: widget.size,
                  decoration: BoxDecoration(
                    color: bg,
                    shape: BoxShape.circle,
                    border: border == Colors.transparent
                        ? null
                        : Border.all(color: border, width: 1),
                  ),
                  child: Center(
                    child: ReiSvgIcon(
                      asset: widget.iconAsset,
                      size: widget.iconSize,
                      color: fg,
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class ReiInputField extends StatefulWidget {
  const ReiInputField({
    super.key,
    required this.controller,
    this.label = '',
    this.placeholder = '',
    this.secret = false,
    this.focusNode,
    this.onSubmitted,
    this.autofocus = false,
  });

  final TextEditingController controller;
  final String label;
  final String placeholder;
  final bool secret;
  final FocusNode? focusNode;
  final ValueChanged<String>? onSubmitted;
  final bool autofocus;

  @override
  State<ReiInputField> createState() => _ReiInputFieldState();
}

class _ReiInputFieldState extends State<ReiInputField> {
  late final FocusNode _focusNode = widget.focusNode ?? FocusNode();
  bool _ownsFocusNode = false;
  bool _hovered = false;
  bool _focused = false;

  @override
  void initState() {
    super.initState();
    _ownsFocusNode = widget.focusNode == null;
    _focusNode.addListener(_onFocusChange);
  }

  void _onFocusChange() {
    if (mounted) setState(() => _focused = _focusNode.hasFocus);
  }

  @override
  void dispose() {
    _focusNode.removeListener(_onFocusChange);
    if (_ownsFocusNode) _focusNode.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        if (widget.label.isNotEmpty) ...[
          Padding(
            padding: const EdgeInsets.only(left: ReiSpacing.s4),
            child: Text(
              widget.label,
              style: ReiTypography.bodyStrong(
                _focused ? palette.primary : palette.secondary,
              ),
            ),
          ),
          const SizedBox(height: ReiSpacing.s8),
        ],
        MouseRegion(
          onEnter: (_) => setState(() => _hovered = true),
          onExit: (_) => setState(() => _hovered = false),
          child: ReiFocusRing(
            focused: _focused,
            borderRadius: ReiRadii.pill,
            child: AnimatedContainer(
              duration: ReiMotion.fast,
              height: 48,
              padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s24),
              decoration: BoxDecoration(
                color: (_hovered && !_focused)
                    ? palette.fieldFillHover
                    : palette.fieldFill,
                borderRadius: BorderRadius.circular(ReiRadii.pill),
                border: Border.all(
                  color: (_hovered || _focused)
                      ? palette.secondary
                      : palette.borderStrong,
                  width: 1,
                ),
              ),
              child: Center(
                child: TextField(
                  controller: widget.controller,
                  focusNode: _focusNode,
                  autofocus: widget.autofocus,
                  obscureText: widget.secret,
                  obscuringCharacter: '•',
                  style: ReiTypography.reading(palette.primary),
                  onSubmitted: widget.onSubmitted,
                  decoration: InputDecoration(
                    isDense: true,
                    border: InputBorder.none,
                    hintText: widget.placeholder,
                    hintStyle: ReiTypography.reading(palette.secondary),
                    contentPadding: EdgeInsets.zero,
                  ),
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

class ReiSegmentedControl extends StatefulWidget {
  const ReiSegmentedControl({
    super.key,
    required this.options,
    required this.currentIndex,
    required this.onSelected,
    this.segmentWidth = 104,
  });

  final List<String> options;
  final int currentIndex;
  final ValueChanged<int> onSelected;
  final double segmentWidth;

  @override
  State<ReiSegmentedControl> createState() => _ReiSegmentedControlState();
}

class _ReiSegmentedControlState extends State<ReiSegmentedControl> {
  bool _focused = false;
  int? _hoveredIndex;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final totalWidth = widget.segmentWidth * widget.options.length + 8;
    final clampedIndex =
        widget.currentIndex.clamp(0, (widget.options.length - 1).clamp(0, 99));

    return FocusableActionDetector(
      onShowFocusHighlight: (v) => setState(() => _focused = v),
      shortcuts: {
        const SingleActivator(LogicalKeyboardKey.arrowLeft):
            const _StepSegmentIntent(-1),
        const SingleActivator(LogicalKeyboardKey.arrowRight):
            const _StepSegmentIntent(1),
      },
      actions: {
        _StepSegmentIntent: CallbackAction<_StepSegmentIntent>(
          onInvoke: (intent) {
            final next = clampedIndex + intent.delta;
            if (next >= 0 && next < widget.options.length) {
              widget.onSelected(next);
            }
            return null;
          },
        ),
      },
      child: ReiFocusRing(
        focused: _focused,
        borderRadius: ReiRadii.pill,
        child: Container(
          width: totalWidth,
          height: 36,
          decoration: BoxDecoration(
            color: palette.subdued,
            borderRadius: BorderRadius.circular(ReiRadii.pill),
            border: Border.all(color: palette.border, width: 1),
          ),
          child: Stack(
            children: [
              AnimatedPositioned(
                duration: ReiMotion.page,
                curve: ReiMotion.curve,
                left: 4 + clampedIndex * widget.segmentWidth,
                top: 4,
                width: widget.segmentWidth,
                height: 26,
                child: Container(
                  decoration: BoxDecoration(
                    color: palette.border,
                    borderRadius: BorderRadius.circular(ReiRadii.pill),
                  ),
                ),
              ),
              Positioned(
                left: 4,
                top: 4,
                bottom: 4,
                child: Row(
                  children: [
                    for (int i = 0; i < widget.options.length; i++)
                      MouseRegion(
                        cursor: i == clampedIndex
                            ? SystemMouseCursors.basic
                            : SystemMouseCursors.click,
                        onEnter: (_) => setState(() => _hoveredIndex = i),
                        onExit: (_) => setState(() => _hoveredIndex = null),
                        child: GestureDetector(
                          onTap: () {
                            if (i != clampedIndex) widget.onSelected(i);
                          },
                          behavior: HitTestBehavior.opaque,
                          child: SizedBox(
                            width: widget.segmentWidth,
                            height: 26,
                            child: Center(
                              child: Text(
                                widget.options[i],
                                style: ReiTypography.utilityNav(
                                  (i == clampedIndex || _hoveredIndex == i)
                                      ? palette.primary
                                      : palette.secondary,
                                ).copyWith(
                                  fontWeight: i == clampedIndex
                                      ? FontWeight.w600
                                      : FontWeight.w400,
                                ),
                              ),
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _StepSegmentIntent extends Intent {
  const _StepSegmentIntent(this.delta);
  final int delta;
}

class ReiTag extends StatelessWidget {
  const ReiTag({
    super.key,
    required this.text,
    this.ink,
    this.dot = false,
    this.dotColor,
  });

  final String text;
  final Color? ink;
  final bool dot;
  final Color? dotColor;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final resolvedInk = ink ?? palette.secondary;
    final resolvedDot = dotColor ?? resolvedInk;

    return Container(
      height: 24,
      padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s10),
      decoration: BoxDecoration(
        color: palette.border.withValues(alpha: 0.55),
        borderRadius: BorderRadius.circular(ReiRadii.pill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (dot) ...[
            Container(
              width: 6,
              height: 6,
              decoration: BoxDecoration(
                color: resolvedDot,
                shape: BoxShape.circle,
              ),
            ),
            const SizedBox(width: ReiSpacing.s6),
          ],
          Text(
            text,
            style: ReiTypography.utilityNav(resolvedInk),
          ),
        ],
      ),
    );
  }
}

class ReiStatusCapsule extends StatefulWidget {
  const ReiStatusCapsule({
    super.key,
    required this.state,
    required this.text,
    this.reduceMotion = false,
  });

  final ReiCoreState state;
  final String text;
  final bool reduceMotion;

  @override
  State<ReiStatusCapsule> createState() => _ReiStatusCapsuleState();
}

class _ReiStatusCapsuleState extends State<ReiStatusCapsule>
    with SingleTickerProviderStateMixin {
  late final AnimationController _pulse = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 800),
  );

  @override
  void initState() {
    super.initState();
    _syncAnimation();
  }

  @override
  void didUpdateWidget(covariant ReiStatusCapsule oldWidget) {
    super.didUpdateWidget(oldWidget);
    _syncAnimation();
  }

  void _syncAnimation() {
    if (widget.state == ReiCoreState.listening && !widget.reduceMotion) {
      if (!_pulse.isAnimating) _pulse.repeat(reverse: true);
    } else {
      _pulse.stop();
      _pulse.value = 1.0;
    }
  }

  @override
  void dispose() {
    _pulse.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final dotColor = switch (widget.state) {
      ReiCoreState.idle => palette.secondary,
      ReiCoreState.locked => palette.error,
      ReiCoreState.thinking => palette.tertiary,
      _ => palette.primary,
    };

    return Semantics(
      liveRegion: true,
      label: 'Assistant state: ${widget.state.wireValue}, ${widget.text}',
      child: Container(
        height: 28,
        padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s12),
        decoration: BoxDecoration(
          color: palette.capsule,
          borderRadius: BorderRadius.circular(ReiRadii.pill),
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            FadeTransition(
              opacity: Tween<double>(begin: 0.3, end: 1.0).animate(_pulse),
              child: Container(
                width: 6,
                height: 6,
                decoration: BoxDecoration(
                  color: dotColor,
                  shape: BoxShape.circle,
                ),
              ),
            ),
            const SizedBox(width: ReiSpacing.s8),
            Text(
              widget.text,
              style: ReiTypography.utilityNav(palette.navInactive),
            ),
          ],
        ),
      ),
    );
  }
}

class ReiNowPlayingCapsule extends StatelessWidget {
  const ReiNowPlayingCapsule({
    super.key,
    required this.info,
    required this.onCommand,
    this.maxTitleWidth = 180,
  });

  final NowPlayingInfo info;
  final ValueChanged<String> onCommand;
  final double maxTitleWidth;

  @override
  Widget build(BuildContext context) {
    if (!info.active) return const SizedBox.shrink();
    final palette = ReiPalette.of(context);

    return Container(
      height: 28,
      padding: const EdgeInsets.only(left: ReiSpacing.s12, right: ReiSpacing.s4),
      decoration: BoxDecoration(
        color: palette.capsule,
        borderRadius: BorderRadius.circular(ReiRadii.pill),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          ReiSvgIcon(
            asset: 'assets/icons/music.svg',
            size: 12,
            color: palette.primary,
          ),
          const SizedBox(width: ReiSpacing.s6),
          ConstrainedBox(
            constraints: BoxConstraints(maxWidth: maxTitleWidth),
            child: Text(
              info.paused ? '${info.title} · Paused' : info.title,
              overflow: TextOverflow.ellipsis,
              style: ReiTypography.utilityNav(palette.navInactive),
            ),
          ),
          const SizedBox(width: ReiSpacing.s4),
          ReiIconButton(
            size: 22,
            iconSize: 10,
            variant: ReiButtonVariant.ghost,
            iconAsset: info.paused
                ? 'assets/icons/play.svg'
                : 'assets/icons/pause.svg',
            tooltip: info.paused ? 'Play' : 'Pause',
            onPressed: () => onCommand('toggle'),
          ),
          ReiIconButton(
            size: 22,
            iconSize: 10,
            variant: ReiButtonVariant.ghost,
            iconAsset: 'assets/icons/stop.svg',
            tooltip: 'Stop music',
            onPressed: () => onCommand('stop'),
          ),
        ],
      ),
    );
  }
}

class ReiSettingRow extends StatelessWidget {
  const ReiSettingRow({
    super.key,
    required this.title,
    this.description = '',
    this.iconAsset,
    required this.trailing,
  });

  final String title;
  final String description;
  final String? iconAsset;
  final Widget trailing;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return ReiSurfaceCard(
      padding: const EdgeInsets.all(ReiSpacing.s20),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.center,
        children: [
          if (iconAsset != null) ...[
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(
                color: palette.canvas,
                borderRadius: BorderRadius.circular(ReiRadii.iconTile),
                border: Border.all(color: palette.border, width: 1),
              ),
              child: Center(
                child: ReiSvgIcon(
                  asset: iconAsset!,
                  size: 18,
                  color: palette.primary,
                ),
              ),
            ),
            const SizedBox(width: ReiSpacing.s16),
          ],
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: ReiTypography.sectionNav(palette.primary),
                  overflow: TextOverflow.ellipsis,
                ),
                if (description.isNotEmpty) ...[
                  const SizedBox(height: 2),
                  Text(
                    description,
                    style: ReiTypography.body(palette.secondary),
                  ),
                ],
              ],
            ),
          ),
          const SizedBox(width: ReiSpacing.s16),
          trailing,
        ],
      ),
    );
  }
}

class ReiOptionTile extends StatefulWidget {
  const ReiOptionTile({
    super.key,
    required this.title,
    required this.description,
    required this.selected,
    required this.onTap,
    this.iconAsset,
    this.trailingLabel = '',
  });

  final String title;
  final String description;
  final bool selected;
  final VoidCallback onTap;
  final String? iconAsset;
  final String trailingLabel;

  @override
  State<ReiOptionTile> createState() => _ReiOptionTileState();
}

class _ReiOptionTileState extends State<ReiOptionTile> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final bg = (_hovered && !widget.selected) ? palette.subdued : palette.canvas;
    final border = widget.selected
        ? palette.focus
        : _hovered
            ? palette.borderStrong
            : palette.border;

    return Semantics(
      selected: widget.selected,
      button: true,
      label: widget.title,
      child: FocusableActionDetector(
        onShowFocusHighlight: (v) => setState(() => _focused = v),
        onShowHoverHighlight: (v) => setState(() => _hovered = v),
        mouseCursor: SystemMouseCursors.click,
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
          SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        },
        actions: {
          ActivateIntent: CallbackAction<ActivateIntent>(
            onInvoke: (_) {
              widget.onTap();
              return null;
            },
          ),
        },
        child: GestureDetector(
          onTap: widget.onTap,
          child: ReiFocusRing(
            focused: _focused,
            borderRadius: ReiRadii.nav,
            child: AnimatedContainer(
              duration: ReiMotion.fast,
              padding: const EdgeInsets.all(ReiSpacing.s16),
              decoration: BoxDecoration(
                color: bg,
                borderRadius: BorderRadius.circular(ReiRadii.nav),
                border: Border.all(color: border, width: 1),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (widget.iconAsset != null) ...[
                    Padding(
                      padding: const EdgeInsets.only(top: 2),
                      child: ReiSvgIcon(
                        asset: widget.iconAsset!,
                        size: 20,
                        color: widget.selected
                            ? palette.primary
                            : palette.secondary,
                      ),
                    ),
                    const SizedBox(width: ReiSpacing.s14),
                  ],
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            Text(
                              widget.title,
                              style: ReiTypography.sectionNav(palette.primary),
                            ),
                            if (widget.trailingLabel.isNotEmpty) ...[
                              const SizedBox(width: ReiSpacing.s8),
                              Text(
                                widget.trailingLabel,
                                style: ReiTypography.utilityNav(
                                  palette.secondary,
                                ),
                              ),
                            ],
                          ],
                        ),
                        if (widget.description.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            widget.description,
                            style: ReiTypography.body(palette.secondary),
                          ),
                        ],
                      ],
                    ),
                  ),
                  const SizedBox(width: ReiSpacing.s14),
                  Padding(
                    padding: const EdgeInsets.only(top: 2),
                    child: AnimatedContainer(
                      duration: ReiMotion.fast,
                      width: 20,
                      height: 20,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: widget.selected
                            ? palette.focus
                            : Colors.transparent,
                        border: widget.selected
                            ? null
                            : Border.all(color: palette.borderStrong, width: 1),
                      ),
                      child: widget.selected
                          ? const Center(
                              child: ReiSvgIcon(
                                asset: 'assets/icons/check.svg',
                                size: 12,
                                color: Colors.white,
                              ),
                            )
                          : null,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class ReiEmptyState extends StatelessWidget {
  const ReiEmptyState({
    super.key,
    required this.iconAsset,
    required this.title,
    required this.body,
    this.marker,
  });

  final String iconAsset;
  final String title;
  final String body;
  final String? marker;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return ReiSurfaceCard(
      padding: const EdgeInsets.symmetric(
        horizontal: ReiSpacing.s32,
        vertical: ReiSpacing.s48,
      ),
      child: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 420),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Container(
                width: 48,
                height: 48,
                decoration: BoxDecoration(
                  color: palette.canvas,
                  borderRadius: BorderRadius.circular(ReiRadii.iconTile),
                  border: Border.all(color: palette.border, width: 1),
                ),
                child: Center(
                  child: ReiSvgIcon(
                    asset: iconAsset,
                    size: 22,
                    color: palette.primary,
                  ),
                ),
              ),
              if (marker != null && marker!.isNotEmpty) ...[
                const SizedBox(height: ReiSpacing.s16),
                Text(
                  marker!,
                  style: ReiTypography.caption(palette.tertiary),
                ),
              ],
              const SizedBox(height: ReiSpacing.s12),
              Text(
                title,
                textAlign: TextAlign.center,
                style: ReiTypography.productLabel(palette.primary),
              ),
              const SizedBox(height: ReiSpacing.s8),
              Text(
                body,
                textAlign: TextAlign.center,
                style: ReiTypography.body(palette.secondary),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class ReiPageScaffold extends StatelessWidget {
  const ReiPageScaffold({
    super.key,
    required this.title,
    required this.subtitle,
    required this.children,
    this.actions = const [],
  });

  final String title;
  final String subtitle;
  final List<Widget> children;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Scrollbar(
      thumbVisibility: false,
      child: SingleChildScrollView(
        padding: const EdgeInsets.only(
          left: ReiSpacing.pageMarginX,
          right: ReiSpacing.pageMarginX,
          top: ReiSpacing.pageMarginTop,
          bottom: ReiSpacing.s48,
        ),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: ReiSpacing.pageMaxWidth),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            title,
                            style: ReiTypography.headline(palette.primary),
                          ),
                          if (subtitle.isNotEmpty) ...[
                            const SizedBox(height: ReiSpacing.s8),
                            Text(
                              subtitle,
                              style: ReiTypography.reading(palette.secondary),
                            ),
                          ],
                        ],
                      ),
                    ),
                    if (actions.isNotEmpty) ...[
                      const SizedBox(width: ReiSpacing.s16),
                      Wrap(
                        spacing: ReiSpacing.s8,
                        children: actions,
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: ReiSpacing.s32),
                for (int i = 0; i < children.length; i++) ...[
                  if (i > 0) const SizedBox(height: ReiSpacing.s12),
                  children[i],
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class ReiDialogFrame extends StatelessWidget {
  const ReiDialogFrame({
    super.key,
    required this.title,
    this.subtitle = '',
    required this.body,
    required this.buttons,
    this.maxWidth = 480,
  });

  final String title;
  final String subtitle;
  final Widget body;
  final List<Widget> buttons;
  final double maxWidth;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Dialog(
      backgroundColor: palette.surface,
      elevation: 0,
      insetPadding: const EdgeInsets.all(ReiSpacing.s24),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(ReiRadii.card),
        side: BorderSide(color: palette.border, width: 1),
      ),
      child: ConstrainedBox(
        constraints: BoxConstraints(maxWidth: maxWidth),
        child: Padding(
          padding: const EdgeInsets.all(ReiSpacing.s32),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                title,
                style: ReiTypography.featureStat(palette.primary),
              ),
              if (subtitle.isNotEmpty) ...[
                const SizedBox(height: ReiSpacing.s8),
                Text(
                  subtitle,
                  style: ReiTypography.body(palette.secondary),
                ),
              ],
              const SizedBox(height: ReiSpacing.s24),
              Flexible(
                child: SingleChildScrollView(
                  child: body,
                ),
              ),
              const SizedBox(height: ReiSpacing.s24),
              Wrap(
                alignment: WrapAlignment.end,
                spacing: ReiSpacing.s8,
                runSpacing: ReiSpacing.s8,
                children: buttons,
              ),
            ],
          ),
        ),
      ),
    );
  }
}
