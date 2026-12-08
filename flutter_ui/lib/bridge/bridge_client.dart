import 'dart:async';
import 'dart:convert';
import 'dart:developer' as developer;
import 'dart:io';
import 'dart:math';

import 'package:rei_ui/bridge/protocol.dart';

/// Walks upward from [startDirs] to locate the Rei repository root
/// (identified by `models.lock` or `.venv/Scripts/rei-core.exe`).
String? findReiRepoRoot({
  String? startDir,
  String? executablePath,
}) {
  final seeds = <String>[
    if (startDir != null && startDir.isNotEmpty) startDir,
    Directory.current.path,
    if (executablePath != null && executablePath.isNotEmpty)
      File(executablePath).parent.path
    else
      File(Platform.resolvedExecutable).parent.path,
  ];
  for (final seed in seeds) {
    var dir = Directory(seed).absolute;
    for (var depth = 0; depth < 8; depth += 1) {
      final lock = File('${dir.path}${Platform.pathSeparator}models.lock');
      final venvCore = File(
        '${dir.path}${Platform.pathSeparator}.venv${Platform.pathSeparator}Scripts${Platform.pathSeparator}rei-core.exe',
      );
      if (lock.existsSync() || venvCore.existsSync()) {
        return dir.path;
      }
      final parent = dir.parent;
      if (parent.path == dir.path) break;
      dir = parent;
    }
  }
  return null;
}

/// Generates a cryptographically random 32-byte hex token for `REI_BRIDGE_TOKEN`.
String generateBridgeToken() {
  final rng = Random.secure();
  final bytes = List<int>.generate(32, (_) => rng.nextInt(256));
  return bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
}

/// Abstract WebSocket/process transport so [ReiBridgeClient] can be unit-tested
/// cleanly without spawning real OS processes or sockets.
abstract interface class ReiBridgeTransport {
  Stream<String> get incomingFrames;
  Stream<void> get onDone;
  bool get isConnected;

  Future<void> connect();
  void sendFrame(String rawJson);
  Future<void> disconnect();
}

/// Spawns headless `rei-core`, passes `REI_BRIDGE_TOKEN`, parses `{"port": N}`
/// from stdout, and opens an authenticated localhost `127.0.0.1` WebSocket.
class ProcessReiCoreTransport implements ReiBridgeTransport {
  ProcessReiCoreTransport({
    this.executable = 'rei-core',
    this.arguments = const [],
    this.workingDirectory,
    String? token,
    this.clientVersion = '3.0.0',
  }) : token = token ?? generateBridgeToken();

  final String executable;
  final List<String> arguments;
  final String? workingDirectory;
  final String token;
  final String clientVersion;

  Process? _process;
  WebSocket? _socket;
  final _incomingController = StreamController<String>.broadcast();
  final _doneController = StreamController<void>.broadcast();
  StreamSubscription<dynamic>? _wsSub;
  bool _disposed = false;

  @override
  Stream<String> get incomingFrames => _incomingController.stream;

  @override
  Stream<void> get onDone => _doneController.stream;

  @override
  bool get isConnected =>
      _socket != null && _socket!.readyState == WebSocket.open;

  @override
  Future<void> connect() async {
    await disconnect();
    if (_disposed) return;

    final env = Map<String, String>.from(Platform.environment)
      ..['PYTHONIOENCODING'] = 'utf-8'
      ..['REI_BRIDGE_TOKEN'] = token
      ..['REI_PARENT_PID'] = pid.toString();

    final process = await _startCoreProcess(env);
    _process = process;

    // Drain stderr to diagnostic log so child pipe never blocks.
    process.stderr
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen((line) {
      developer.log(line, name: 'rei-core.stderr');
    });

    final port = await _readPortLine(process.stdout)
        .timeout(const Duration(seconds: 20));

    final ws = await WebSocket.connect('ws://127.0.0.1:$port');
    _socket = ws;

    final hello = BridgeEnvelope.create('hello', {
      'token': token,
      'client_version': clientVersion,
    });
    ws.add(jsonEncode(hello.toJson()));

    _wsSub = ws.listen(
      (data) {
        if (data is String) {
          _incomingController.add(data);
        }
      },
      onError: (Object err, StackTrace st) {
        developer.log('WebSocket error: $err', name: 'ReiBridge', error: err, stackTrace: st);
      },
      onDone: () {
        _socket = null;
        if (!_doneController.isClosed) {
          _doneController.add(null);
        }
      },
      cancelOnError: false,
    );
  }

