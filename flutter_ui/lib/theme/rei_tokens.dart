import 'package:flutter/material.dart';

/// Dual-theme color palette frozen in `design/tokens.json` and `docs/design-dark.md`.
///
/// Elevation rule: flat hairline geometry, zero drop shadows in both themes.
@immutable
class ReiPalette extends ThemeExtension<ReiPalette> {
  const ReiPalette({
    required this.neutral,
    required this.canvas,
    required this.subdued,
    required this.surface,
    required this.surfaceAlt,
    required this.surfaceHover,
    required this.primary,
    required this.onSurface,
    required this.secondary,
    required this.tertiary,
    required this.focus,
    required this.border,
    required this.borderStrong,
    required this.keyline,
    required this.error,
    required this.buttonPrimaryFill,
    required this.buttonPrimaryText,
    required this.buttonSecondaryText,
    required this.buttonSecondaryBorder,
    required this.capsule,
    required this.capsuleHover,
    required this.fieldFill,
    required this.fieldFillHover,
    required this.hoverFill,
    required this.scrim,
    required this.navInactive,
  });

  final Color neutral;
  final Color canvas;
  final Color subdued;
  final Color surface;
  final Color surfaceAlt;
  final Color surfaceHover;
  final Color primary;
  final Color onSurface;
  final Color secondary;
  final Color tertiary;
  final Color focus;
  final Color border;
  final Color borderStrong;
  final Color keyline;
  final Color error;
  final Color buttonPrimaryFill;
  final Color buttonPrimaryText;
  final Color buttonSecondaryText;
  final Color buttonSecondaryBorder;
  final Color capsule;
  final Color capsuleHover;
  final Color fieldFill;
  final Color fieldFillHover;
  final Color hoverFill;
  final Color scrim;
  final Color navInactive;

  static const ReiPalette dark = ReiPalette(
    neutral: Color(0xFF000000),
    canvas: Color(0xFF000000),
    subdued: Color(0xFF0E0E0E),
    surface: Color(0xFF1D1D1F),
    surfaceAlt: Color(0xFF1D1D1F),
    surfaceHover: Color(0xFF1F1F22),
    primary: Color(0xFFF5F5F7),
    onSurface: Color(0xFFF5F5F7),
    secondary: Color(0xFF86868B),
    tertiary: Color(0xFF2997FF),
    focus: Color(0xFF0071E3),
    border: Color(0xFF333336),
    borderStrong: Color(0xFF6E6E73),
    keyline: Color(0xFF282828),
    error: Color(0xFFFF453A),
    buttonPrimaryFill: Color(0xFFF5F5F7),
    buttonPrimaryText: Color(0xFF1D1D1F),
    buttonSecondaryText: Color(0xFFF5F5F7),
    buttonSecondaryBorder: Color(0xFF6E6E73),
    capsule: Color.fromRGBO(66, 66, 69, 0.72),
    capsuleHover: Color.fromRGBO(86, 86, 90, 0.80),
    fieldFill: Color.fromRGBO(255, 255, 255, 0.04),
    fieldFillHover: Color.fromRGBO(255, 255, 255, 0.07),
    hoverFill: Color.fromRGBO(255, 255, 255, 0.06),
    scrim: Color.fromRGBO(0, 0, 0, 0.72),
    navInactive: Color.fromRGBO(255, 255, 255, 0.80),
  );

