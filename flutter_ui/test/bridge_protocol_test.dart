import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:rei_ui/bridge/bridge_client.dart';
import 'package:rei_ui/bridge/protocol.dart';

class FakeBridgeTransport implements ReiBridgeTransport {
  final _incoming = StreamController<String>.broadcast();
  final _done = StreamController<void>.broadcast();
  final List<String> sentFrames = [];
  bool connected = false;
  int connectCalls = 0;
  bool failNextConnect = false;

  @override
  Stream<String> get incomingFrames => _incoming.stream;

  @override
  Stream<void> get onDone => _done.stream;

  @override
  bool get isConnected => connected;

  @override
  Future<void> connect() async {
    connectCalls += 1;
    if (failNextConnect) {
      failNextConnect = false;
      throw StateError('simulated connect error');
    }
    connected = true;
  }

  @override
  void sendFrame(String rawJson) {
    sentFrames.add(rawJson);
  }

  @override
  Future<void> disconnect() async {
    connected = false;
  }

  void pushServerEnvelope(String type, Map<String, dynamic> payload, {int v = 1}) {
    _incoming.add(jsonEncode({
      'v': v,
      'type': type,
      'id': 'test-id',
      'ts': 1733219454.0,
      'payload': payload,
    }));
  }

  void simulateDrop() {
    connected = false;
    _done.add(null);
  }

  Future<void> dispose() async {
    await _incoming.close();
    await _done.close();
  }
}

void main() {
  test('generateBridgeToken produces 32-byte random hex token', () {
    final t1 = generateBridgeToken();
    final t2 = generateBridgeToken();
    expect(t1.length, 64);
    expect(RegExp(r'^[0-9a-f]{64}$').hasMatch(t1), isTrue);
    expect(t1, isNot(t2));
  });

  test('ReiBridgeClient parses all v1 server messages and ignores unknown types/versions', () async {
    final transport = FakeBridgeTransport();
    final warnings = <String>[];
    final client = ReiBridgeClient(
      transport,
      baseReconnectDelay: const Duration(milliseconds: 20),
      onWarning: warnings.add,
    );

    final received = <BridgeServerMessage>[];
    final sub = client.messages.listen(received.add);

    await client.start();
    expect(client.isConnected, isTrue);

    transport.pushServerEnvelope('state', {'state': 'thinking', 'status': 'Working...'});
    transport.pushServerEnvelope('level', {'mic_rms': 0.25, 'tts_rms': 0.5});
    transport.pushServerEnvelope('transcript', {'kind': 'partial', 'text': 'open note'});
    transport.pushServerEnvelope('reply', {'text': 'Opening Notepad.'});
    transport.pushServerEnvelope('confirm.request', {
      'id': 'c1',
      'capability': 'apps.close',
      'tier': 'R2',
      'args_summary': 'Close Notepad',
      'mode': 'voice_or_click',
      'timeout_s': 10.0,
      'strict': false,
      'hint': 'Say "yes" or "no".',
    });
    transport.pushServerEnvelope('activity', {
      'id': 'a1',
      'ts': 1733219454.0,
      'stage': 'execute',
      'capability': 'apps.open',
      'status': 'allow',
    });
    transport.pushServerEnvelope('memory.list', {
      'items': [
        {
          'id': 'm1',
          'content': {'goal': 'ship v3'},
          'display': 'Goal: ship v3',
          'kind': 'Fact',
          'data_class': 'C1',
          'created_at': 1733219454,
          'tainted': false,
        }
      ]
    });
    transport.pushServerEnvelope('capabilities.list', {
      'items': [
        {
          'id': 'apps.open',
          'version': 1,
          'summary': 'Open an app',
          'tier': 'R1',
          'network': false,
          'reversible': true,
          'modes': ['local_only'],
        }
      ]
    });
    transport.pushServerEnvelope('connectors.list', {
      'items': [
        {
          'id': 'email',
          'name': 'Email',
          'description': 'IMAP/SMTP mail',
          'connected': false,
          'detail': '',
          'error': '',
          'fields': [],
          'note': '',
        }
      ]
    });
    transport.pushServerEnvelope('settings.snapshot', {
      'privacy_mode': 'local_plus_web',
      'user_name': 'Prosun',
      'needs_setup': false,
      'mic_active': true,
      'stt_backend': 'faster-whisper',
      'tts_backend': 'qwen3-tts',
      'llm_backend': 'llama.cpp',
      'theme_mode': 'dark',
    });
    transport.pushServerEnvelope('privacy_mode', {'mode': 'local_plus_web', 'label': 'Local + Connectors'});
    transport.pushServerEnvelope('auth.state', {'authenticated': true});
    transport.pushServerEnvelope('error', {'code': 'E_TEST', 'user_message': 'Mic unavailable.'});

    // Forward compatibility checks
    transport.pushServerEnvelope('future.unknown_event', {'foo': 'bar'});
    transport.pushServerEnvelope('state', {'state': 'idle'}, v: 99);

    await pumpEventQueue();

    expect(received.length, 13);
    expect(received[0], isA<BridgeStateMessage>());
    expect((received[0] as BridgeStateMessage).data.state, ReiCoreState.thinking);
    expect((received[12] as BridgeErrorMessage).data.userMessage, 'Mic unavailable.');
    expect(warnings.length, 2);
    expect(warnings[0], contains('unknown bridge message type: future.unknown_event'));
    expect(warnings[1], contains('unsupported version v=99'));

    // Outbound envelope formatting
    expect(client.sendTextInput('hello'), isTrue);
    expect(client.setPrivacyMode(ReiPrivacyMode.cloudAssisted), isTrue);
    expect(client.deleteMemory('m1'), isTrue);
    expect(transport.sentFrames.length, 3);
    final sent0 = jsonDecode(transport.sentFrames[0]) as Map<String, dynamic>;
    expect(sent0['v'], 1);
    expect(sent0['type'], 'input.text');
    expect(sent0['payload'], {'text': 'hello'});

    await sub.cancel();
    await client.dispose();
    await transport.dispose();
  });

  test('ReiBridgeClient reconnects after transport drop', () async {
    final transport = FakeBridgeTransport();
    final client = ReiBridgeClient(
      transport,
      baseReconnectDelay: const Duration(milliseconds: 20),
    );
    await client.start();
    expect(transport.connectCalls, 1);
    expect(client.isConnected, isTrue);

    transport.simulateDrop();
    await Future<void>.delayed(const Duration(milliseconds: 60));

    expect(transport.connectCalls, greaterThanOrEqualTo(2));
    expect(client.isConnected, isTrue);

    await client.dispose();
    await transport.dispose();
  });

  test('findReiRepoRoot resolves repository root from nested runner path', () async {
    final tempRoot = await Directory.systemTemp.createTemp('rei_root_test_');
    try {
      await File('${tempRoot.path}${Platform.pathSeparator}models.lock')
          .writeAsString('{}');
      final nested = Directory(
        '${tempRoot.path}${Platform.pathSeparator}flutter_ui${Platform.pathSeparator}build${Platform.pathSeparator}windows${Platform.pathSeparator}x64${Platform.pathSeparator}runner${Platform.pathSeparator}Release',
      );
      await nested.create(recursive: true);
      final exe = File('${nested.path}${Platform.pathSeparator}rei_ui.exe');
      await exe.writeAsString('');

      expect(
        findReiRepoRoot(startDir: nested.path, executablePath: exe.path),
        tempRoot.path,
      );
    } finally {
      await tempRoot.delete(recursive: true);
    }
  });
}