  Future<Process> _startCoreProcess(Map<String, String> env) async {
    final repoRoot = findReiRepoRoot(startDir: workingDirectory);
    final effectiveWorkDir = workingDirectory ?? repoRoot;
    final launchEnv = Map<String, String>.from(env);
    var resolvedExe = executable;

    if (repoRoot != null) {
      final venvScripts =
          '$repoRoot${Platform.pathSeparator}.venv${Platform.pathSeparator}Scripts';
      final sep = Platform.isWindows ? ';' : ':';
      final existingPath = launchEnv['PATH'] ?? launchEnv['Path'] ?? '';
      if (!existingPath.toLowerCase().contains(venvScripts.toLowerCase())) {
        launchEnv['PATH'] =
            existingPath.isEmpty ? venvScripts : '$venvScripts$sep$existingPath';
      }
      if (executable == 'rei-core') {
        final candidate = File(
          '$venvScripts${Platform.pathSeparator}${Platform.isWindows ? 'rei-core.exe' : 'rei-core'}',
        );
        if (candidate.existsSync()) {
          resolvedExe = candidate.path;
        }
      }
    }

    try {
      return await Process.start(
        resolvedExe,
        arguments,
        workingDirectory: effectiveWorkDir,
        environment: launchEnv,
      );
    } on ProcessException {
      // Fallback to `uv run --no-sync rei-core` when running directly from repo checkout.
      return await Process.start(
        'uv',
        ['run', '--no-sync', executable, ...arguments],
        workingDirectory: effectiveWorkDir,
        environment: launchEnv,
      );
    }
  }

  Future<int> _readPortLine(Stream<List<int>> stdoutStream) async {
    final completer = Completer<int>();
    late final StreamSubscription<String> sub;
    sub = stdoutStream
        .transform(utf8.decoder)
        .transform(const LineSplitter())
        .listen(
      (line) {
        final trimmed = line.trim();
        if (trimmed.isEmpty) return;
        try {
          final parsed = jsonDecode(trimmed);
          if (parsed is Map && parsed['port'] is num) {
            final port = (parsed['port'] as num).toInt();
            if (!completer.isCompleted) {
              completer.complete(port);
              sub.cancel();
            }
          }
        } catch (e) {
          developer.log('Ignoring non-JSON stdout line: $trimmed', name: 'ReiBridge');
        }
      },
      onError: (Object err) {
        if (!completer.isCompleted) completer.completeError(err);
      },
      onDone: () {
        if (!completer.isCompleted) {
          completer.completeError(
            StateError('rei-core exited before advertising bridge port'),
          );
        }
      },
    );
    return completer.future;
  }

  @override
  void sendFrame(String rawJson) {
    final ws = _socket;
    if (ws == null || ws.readyState != WebSocket.open) {
      throw StateError('Bridge WebSocket is not connected');
    }
    ws.add(rawJson);
  }

  @override
  Future<void> disconnect() async {
    await _wsSub?.cancel();
    _wsSub = null;
    final ws = _socket;
    _socket = null;
    if (ws != null) {
      try {
        await ws.close();
      } catch (_) {}
    }
    final proc = _process;
    _process = null;
    if (proc != null) {
      proc.kill(ProcessSignal.sigterm);
    }
  }

  Future<void> dispose() async {
    _disposed = true;
    await disconnect();
    await _incomingController.close();
    await _doneController.close();
  }
}

/// High-level typed bridge client with reconnect backoff and forward-compatible
/// unknown message/version handling.
class ReiBridgeClient {
  ReiBridgeClient(
    this._transport, {
    this.baseReconnectDelay = const Duration(milliseconds: 500),
    this.maxReconnectDelay = const Duration(seconds: 10),
    this.onWarning,
  });

  final ReiBridgeTransport _transport;
  final Duration baseReconnectDelay;
  final Duration maxReconnectDelay;
  final void Function(String message)? onWarning;

  final _messagesController = StreamController<BridgeServerMessage>.broadcast();
  final _connectionController = StreamController<bool>.broadcast();