  static const ReiPalette light = ReiPalette(
    neutral: Color(0xFFFFFFFF),
    canvas: Color(0xFFFFFFFF),
    subdued: Color(0xFFF5F5F5),
    surface: Color(0xFFFFFFFF),
    surfaceAlt: Color(0xFFF5F5F7),
    surfaceHover: Color(0xFFF2F2F4),
    primary: Color(0xFF1D1D1F),
    onSurface: Color(0xFF1D1D1F),
    secondary: Color(0xFF636366),
    tertiary: Color(0xFF0066CC),
    focus: Color(0xFF0071E3),
    border: Color(0xFFD2D2D7),
    borderStrong: Color(0xFF8E8E93),
    keyline: Color(0xFFBABABA),
    error: Color(0xFFD70015),
    buttonPrimaryFill: Color(0xFF000000),
    buttonPrimaryText: Color(0xFFFFFFFF),
    buttonSecondaryText: Color(0xFF1D1D1F),
    buttonSecondaryBorder: Color(0xFF8E8E93),
    capsule: Color.fromRGBO(232, 232, 237, 0.85),
    capsuleHover: Color.fromRGBO(218, 218, 224, 0.92),
    fieldFill: Color.fromRGBO(0, 0, 0, 0.04),
    fieldFillHover: Color.fromRGBO(0, 0, 0, 0.07),
    hoverFill: Color.fromRGBO(0, 0, 0, 0.05),
    scrim: Color.fromRGBO(0, 0, 0, 0.48),
    navInactive: Color.fromRGBO(29, 29, 31, 0.80),
  );

  static ReiPalette of(BuildContext context) {
    final ext = Theme.of(context).extension<ReiPalette>();
    if (ext != null) return ext;
    return Theme.of(context).brightness == Brightness.dark ? dark : light;
  }

  @override
  ReiPalette copyWith({
    Color? neutral,
    Color? canvas,
    Color? subdued,
    Color? surface,
    Color? surfaceAlt,
    Color? surfaceHover,
    Color? primary,
    Color? onSurface,
    Color? secondary,
    Color? tertiary,
    Color? focus,
    Color? border,
    Color? borderStrong,
    Color? keyline,
    Color? error,
    Color? buttonPrimaryFill,
    Color? buttonPrimaryText,
    Color? buttonSecondaryText,
    Color? buttonSecondaryBorder,
    Color? capsule,
    Color? capsuleHover,
    Color? fieldFill,
    Color? fieldFillHover,
    Color? hoverFill,
    Color? scrim,
    Color? navInactive,
  }) {
    return ReiPalette(
      neutral: neutral ?? this.neutral,
      canvas: canvas ?? this.canvas,
      subdued: subdued ?? this.subdued,
      surface: surface ?? this.surface,
      surfaceAlt: surfaceAlt ?? this.surfaceAlt,
      surfaceHover: surfaceHover ?? this.surfaceHover,
      primary: primary ?? this.primary,
      onSurface: onSurface ?? this.onSurface,
      secondary: secondary ?? this.secondary,
      tertiary: tertiary ?? this.tertiary,
      focus: focus ?? this.focus,
      border: border ?? this.border,
      borderStrong: borderStrong ?? this.borderStrong,
      keyline: keyline ?? this.keyline,
      error: error ?? this.error,
      buttonPrimaryFill: buttonPrimaryFill ?? this.buttonPrimaryFill,
      buttonPrimaryText: buttonPrimaryText ?? this.buttonPrimaryText,
      buttonSecondaryText: buttonSecondaryText ?? this.buttonSecondaryText,
      buttonSecondaryBorder: buttonSecondaryBorder ?? this.buttonSecondaryBorder,
      capsule: capsule ?? this.capsule,
      capsuleHover: capsuleHover ?? this.capsuleHover,
      fieldFill: fieldFill ?? this.fieldFill,
      fieldFillHover: fieldFillHover ?? this.fieldFillHover,
      hoverFill: hoverFill ?? this.hoverFill,
      scrim: scrim ?? this.scrim,
      navInactive: navInactive ?? this.navInactive,
    );
  }

