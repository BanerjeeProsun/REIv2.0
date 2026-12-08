import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/scheduler.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';

typedef ReiOrbShaderLoader = Future<ui.FragmentProgram> Function();

/// Clean `ReiOrb` interface rendering Rei's monochrome "aurora blob" voice orb
/// with a faint accent-blue edge via `FragmentProgram` GLSL shader, automatic
/// `CustomPainter` fallback, 60fps audio smoothing, and reduce-motion support.
class ReiOrb extends StatefulWidget {
  /// Global test override so golden/widget tests can exercise the deterministic
  /// `CustomPainter` path if headless shader rasterization is unavailable.
  static bool debugForceFallbackPainter = false;

  const ReiOrb({
    super.key,
    required this.state,
    this.size = 140,
    this.micRms = 0.0,
    this.ttsRms = 0.0,
    this.reduceMotion = false,
    this.onTap,
    this.forceFallbackPainter = false,
    this.shaderLoader,
  });

  final ReiCoreState state;
  final double size;
  final double micRms;
  final double ttsRms;
  final bool reduceMotion;
  final VoidCallback? onTap;
  final bool forceFallbackPainter;
  final ReiOrbShaderLoader? shaderLoader;

  @override
  State<ReiOrb> createState() => _ReiOrbState();
}

class _OrbMotion extends ChangeNotifier {
  double time = 0;
  double energy = 0;
  void update(double elapsed, double level) {
    time = elapsed;
    energy = level;
    notifyListeners();
  }
}

class _ReiOrbState extends State<ReiOrb> with SingleTickerProviderStateMixin {
  static Future<ui.FragmentProgram>? _cachedProgram;

  late final Ticker _ticker;
  ui.FragmentShader? _shader;
  final _motion = _OrbMotion();
  bool _shaderFailed = false;
  double _elapsedSeconds = 0.0;
  Duration _lastTick = Duration.zero;
  double _smoothedEnergy = 0.0;

  @override
  void initState() {
    super.initState();
    _ticker = createTicker(_onTick);
    if (!widget.reduceMotion) {
      _ticker.start();
    }
    _initShader();
  }

  @override
  void didUpdateWidget(covariant ReiOrb oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.reduceMotion != oldWidget.reduceMotion) {
      if (widget.reduceMotion) {
        _ticker.stop();
        _smoothedEnergy = _targetEnergy();
      } else if (!_ticker.isActive) {
        _lastTick = Duration.zero;
        _ticker.start();
      }
    }
    if (widget.forceFallbackPainter != oldWidget.forceFallbackPainter) {
      _initShader();
    }
  }

  Future<void> _initShader() async {
    if (widget.forceFallbackPainter || ReiOrb.debugForceFallbackPainter) {
      if (!mounted) return;
      setState(() {
        _shader?.dispose();
        _shader = null;
        _shaderFailed = true;
      });
      return;
    }
    try {
      final loader =
          widget.shaderLoader ??
          () => _cachedProgram ??= ui.FragmentProgram.fromAsset(
            'shaders/rei_orb.frag',
          );
      final program = await loader();
      if (!mounted) return;
      if (!mounted) return;
      setState(() {
        _shader?.dispose();
        _shader = program.fragmentShader();
        _shaderFailed = false;
      });
    } catch (_) {
      if (!mounted) return;
      if (!mounted) return;
      setState(() {
        _shader?.dispose();
        _shader = null;
        _shaderFailed = true;
      });
    }
  }

  double _targetEnergy() {
    return switch (widget.state) {
      ReiCoreState.listening => math.max(widget.micRms, 0.14),
      ReiCoreState.speaking => math.max(widget.ttsRms, 0.22),
      ReiCoreState.thinking => 0.32,
      ReiCoreState.locked => 0.04,
      ReiCoreState.idle => 0.08,
    };
  }

  void _onTick(Duration elapsed) {
    final dt = _lastTick == Duration.zero
        ? (1.0 / 60.0)
        : ((elapsed - _lastTick).inMicroseconds / 1e6).clamp(0.001, 0.05);
    _lastTick = elapsed;

    _elapsedSeconds += dt;
    final target = _targetEnergy();
    // Fast attack, gentle release between 30Hz bridge frames to hold smooth 60fps.
    final alpha = target > _smoothedEnergy
        ? (1.0 - math.exp(-dt * 18.0))
        : (1.0 - math.exp(-dt * 7.5));
    _smoothedEnergy += (target - _smoothedEnergy) * alpha;
    _motion.update(_elapsedSeconds, _smoothedEnergy);
  }

  @override
  void dispose() {
    _ticker.dispose();
    _shader?.dispose();
    _motion.dispose();
    super.dispose();
  }

  double get _stateIndex => switch (widget.state) {
    ReiCoreState.idle => 0.0,
    ReiCoreState.listening => 1.0,
    ReiCoreState.thinking => 2.0,
    ReiCoreState.speaking => 3.0,
    ReiCoreState.locked => 4.0,
  };

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final interruptible = widget.state.isInterruptible && widget.onTap != null;
    if (widget.reduceMotion) _motion.energy = _targetEnergy();

    Widget orbPaint = SizedBox(
      width: widget.size,
      height: widget.size,
      child: RepaintBoundary(
        child: CustomPaint(
          painter: (!_shaderFailed && _shader != null)
              ? _ReiOrbShaderPainter(
                  shader: _shader!,
                  motion: _motion,
                  stateIndex: _stateIndex,
                  reduceMotion: widget.reduceMotion,
                  inkColor: palette.primary,
                  bgColor: palette.canvas,
                  accentColor: palette.tertiary,
                )
              : _ReiOrbFallbackPainter(
                  motion: _motion,
                  state: widget.state,
                  reduceMotion: widget.reduceMotion,
                  inkColor: palette.primary,
                  bgColor: palette.canvas,
                  accentColor: palette.tertiary,
                ),
        ),
      ),
    );

    if (interruptible) {
      orbPaint = Tooltip(
        message: 'Stop · Esc',
        child: MouseRegion(
          cursor: SystemMouseCursors.click,
          child: GestureDetector(
            onTap: widget.onTap,
            behavior: HitTestBehavior.opaque,
            child: orbPaint,
          ),
        ),
      );
    }

    return Semantics(
      label: 'Rei voice orb (${widget.state.wireValue})',
      button: interruptible,
      onTap: interruptible ? widget.onTap : null,
      child: orbPaint,
    );
  }
}

