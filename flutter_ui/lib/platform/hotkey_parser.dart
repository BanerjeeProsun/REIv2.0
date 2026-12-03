import 'package:flutter/services.dart';
import 'package:hotkey_manager/hotkey_manager.dart';

/// Parsed global hotkey descriptor containing a `HotKey` and Win32 virtual-key code.
class ParsedHotkey {
  const ParsedHotkey({
    required this.hotKey,
    required this.virtualKey,
  });

  final HotKey hotKey;
  final int virtualKey;
}

const Map<String, ({LogicalKeyboardKey key, int vk})> _namedKeys = {
  'space': (key: LogicalKeyboardKey.space, vk: 0x20),
  'tab': (key: LogicalKeyboardKey.tab, vk: 0x09),
  'enter': (key: LogicalKeyboardKey.enter, vk: 0x0D),
  'return': (key: LogicalKeyboardKey.enter, vk: 0x0D),
  'escape': (key: LogicalKeyboardKey.escape, vk: 0x1B),
  'esc': (key: LogicalKeyboardKey.escape, vk: 0x1B),
  'backspace': (key: LogicalKeyboardKey.backspace, vk: 0x08),
  'insert': (key: LogicalKeyboardKey.insert, vk: 0x2D),
  'delete': (key: LogicalKeyboardKey.delete, vk: 0x2E),
  'home': (key: LogicalKeyboardKey.home, vk: 0x24),
  'end': (key: LogicalKeyboardKey.end, vk: 0x23),
  'pageup': (key: LogicalKeyboardKey.pageUp, vk: 0x21),
  'pagedown': (key: LogicalKeyboardKey.pageDown, vk: 0x22),
  'up': (key: LogicalKeyboardKey.arrowUp, vk: 0x26),
  'down': (key: LogicalKeyboardKey.arrowDown, vk: 0x28),
  'left': (key: LogicalKeyboardKey.arrowLeft, vk: 0x25),
  'right': (key: LogicalKeyboardKey.arrowRight, vk: 0x27),
  'capslock': (key: LogicalKeyboardKey.capsLock, vk: 0x14),
  'f1': (key: LogicalKeyboardKey.f1, vk: 0x70),
  'f2': (key: LogicalKeyboardKey.f2, vk: 0x71),
  'f3': (key: LogicalKeyboardKey.f3, vk: 0x72),
  'f4': (key: LogicalKeyboardKey.f4, vk: 0x73),
  'f5': (key: LogicalKeyboardKey.f5, vk: 0x74),
  'f6': (key: LogicalKeyboardKey.f6, vk: 0x75),
  'f7': (key: LogicalKeyboardKey.f7, vk: 0x76),
  'f8': (key: LogicalKeyboardKey.f8, vk: 0x77),
  'f9': (key: LogicalKeyboardKey.f9, vk: 0x78),
  'f10': (key: LogicalKeyboardKey.f10, vk: 0x79),
  'f11': (key: LogicalKeyboardKey.f11, vk: 0x7A),
  'f12': (key: LogicalKeyboardKey.f12, vk: 0x7B),
  'a': (key: LogicalKeyboardKey.keyA, vk: 0x41),
  'b': (key: LogicalKeyboardKey.keyB, vk: 0x42),
  'c': (key: LogicalKeyboardKey.keyC, vk: 0x43),
  'd': (key: LogicalKeyboardKey.keyD, vk: 0x44),
  'e': (key: LogicalKeyboardKey.keyE, vk: 0x45),
  'f': (key: LogicalKeyboardKey.keyF, vk: 0x46),
  'g': (key: LogicalKeyboardKey.keyG, vk: 0x47),
  'h': (key: LogicalKeyboardKey.keyH, vk: 0x48),
  'i': (key: LogicalKeyboardKey.keyI, vk: 0x49),
  'j': (key: LogicalKeyboardKey.keyJ, vk: 0x4A),
  'k': (key: LogicalKeyboardKey.keyK, vk: 0x4B),
  'l': (key: LogicalKeyboardKey.keyL, vk: 0x4C),
  'm': (key: LogicalKeyboardKey.keyM, vk: 0x4D),
  'n': (key: LogicalKeyboardKey.keyN, vk: 0x4E),
  'o': (key: LogicalKeyboardKey.keyO, vk: 0x4F),
  'p': (key: LogicalKeyboardKey.keyP, vk: 0x50),
  'q': (key: LogicalKeyboardKey.keyQ, vk: 0x51),
  'r': (key: LogicalKeyboardKey.keyR, vk: 0x52),
  's': (key: LogicalKeyboardKey.keyS, vk: 0x53),
  't': (key: LogicalKeyboardKey.keyT, vk: 0x54),
  'u': (key: LogicalKeyboardKey.keyU, vk: 0x55),
  'v': (key: LogicalKeyboardKey.keyV, vk: 0x56),
  'w': (key: LogicalKeyboardKey.keyW, vk: 0x57),
  'x': (key: LogicalKeyboardKey.keyX, vk: 0x58),
  'y': (key: LogicalKeyboardKey.keyY, vk: 0x59),
  'z': (key: LogicalKeyboardKey.keyZ, vk: 0x5A),
  '0': (key: LogicalKeyboardKey.digit0, vk: 0x30),
  '1': (key: LogicalKeyboardKey.digit1, vk: 0x31),
  '2': (key: LogicalKeyboardKey.digit2, vk: 0x32),
  '3': (key: LogicalKeyboardKey.digit3, vk: 0x33),
  '4': (key: LogicalKeyboardKey.digit4, vk: 0x34),
  '5': (key: LogicalKeyboardKey.digit5, vk: 0x35),
  '6': (key: LogicalKeyboardKey.digit6, vk: 0x36),
  '7': (key: LogicalKeyboardKey.digit7, vk: 0x37),
  '8': (key: LogicalKeyboardKey.digit8, vk: 0x38),
  '9': (key: LogicalKeyboardKey.digit9, vk: 0x39),
};