  StreamSubscription<String>? _frameSub;
  StreamSubscription<void>? _doneSub;
  Timer? _reconnectTimer;
  int _reconnectAttempt = 0;
  bool _stopped = false;
  bool _connected = false;

  Stream<BridgeServerMessage> get messages => _messagesController.stream;
  Stream<bool> get connectionState => _connectionController.stream;
  bool get isConnected => _connected;

  Future<void> start() async {
    _stopped = false;
    _frameSub ??= _transport.incomingFrames.listen(_handleRawFrame);
    _doneSub ??= _transport.onDone.listen((_) => _handleDisconnect());
    await _connectNow();
  }

  Future<void> _connectNow() async {
    if (_stopped) return;
    try {
      await _transport.connect();
      _reconnectAttempt = 0;
      _setConnected(true);
    } catch (e, st) {
      _logWarning('Bridge connection failed: $e');
      developer.log('Bridge connect failure', name: 'ReiBridgeClient', error: e, stackTrace: st);
      if (!_messagesController.isClosed) {
        _messagesController.add(BridgeErrorMessage(BridgeErrorPayload(code: 'CORE_UNAVAILABLE',
          userMessage: 'Core unavailable. Reconnecting…')));
      }
      _setConnected(false);
      _scheduleReconnect();
    }
  }

  void _handleDisconnect() {
    _setConnected(false);
    if (!_stopped) {
      _scheduleReconnect();
    }
  }

  void _scheduleReconnect() {
    if (_stopped) return;
    _reconnectTimer?.cancel();
    final expMs = baseReconnectDelay.inMilliseconds * pow(2, min(_reconnectAttempt, 5)).toInt();
    final clampedMs = min(expMs, maxReconnectDelay.inMilliseconds);
    _reconnectAttempt += 1;
    _reconnectTimer = Timer(Duration(milliseconds: clampedMs), () {
      _connectNow();
    });
  }

  void _setConnected(bool value) {
    if (_connected == value) return;
    _connected = value;
    if (!_connectionController.isClosed) {
      _connectionController.add(value);
    }
  }

  void _handleRawFrame(String raw) {
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map) {
        _logWarning('Ignoring non-object bridge frame');
        return;
      }
      final env = BridgeEnvelope.fromJson(Map<String, dynamic>.from(decoded));
      final msg = BridgeServerMessage.tryParse(env, onWarning: _logWarning);
      if (msg != null && !_messagesController.isClosed) {
        _messagesController.add(msg);
      }
    } catch (e) {
      _logWarning('Ignoring malformed bridge JSON frame: $e');
    }
  }

  void _logWarning(String msg) {
    developer.log(msg, name: 'ReiBridgeClient', level: 900);
    onWarning?.call(msg);
  }

  /// Sends a typed UI -> Python message envelope. Returns `false` if offline.
  bool send(String type, [Map<String, dynamic> payload = const {}]) {
    if (!_transport.isConnected) return false;
    final env = BridgeEnvelope.create(type, payload);
    _transport.sendFrame(jsonEncode(env.toJson()));
    return true;
  }

  bool sendTextInput(String text) => send('input.text', {'text': text});
  bool startPtt() => send('ptt.start');
  bool stopPtt() => send('ptt.stop');
  bool interrupt() => send('interrupt');

  bool sendConfirmationResponse(String id, bool approved) =>
      send('confirm.response', {'id': id, 'approved': approved});

  bool setPrivacyMode(ReiPrivacyMode mode) =>
      send('privacy_mode.set', {'mode': mode.wireValue});

  bool deleteMemory(String id) => send('memory.delete', {'id': id});

  bool setSettings(Map<String, dynamic> settings) =>
      send('settings.set', {'settings': settings});

  bool sendAuthRequest({
    required String action,
    String? connectorId,
    Map<String, String> params = const {},
  }) {
    return send('auth.request', {
      'action': action,
      'connector_id': ?connectorId,
      if (params.isNotEmpty) 'params': params,
    });
  }

  Future<void> dispose() async {
    _stopped = true;
    _reconnectTimer?.cancel();
    await _frameSub?.cancel();
    await _doneSub?.cancel();
    await _transport.disconnect();
    await _messagesController.close();
    await _connectionController.close();
  }
}