class _ReiOrbShaderPainter extends CustomPainter {
  const _ReiOrbShaderPainter({
    required this.shader,
    required this.motion,
    required this.stateIndex,
    required this.reduceMotion,
    required this.inkColor,
    required this.bgColor,
    required this.accentColor,
  }) : super(repaint: motion);

  final ui.FragmentShader shader;
  final _OrbMotion motion;
  double get time => motion.time;
  double get energy => motion.energy;
  final double stateIndex;
  final bool reduceMotion;
  final Color inkColor;
  final Color bgColor;
  final Color accentColor;

  @override
  void paint(Canvas canvas, Size size) {
    shader
      ..setFloat(0, size.width)
      ..setFloat(1, size.height)
      ..setFloat(2, time)
      ..setFloat(3, energy)
      ..setFloat(4, stateIndex)
      ..setFloat(5, reduceMotion ? 1.0 : 0.0)
      ..setFloat(6, inkColor.r)
      ..setFloat(7, inkColor.g)
      ..setFloat(8, inkColor.b)
      ..setFloat(9, inkColor.a)
      ..setFloat(10, bgColor.r)
      ..setFloat(11, bgColor.g)
      ..setFloat(12, bgColor.b)
      ..setFloat(13, bgColor.a)
      ..setFloat(14, accentColor.r)
      ..setFloat(15, accentColor.g)
      ..setFloat(16, accentColor.b)
      ..setFloat(17, accentColor.a);

    final paint = Paint()..shader = shader;
    canvas.drawRect(Offset.zero & size, paint);
  }

  @override
  bool shouldRepaint(covariant _ReiOrbShaderPainter oldDelegate) {
    return reduceMotion ||
        oldDelegate.motion != motion ||
        oldDelegate.stateIndex != stateIndex ||
        oldDelegate.reduceMotion != reduceMotion ||
        oldDelegate.inkColor != inkColor ||
        oldDelegate.bgColor != bgColor ||
        oldDelegate.accentColor != accentColor;
  }
}

/// Deterministic `CustomPainter` fallback used if the GLSL shader fails to load
/// or in software/headless widget tests. Preserves the monochrome aurora blob
/// with faint accent-blue edge.
class _ReiOrbFallbackPainter extends CustomPainter {
  const _ReiOrbFallbackPainter({
    required this.motion,
    required this.state,
    required this.reduceMotion,
    required this.inkColor,
    required this.bgColor,
    required this.accentColor,
  }) : super(repaint: motion);

  final _OrbMotion motion;
  double get time => motion.time;
  double get energy => motion.energy;
  final ReiCoreState state;
  final bool reduceMotion;
  final Color inkColor;
  final Color bgColor;
  final Color accentColor;