/// Parses a human-readable hotkey spec like `"Ctrl+Space"` or `"Alt+Shift+R"`.
///
/// Throws [ArgumentError] if the expression is empty or has no primary key.
ParsedHotkey parseHotkeySpec(String spec) {
  final parts = spec
      .split('+')
      .map((p) => p.trim().toLowerCase())
      .where((p) => p.isNotEmpty)
      .toList();
  if (parts.isEmpty) {
    throw ArgumentError.value(spec, 'spec', 'Hotkey string cannot be empty.');
  }

  final modifiers = <HotKeyModifier>[];
  ({LogicalKeyboardKey key, int vk})? primary;

  for (final token in parts) {
    switch (token) {
      case 'ctrl':
      case 'control':
        if (!modifiers.contains(HotKeyModifier.control)) {
          modifiers.add(HotKeyModifier.control);
        }
      case 'alt':
      case 'option':
        if (!modifiers.contains(HotKeyModifier.alt)) {
          modifiers.add(HotKeyModifier.alt);
        }
      case 'shift':
        if (!modifiers.contains(HotKeyModifier.shift)) {
          modifiers.add(HotKeyModifier.shift);
        }
      case 'win':
      case 'meta':
      case 'super':
      case 'cmd':
        if (!modifiers.contains(HotKeyModifier.meta)) {
          modifiers.add(HotKeyModifier.meta);
        }
      default:
        final found = _namedKeys[token];
        if (found == null) {
          throw ArgumentError.value(spec, 'spec', 'Unsupported hotkey token: $token');
        }
        primary = found;
    }
  }

  if (primary == null) {
    throw ArgumentError.value(spec, 'spec', 'Hotkey must include a non-modifier key.');
  }

  return ParsedHotkey(
    hotKey: HotKey(
      key: primary.key,
      modifiers: modifiers.isEmpty ? null : modifiers,
      scope: HotKeyScope.system,
    ),
    virtualKey: primary.vk,
  );
}
