import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Persisted theme preference matching `design/tokens.json`.
enum ReiThemePreference {
  dark('dark', 'Dark', ThemeMode.dark),
  light('light', 'Light', ThemeMode.light),
  system('system', 'System', ThemeMode.system);

  const ReiThemePreference(this.wireValue, this.label, this.themeMode);

  final String wireValue;
  final String label;
  final ThemeMode themeMode;

  static ReiThemePreference fromWire(String? raw) {
    return switch (raw) {
      'light' => ReiThemePreference.light,
      'system' => ReiThemePreference.system,
      _ => ReiThemePreference.dark,
    };
  }
}

/// Manages active [ThemeMode] and persists `"rei.theme_mode"` in [SharedPreferences].
class ThemeController extends ChangeNotifier {
  ThemeController({
    SharedPreferences? prefs,
    ReiThemePreference initial = ReiThemePreference.dark,
  }) : _preference = initial {
    _prefs = prefs;
  }

  static const String storageKey = 'rei.theme_mode';

  late final SharedPreferences? _prefs;
  ReiThemePreference _preference;

  ReiThemePreference get preference => _preference;
  ThemeMode get themeMode => _preference.themeMode;

  static Future<ThemeController> load([SharedPreferences? existing]) async {
    final prefs = existing ?? await SharedPreferences.getInstance();
    final saved = prefs.getString(storageKey);
    return ThemeController(
      prefs: prefs,
      initial: ReiThemePreference.fromWire(saved),
    );
  }

  Future<void> setPreference(
    ReiThemePreference next, {
    void Function(String wireValue)? onSyncToCore,
  }) async {
    if (_preference == next) return;
    _preference = next;
    notifyListeners();
    await _prefs?.setString(storageKey, next.wireValue);
    onSyncToCore?.call(next.wireValue);
  }

  /// Quick toggle cycling Dark -> Light -> System -> Dark.
  Future<void> cycle({void Function(String wireValue)? onSyncToCore}) async {
    final next = switch (_preference) {
      ReiThemePreference.dark => ReiThemePreference.light,
      ReiThemePreference.light => ReiThemePreference.system,
      ReiThemePreference.system => ReiThemePreference.dark,
    };
    await setPreference(next, onSyncToCore: onSyncToCore);
  }

  /// Apply authoritative snapshot from core only if user has no local override or when core changed.
  Future<void> applyCoreSnapshot(String? wireValue) async {
    if (wireValue == null) return;
    final incoming = ReiThemePreference.fromWire(wireValue);
    if (incoming == _preference) return;
    _preference = incoming;
    notifyListeners();
    await _prefs?.setString(storageKey, incoming.wireValue);
  }
}
