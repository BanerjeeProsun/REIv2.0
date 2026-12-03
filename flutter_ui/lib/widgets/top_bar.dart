import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/theme/theme_controller.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class ReiTopBar extends StatelessWidget {
  const ReiTopBar({
    super.key,
    required this.currentPage,
    required this.coreState,
    required this.privacyMode,
    required this.nowPlaying,
    required this.themePreference,
    required this.onSelectPage,
    required this.onOpenPrivacyDialog,
    required this.onCycleTheme,
    required this.onOpenCommandPalette,
    required this.onPlayerCommand,
  });

  final ReiPage currentPage;
  final ReiCoreState coreState;
  final ReiPrivacyMode privacyMode;
  final NowPlayingInfo nowPlaying;
  final ReiThemePreference themePreference;
  final ValueChanged<ReiPage> onSelectPage;
  final VoidCallback onOpenPrivacyDialog;
  final VoidCallback onCycleTheme;
  final VoidCallback onOpenCommandPalette;
  final ValueChanged<String> onPlayerCommand;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return LayoutBuilder(
      builder: (context, constraints) {
        final width = constraints.maxWidth;
        final compactPrivacy = width < 960;
        final narrowNav = width < (nowPlaying.active ? 1480 : 1260);
        final isLive = coreState == ReiCoreState.listening ||
            coreState == ReiCoreState.speaking;

        final brand = Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 14,
              height: 14,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                border: Border.all(color: palette.primary, width: 1.5),
              ),
              child: Center(
                child: AnimatedOpacity(
                  opacity: isLive ? 1.0 : 0.35,
                  duration: ReiMotion.page,
                  child: Container(
                    width: 4,
                    height: 4,
                    decoration: BoxDecoration(
                      color: palette.primary,
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
              ),
            ),
            const SizedBox(width: ReiSpacing.s8),
            Text('Rei', style: ReiTypography.bodyStrong(palette.primary)),
          ],
        );

        final navRow = Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            for (final page in ReiPage.values)
              _NavLink(
                label: page.label,
                active: page == currentPage,
                shortcutHint: 'Ctrl+${page.tabIndex + 1}',
                onTap: () => onSelectPage(page),
              ),
          ],
        );

        final rightControls = Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (nowPlaying.active) ...[
              ReiNowPlayingCapsule(
                info: nowPlaying,
                onCommand: onPlayerCommand,
                maxTitleWidth: 160,
              ),
              const SizedBox(width: ReiSpacing.s8),
            ],
            _CommandPalettePill(onTap: onOpenCommandPalette),
            const SizedBox(width: ReiSpacing.s6),
            _ThemeTogglePill(
              preference: themePreference,
              onTap: onCycleTheme,
            ),
            const SizedBox(width: ReiSpacing.s6),
            _PrivacyModePill(
              mode: privacyMode,
              compact: compactPrivacy,
              onTap: onOpenPrivacyDialog,
            ),
          ],
        );

        return Container(
          height: ReiSpacing.topBarHeight,
          decoration: BoxDecoration(
            color: palette.canvas,
            border: Border(
              bottom: BorderSide(color: palette.keyline, width: 1),
            ),
          ),
          padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s16),
          child: Row(
            children: [
              brand,
              const SizedBox(width: ReiSpacing.s16),
              Expanded(
                child: Align(
                  alignment:
                      narrowNav ? Alignment.centerLeft : Alignment.center,
                  child: SingleChildScrollView(
                    scrollDirection: Axis.horizontal,
                    child: navRow,
                  ),
                ),
              ),
              const SizedBox(width: ReiSpacing.s12),
              rightControls,
            ],
          ),
        );
      },
    );
  }
}

class _NavLink extends StatefulWidget {
  const _NavLink({
    required this.label,
    required this.active,
    required this.shortcutHint,
    required this.onTap,
  });

  final String label;
  final bool active;
  final String shortcutHint;
  final VoidCallback onTap;

  @override
  State<_NavLink> createState() => _NavLinkState();
}