  @override
  ReiPalette lerp(ThemeExtension<ReiPalette>? other, double t) {
    if (other is! ReiPalette) return this;
    return ReiPalette(
      neutral: Color.lerp(neutral, other.neutral, t) ?? neutral,
      canvas: Color.lerp(canvas, other.canvas, t) ?? canvas,
      subdued: Color.lerp(subdued, other.subdued, t) ?? subdued,
      surface: Color.lerp(surface, other.surface, t) ?? surface,
      surfaceAlt: Color.lerp(surfaceAlt, other.surfaceAlt, t) ?? surfaceAlt,
      surfaceHover: Color.lerp(surfaceHover, other.surfaceHover, t) ?? surfaceHover,
      primary: Color.lerp(primary, other.primary, t) ?? primary,
      onSurface: Color.lerp(onSurface, other.onSurface, t) ?? onSurface,
      secondary: Color.lerp(secondary, other.secondary, t) ?? secondary,
      tertiary: Color.lerp(tertiary, other.tertiary, t) ?? tertiary,
      focus: Color.lerp(focus, other.focus, t) ?? focus,
      border: Color.lerp(border, other.border, t) ?? border,
      borderStrong: Color.lerp(borderStrong, other.borderStrong, t) ?? borderStrong,
      keyline: Color.lerp(keyline, other.keyline, t) ?? keyline,
      error: Color.lerp(error, other.error, t) ?? error,
      buttonPrimaryFill: Color.lerp(buttonPrimaryFill, other.buttonPrimaryFill, t) ?? buttonPrimaryFill,
      buttonPrimaryText: Color.lerp(buttonPrimaryText, other.buttonPrimaryText, t) ?? buttonPrimaryText,
      buttonSecondaryText: Color.lerp(buttonSecondaryText, other.buttonSecondaryText, t) ?? buttonSecondaryText,
      buttonSecondaryBorder: Color.lerp(buttonSecondaryBorder, other.buttonSecondaryBorder, t) ?? buttonSecondaryBorder,
      capsule: Color.lerp(capsule, other.capsule, t) ?? capsule,
      capsuleHover: Color.lerp(capsuleHover, other.capsuleHover, t) ?? capsuleHover,
      fieldFill: Color.lerp(fieldFill, other.fieldFill, t) ?? fieldFill,
      fieldFillHover: Color.lerp(fieldFillHover, other.fieldFillHover, t) ?? fieldFillHover,
      hoverFill: Color.lerp(hoverFill, other.hoverFill, t) ?? hoverFill,
      scrim: Color.lerp(scrim, other.scrim, t) ?? scrim,
      navInactive: Color.lerp(navInactive, other.navInactive, t) ?? navInactive,
    );
  }
}

abstract final class ReiSpacing {
  static const double s4 = 4;
  static const double s6 = 6;
  static const double s7 = 7;
  static const double s8 = 8;
  static const double s10 = 10;
  static const double s12 = 12;
  static const double s14 = 14;
  static const double s16 = 16;
  static const double s20 = 20;
  static const double s24 = 24;
  static const double s28 = 28;
  static const double s32 = 32;
  static const double s48 = 48;

  static const double sectionGap = 24;
  static const double elementGap = 4;
  static const double cardPadding = 24;
  static const double topBarHeight = 44;
  static const double pageMarginX = 48;
  static const double pageMarginTop = 48;
  static const double pageMaxWidth = 980;
  static const double chatMaxWidth = 760;
  static const double windowDefaultWidth = 1180;
  static const double windowDefaultHeight = 780;
  static const double windowMinWidth = 880;
  static const double windowMinHeight = 600;
}

abstract final class ReiRadii {
  static const double card = 28;
  static const double nav = 20;
  static const double link = 10;
  static const double iconTile = 12;
  static const double notice = 14;
  static const double compact = 36;
  static const double keycap = 6;
  static const double pill = 9999;
}

abstract final class ReiMotion {
  static const Duration fast = Duration(milliseconds: 120);
  static const Duration page = Duration(milliseconds: 150);
  static const Duration exit = Duration(milliseconds: 90);
  static const Curve curve = Curves.easeOutCubic;
}

abstract final class ReiTypography {
  static const String displayFont = 'Segoe UI Variable Display';
  static const String textFont = 'Segoe UI Variable Text';
  static const String monoFont = 'Cascadia Mono';
  static const List<String> sansFallback = ['Inter'];
  static const List<String> monoFallback = ['JetBrains Mono', 'Consolas'];