  @override
  void paint(Canvas canvas, Size size) {
    final center = size.center(Offset.zero);
    final minDim = math.min(size.width, size.height);
    final motion = reduceMotion ? 0.0 : 1.0;
    final breath = math.sin(time * 1.745) * 0.03 * motion;
    final baseR = minDim * (0.28 + breath + energy * 0.08);
    final isLocked = state == ReiCoreState.locked;

    // Outer monochrome aurora bloom with faint accent edge
    final rimTint = Color.lerp(inkColor, accentColor, 0.28)!;
    final outerPaint = Paint()
      ..shader = ui.Gradient.radial(center, baseR * 1.55, [
        rimTint.withValues(
          alpha: (0.14 + energy * 0.22) * (isLocked ? 0.3 : 1.0),
        ),
        rimTint.withValues(alpha: 0.0),
      ]);
    canvas.drawCircle(center, baseR * 1.55, outerPaint);

    // Organic deformed aurora path
    final blobPath = Path();
    const steps = 48;
    for (int i = 0; i <= steps; i++) {
      final theta = (i / steps) * math.pi * 2;
      final wave =
          math.sin(theta * 3 + time * 1.4 * motion) * 0.035 +
          math.cos(theta * 2 - time * 0.9 * motion) * 0.025;
      final r = baseR * (1.0 + wave * (0.4 + energy) * (isLocked ? 0.15 : 1.0));
      final pt = Offset(
        center.dx + math.cos(theta) * r,
        center.dy + math.sin(theta) * r,
      );
      if (i == 0) {
        blobPath.moveTo(pt.dx, pt.dy);
      } else {
        blobPath.lineTo(pt.dx, pt.dy);
      }
    }
    blobPath.close();

    // Core canvas fill + subtle inner aurora gradient
    canvas.drawPath(blobPath, Paint()..color = bgColor);
    canvas.drawPath(
      blobPath,
      Paint()
        ..shader = ui.Gradient.radial(
          center + Offset(-baseR * 0.18, -baseR * 0.18),
          baseR * 1.1,
          [
            inkColor.withValues(
              alpha: (0.16 + energy * 0.18) * (isLocked ? 0.35 : 1.0),
            ),
            bgColor.withValues(alpha: 0.0),
          ],
        ),
    );

    canvas.save();
    canvas.clipPath(blobPath);
    canvas.translate(center.dx, center.dy);
    canvas.rotate(-0.36);
    for (int strand = -12; strand <= 12; strand++) {
      final path = Path();
      for (int sample = 0; sample <= 60; sample++) {
        final x = sample / 30 - 1;
        final depth = math.sqrt(math.max(0, 1 - x * x));
        final y =
            (0.30 * math.sin(3.5 * x + time * 0.3) + strand * 0.028) * depth;
        if (sample == 0) {
          path.moveTo(x * baseR, y * baseR);
        } else {
          path.lineTo(x * baseR, y * baseR);
        }
      }
      canvas.drawPath(
        path,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = strand == 0 ? 1.55 : 0.8
          ..color = rimTint.withValues(
            alpha: strand == 0 ? .88 : .28 * (1 - strand.abs() / 13),
          ),
      );
    }
    canvas.restore();

    // Crisp hairline rim with faint accent-blue tint
    canvas.drawPath(
      blobPath,
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2.0
        ..color = rimTint.withValues(
          alpha: isLocked
              ? 0.35
              : state == ReiCoreState.idle
              ? 0.65
              : 0.92,
        ),
    );

    // Listening ripples
    if ((state == ReiCoreState.listening || state == ReiCoreState.speaking) && !reduceMotion) {
      for (int i = 0; i < 2; i++) {
        final phase = ((time * 0.45) + i * 0.5) % 1.0;
        final rippleR = state == ReiCoreState.listening
            ? baseR * (1.06 - phase * .24)
            : baseR * (.56 + phase * (.52 + energy * .18));
        canvas.drawCircle(
          center,
          rippleR,
          Paint()
            ..style = PaintingStyle.stroke
            ..strokeWidth = 1.0
            ..color = inkColor.withValues(alpha: (1.0 - phase) * 0.32),
        );
      }
    }

    // Thinking orbiting swirl arc
    if (state == ReiCoreState.thinking) {
      final orbitR = baseR * 1.18;
      final startAngle = reduceMotion ? -math.pi / 4 : (time * 3.2);
      canvas.drawArc(
        Rect.fromCircle(center: center, radius: orbitR),
        startAngle,
        math.pi * 0.65,
        false,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2.0
          ..strokeCap = StrokeCap.round
          ..color = Color.lerp(inkColor, accentColor, 0.35)!,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _ReiOrbFallbackPainter oldDelegate) {
    return reduceMotion ||
        oldDelegate.motion != motion ||
        oldDelegate.state != state ||
        oldDelegate.reduceMotion != reduceMotion ||
        oldDelegate.inkColor != inkColor ||
        oldDelegate.bgColor != bgColor ||
        oldDelegate.accentColor != accentColor;
  }
}
