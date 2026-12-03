import 'dart:ffi';
import 'dart:io';

import 'package:ffi/ffi.dart';
import 'package:win32/win32.dart';

/// Manages Rei's opt-in HKCU Run registry entry for start-at-logon.
class WindowsAutoStartRegistry {
  WindowsAutoStartRegistry({
    this.valueName = 'Rei',
    String? executablePath,
  }) : executablePath = executablePath ?? Platform.resolvedExecutable;

  static const String runSubKey =
      r'Software\Microsoft\Windows\CurrentVersion\Run';

  final String valueName;
  final String executablePath;

  String get commandValue => '"$executablePath"';

  bool isEnabled() {
    if (!Platform.isWindows) return false;
    final subKeyPtr = runSubKey.toNativeUtf16();
    final valuePtr = valueName.toNativeUtf16();
    final hKeyPtr = calloc<Pointer>();
    try {
      final openErr = RegOpenKeyEx(
        HKEY_CURRENT_USER,
        PCWSTR(subKeyPtr),
        0,
        KEY_READ,
        hKeyPtr,
      );
      if (openErr != ERROR_SUCCESS) {
        return false;
      }
      final hKey = HKEY(hKeyPtr.value);
      try {
        final cbData = calloc<Uint32>();
        try {
          final queryErr = RegQueryValueEx(
            hKey,
            PCWSTR(valuePtr),
            nullptr,
            nullptr,
            cbData,
          );
          return queryErr == ERROR_SUCCESS && cbData.value > 0;
        } finally {
          calloc.free(cbData);
        }
      } finally {
        RegCloseKey(hKey);
      }
    } finally {
      calloc.free(hKeyPtr);
      calloc.free(valuePtr);
      calloc.free(subKeyPtr);
    }
  }

  void setEnabled(bool enabled) {
    if (!Platform.isWindows) return;
    final subKeyPtr = runSubKey.toNativeUtf16();
    final valuePtr = valueName.toNativeUtf16();
    final hKeyPtr = calloc<Pointer>();
    try {
      final openErr = RegOpenKeyEx(
        HKEY_CURRENT_USER,
        PCWSTR(subKeyPtr),
        0,
        KEY_SET_VALUE,
        hKeyPtr,
      );
      if (openErr != ERROR_SUCCESS) {
        throw WindowsException(openErr.toHRESULT());
      }
      final hKey = HKEY(hKeyPtr.value);
      try {
        if (enabled) {
          final cmd = commandValue;
          final dataPtr = cmd.toNativeUtf16();
          try {
            final byteLen = (cmd.length + 1) * 2;
            final setErr = RegSetValueEx(
              hKey,
              PCWSTR(valuePtr),
              REG_SZ,
              dataPtr.cast<Uint8>(),
              byteLen,
            );
            if (setErr != ERROR_SUCCESS) {
              throw WindowsException(setErr.toHRESULT());
            }
          } finally {
            calloc.free(dataPtr);
          }
        } else {
          final delErr = RegDeleteValue(hKey, PCWSTR(valuePtr));
          if (delErr != ERROR_SUCCESS && delErr != ERROR_FILE_NOT_FOUND) {
            throw WindowsException(delErr.toHRESULT());
          }
        }
      } finally {
        RegCloseKey(hKey);
      }
    } finally {
      calloc.free(hKeyPtr);
      calloc.free(valuePtr);
      calloc.free(subKeyPtr);
    }
  }
}