  static TextStyle _t(
    double size,
    FontWeight weight,
    double tracking,
    double lineHeight, {
    bool display = false,
    Color? color,
  }) {
    return TextStyle(
      fontFamily: display ? displayFont : textFont,
      fontFamilyFallback: sansFallback,
      fontSize: size,
      fontWeight: weight,
      letterSpacing: tracking,
      height: lineHeight,
      color: color,
    );
  }

  static TextStyle utilityNav([Color? c]) => _t(12, FontWeight.w400, -0.12, 1.33, color: c);
  static TextStyle caption([Color? c]) => _t(12, FontWeight.w600, -0.12, 1.33, color: c);
  static TextStyle body([Color? c]) => _t(14, FontWeight.w400, -0.224, 1.29, color: c);
  static TextStyle bodyStrong([Color? c]) => _t(14, FontWeight.w600, -0.224, 1.29, color: c);
  static TextStyle sectionNav([Color? c]) => _t(17, FontWeight.w500, -0.374, 1.47, color: c);
  static TextStyle reading([Color? c]) => _t(17, FontWeight.w400, -0.374, 1.47, color: c);
  static TextStyle productLabel([Color? c]) => _t(19, FontWeight.w600, 0.228, 1.21, display: true, color: c);
  static TextStyle featureStat([Color? c]) => _t(28, FontWeight.w600, 0.196, 1.00, display: true, color: c);
  static TextStyle heroName([Color? c]) => _t(32, FontWeight.w600, 0.128, 1.13, display: true, color: c);
  static TextStyle headline([Color? c]) => _t(48, FontWeight.w600, -0.24, 1.08, display: true, color: c);
  static TextStyle display([Color? c]) => _t(56, FontWeight.w600, -0.84, 1.07, display: true, color: c);
  static TextStyle displayLg([Color? c]) => _t(80, FontWeight.w600, -1.20, 1.05, display: true, color: c);

  static TextStyle mono([Color? c]) => TextStyle(
        fontFamily: monoFont,
        fontFamilyFallback: monoFallback,
        fontSize: 12,
        fontWeight: FontWeight.w400,
        letterSpacing: 0.0,
        height: 1.33,
        color: c,
      );
}

ThemeData buildReiTheme(ReiPalette palette, Brightness brightness) {
  final colorScheme = ColorScheme(
    brightness: brightness,
    primary: palette.focus,
    onPrimary: Colors.white,
    secondary: palette.tertiary,
    onSecondary: Colors.white,
    error: palette.error,
    onError: Colors.white,
    surface: palette.surface,
    onSurface: palette.onSurface,
    onSurfaceVariant: palette.secondary,
    outline: palette.border,
  );

  return ThemeData(
    useMaterial3: true,
    brightness: brightness,
    fontFamily: ReiTypography.textFont,
    fontFamilyFallback: ReiTypography.sansFallback,
    scaffoldBackgroundColor: palette.canvas,
    canvasColor: palette.canvas,
    splashFactory: NoSplash.splashFactory,
    highlightColor: Colors.transparent,
    hoverColor: palette.hoverFill,
    focusColor: palette.focus.withValues(alpha: 0.22),
    colorScheme: colorScheme,
    dividerTheme: DividerThemeData(
      color: palette.keyline,
      thickness: 1,
      space: 1,
    ),
    cardTheme: CardThemeData(
      color: palette.surface,
      elevation: 0,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(ReiRadii.card),
        side: BorderSide(color: palette.border, width: 1),
      ),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: palette.surface,
      elevation: 0,
      barrierColor: palette.scrim,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(ReiRadii.card),
        side: BorderSide(color: palette.border, width: 1),
      ),
    ),
    textSelectionTheme: TextSelectionThemeData(
      cursorColor: palette.primary,
      selectionColor: palette.focus.withValues(alpha: 0.55),
      selectionHandleColor: palette.focus,
    ),
    extensions: [palette],
  );
}