class _NavLinkState extends State<_NavLink> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final ink = (widget.active || _hovered) ? palette.primary : palette.navInactive;

    return Tooltip(
      message: '${widget.label} (${widget.shortcutHint})',
      child: Semantics(
        selected: widget.active,
        button: true,
        label: widget.label,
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
            behavior: HitTestBehavior.opaque,
            child: ReiFocusRing(
              focused: _focused,
              borderRadius: ReiRadii.link,
              child: Container(
                height: 30,
                padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s10),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Text(
                      widget.label,
                      style: ReiTypography.utilityNav(ink).copyWith(
                        fontWeight:
                            widget.active ? FontWeight.w600 : FontWeight.w400,
                      ),
                    ),
                    const SizedBox(height: 2),
                    AnimatedContainer(
                      duration: ReiMotion.page,
                      curve: ReiMotion.curve,
                      height: 1,
                      width: widget.active ? 18 : 0,
                      color: widget.active ? palette.primary : Colors.transparent,
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _CommandPalettePill extends StatefulWidget {
  const _CommandPalettePill({required this.onTap});
  final VoidCallback onTap;

  @override
  State<_CommandPalettePill> createState() => _CommandPalettePillState();
}

class _CommandPalettePillState extends State<_CommandPalettePill> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Tooltip(
      message: 'Command Palette (Ctrl+K)',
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
            borderRadius: ReiRadii.pill,
            child: AnimatedContainer(
              duration: ReiMotion.fast,
              height: 28,
              padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s10),
              decoration: BoxDecoration(
                color: _hovered ? palette.hoverFill : Colors.transparent,
                borderRadius: BorderRadius.circular(ReiRadii.pill),
                border: Border.all(
                  color: _hovered ? palette.primary : palette.border,
                  width: 1,
                ),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    'Commands',
                    style: ReiTypography.utilityNav(palette.secondary),
                  ),
                  const SizedBox(width: ReiSpacing.s6),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 1),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(ReiRadii.keycap),
                      border: Border.all(color: palette.border, width: 1),
                    ),
                    child: Text(
                      'Ctrl+K',
                      style: ReiTypography.mono(palette.secondary)
                          .copyWith(fontSize: 10),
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

class _ThemeTogglePill extends StatefulWidget {
  const _ThemeTogglePill({
    required this.preference,
    required this.onTap,
  });

  final ReiThemePreference preference;
  final VoidCallback onTap;

  @override
  State<_ThemeTogglePill> createState() => _ThemeTogglePillState();
}

class _ThemeTogglePillState extends State<_ThemeTogglePill> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final icon = switch (widget.preference) {
      ReiThemePreference.dark => Icons.dark_mode_outlined,
      ReiThemePreference.light => Icons.light_mode_outlined,
      ReiThemePreference.system => Icons.brightness_auto_outlined,
    };

    return Tooltip(
      message: 'Theme: ${widget.preference.label} (click to switch)',
      child: Semantics(
        button: true,
        label: 'Theme mode: ${widget.preference.label}',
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
              borderRadius: ReiRadii.pill,
              child: AnimatedContainer(
                duration: ReiMotion.fast,
                height: 28,
                padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s10),
                decoration: BoxDecoration(
                  color: _hovered ? palette.hoverFill : Colors.transparent,
                  borderRadius: BorderRadius.circular(ReiRadii.pill),
                  border: Border.all(
                    color: _hovered ? palette.primary : palette.border,
                    width: 1,
                  ),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(icon, size: 13, color: palette.primary),
                    const SizedBox(width: ReiSpacing.s4),
                    Text(
                      widget.preference.label,
                      style: ReiTypography.utilityNav(palette.primary),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _PrivacyModePill extends StatefulWidget {
  const _PrivacyModePill({
    required this.mode,
    required this.compact,
    required this.onTap,
  });

  final ReiPrivacyMode mode;
  final bool compact;
  final VoidCallback onTap;

  @override
  State<_PrivacyModePill> createState() => _PrivacyModePillState();
}

class _PrivacyModePillState extends State<_PrivacyModePill> {
  bool _hovered = false;
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return Tooltip(
      message: widget.compact
          ? '${widget.mode.label} · Change privacy mode'
          : 'Change privacy mode',
      child: Semantics(
        button: true,
        label: 'Privacy mode: ${widget.mode.label}',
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
              borderRadius: ReiRadii.pill,
              child: AnimatedContainer(
                duration: ReiMotion.fast,
                height: 28,
                padding: const EdgeInsets.symmetric(horizontal: ReiSpacing.s12),
                decoration: BoxDecoration(
                  color: _hovered ? palette.hoverFill : Colors.transparent,
                  borderRadius: BorderRadius.circular(ReiRadii.pill),
                  border: Border.all(
                    color: _hovered ? palette.primary : palette.borderStrong,
                    width: 1,
                  ),
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    ReiSvgIcon(
                      asset: widget.mode.iconAsset,
                      size: 13,
                      color: palette.primary,
                    ),
                    if (!widget.compact) ...[
                      const SizedBox(width: ReiSpacing.s6),
                      Text(
                        widget.mode.label,
                        style: ReiTypography.utilityNav(palette.primary),
                      ),
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
