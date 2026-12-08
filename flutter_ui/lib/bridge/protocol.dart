import 'dart:math';

/// Frozen v1 bridge protocol version (`docs/bridge.md`).
const int kBridgeProtocolVersion = 1;

enum ReiCoreState {
  idle('idle', 'How can I help you?'),
  listening('listening', 'Listening...'),
  thinking('thinking', 'Thinking...'),
  speaking('speaking', 'Speaking...'),
  locked('locked', 'Session locked');

  const ReiCoreState(this.wireValue, this.defaultStatus);

  final String wireValue;
  final String defaultStatus;

  bool get isInterruptible =>
      this == ReiCoreState.thinking || this == ReiCoreState.speaking;

  static ReiCoreState fromWire(String? raw) {
    return switch (raw) {
      'listening' => ReiCoreState.listening,
      'thinking' || 'processing' => ReiCoreState.thinking,
      'speaking' => ReiCoreState.speaking,
      'locked' => ReiCoreState.locked,
      _ => ReiCoreState.idle,
    };
  }
}

enum ReiPrivacyMode {
  localOnly(
    'local_only',
    'Local Only',
    'Local',
    'Everything runs on this device. Nothing you say or type leaves your computer.',
    'assets/icons/local.svg',
  ),
  localPlusWeb(
    'local_plus_web',
    'Local + Connectors',
    '+ Connectors',
    'Rei still thinks on-device, but services you connect (email, music) can go online.',
    'assets/icons/connectors.svg',
  ),
  cloudAssisted(
    'cloud_assisted',
    'Cloud Assisted',
    'Cloud',
    'Complex requests use the cloud planner. Names, emails and secrets are replaced on-device before anything is sent.',
    'assets/icons/cloud.svg',
  );

  const ReiPrivacyMode(
    this.wireValue,
    this.label,
    this.shortLabel,
    this.description,
    this.iconAsset,
  );

  final String wireValue;
  final String label;
  final String shortLabel;
  final String description;
  final String iconAsset;

  static ReiPrivacyMode fromWire(String? raw) {
    return switch (raw) {
      'local_plus_web' || 'Local + Connectors' => ReiPrivacyMode.localPlusWeb,
      'cloud_assisted' || 'Cloud Assisted' => ReiPrivacyMode.cloudAssisted,
      _ => ReiPrivacyMode.localOnly,
    };
  }
}

enum ConfirmMode {
  voiceOrClick('voice_or_click'),
  click('click'),
  clickWithReview('click_with_review');

  const ConfirmMode(this.wireValue);
  final String wireValue;

  static ConfirmMode fromWire(String? raw) {
    return switch (raw) {
      'click' => ConfirmMode.click,
      'click_with_review' => ConfirmMode.clickWithReview,
      _ => ConfirmMode.voiceOrClick,
    };
  }
}

enum TranscriptKind {
  partial('partial'),
  final_('final');

  const TranscriptKind(this.wireValue);
  final String wireValue;

  static TranscriptKind fromWire(String? raw) =>
      raw == 'final' ? TranscriptKind.final_ : TranscriptKind.partial;
}

/// Canonical WebSocket envelope `{v: 1, type, id, ts, payload}`.
class BridgeEnvelope {
  const BridgeEnvelope({
    required this.v,
    required this.type,
    required this.id,
    required this.ts,
    required this.payload,
  });

  final int v;
  final String type;
  final String id;
  final double ts;
  final Map<String, dynamic> payload;

  factory BridgeEnvelope.create(
    String type, [
    Map<String, dynamic> payload = const {},
  ]) {
    return BridgeEnvelope(
      v: kBridgeProtocolVersion,
      type: type,
      id: _generateUuidV4(),
      ts: DateTime.now().millisecondsSinceEpoch / 1000.0,
      payload: payload,
    );
  }

  factory BridgeEnvelope.fromJson(Map<String, dynamic> json) {
    final rawPayload = json['payload'];
    return BridgeEnvelope(
      v: (json['v'] as num?)?.toInt() ?? 0,
      type: json['type']?.toString() ?? '',
      id: json['id']?.toString() ?? '',
      ts: (json['ts'] as num?)?.toDouble() ?? 0.0,
      payload: rawPayload is Map<String, dynamic>
          ? rawPayload
          : (rawPayload is Map
              ? Map<String, dynamic>.from(rawPayload)
              : const {}),
    );
  }

  Map<String, dynamic> toJson() => {
        'v': v,
        'type': type,
        'id': id,
        'ts': ts,
        'payload': payload,
      };
}

String _generateUuidV4() {
  final rng = Random.secure();
  final bytes = List<int>.generate(16, (_) => rng.nextInt(256));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-'
      '${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

// --- Typed Python -> UI Payloads ---

class StatePayload {
  const StatePayload({required this.state, this.status});

  final ReiCoreState state;
  final String? status;

  factory StatePayload.fromJson(Map<String, dynamic> json) => StatePayload(
        state: ReiCoreState.fromWire(json['state']?.toString()),
        status: json['status']?.toString(),
      );
}

class LevelPayload {
  const LevelPayload({required this.micRms, required this.ttsRms});

  final double micRms;
  final double ttsRms;

  factory LevelPayload.fromJson(Map<String, dynamic> json) => LevelPayload(
        micRms: ((json['mic_rms'] as num?)?.toDouble() ?? 0.0).clamp(0.0, 1.0),
        ttsRms: ((json['tts_rms'] as num?)?.toDouble() ?? 0.0).clamp(0.0, 1.0),
      );
}

class TranscriptPayload {
  const TranscriptPayload({
    required this.kind,
    required this.text,
    this.utteranceId,
  });

  final TranscriptKind kind;
  final String text;
  final String? utteranceId;

  factory TranscriptPayload.fromJson(Map<String, dynamic> json) =>
      TranscriptPayload(
        kind: TranscriptKind.fromWire(json['kind']?.toString()),
        text: json['text']?.toString() ?? '',
        utteranceId: json['utterance_id']?.toString(),
      );
}

class ReplyPayload {
  const ReplyPayload({required this.text, this.turnId, this.presentation});
  final Map<String, dynamic>? presentation;

  final String text;
  final String? turnId;

  factory ReplyPayload.fromJson(Map<String, dynamic> json) => ReplyPayload(
        text: json['text']?.toString() ?? '',
        turnId: json['turn_id']?.toString(),
        presentation: json['presentation'] as Map<String, dynamic>?,
      );
}

class ConfirmRequestPayload {
  const ConfirmRequestPayload({
    required this.id,
    required this.capability,
    required this.tier,
    required this.argsSummary,
    required this.mode,
    required this.timeoutS,
    this.strict = false,
    this.hint,
  });

  final String id;
  final String capability;
  final String tier;
  final String argsSummary;
  final ConfirmMode mode;
  final double timeoutS;
  final bool strict;
  final String? hint;

  factory ConfirmRequestPayload.fromJson(Map<String, dynamic> json) =>
      ConfirmRequestPayload(
        id: json['id']?.toString() ?? '',
        capability: json['capability']?.toString() ?? '',
        tier: json['tier']?.toString() ?? 'R2',
        argsSummary: json['args_summary']?.toString() ?? '',
        mode: ConfirmMode.fromWire(json['mode']?.toString()),
        timeoutS: (json['timeout_s'] as num?)?.toDouble() ?? 30.0,
        strict: json['strict'] == true,
        hint: json['hint']?.toString(),
      );
}

class ActivityEntry {
  const ActivityEntry({
    required this.id,
    required this.ts,
    required this.stage,
    this.capability,
    this.status,
    this.summary,
    this.details = const {},
  });

  final String id;
  final double ts;
  final String stage;
  final String? capability;
  final String? status;
  final String? summary;
  final Map<String, dynamic> details;

  factory ActivityEntry.fromJson(Map<String, dynamic> json) {
    final rawDetails = json['details'];
    return ActivityEntry(
      id: json['id']?.toString() ?? '',
      ts: (json['ts'] as num?)?.toDouble() ?? 0.0,
      stage: json['stage']?.toString() ?? 'unknown',
      capability: json['capability']?.toString(),
      status: json['status']?.toString(),
      summary: json['summary']?.toString(),
      details: rawDetails is Map<String, dynamic>
          ? rawDetails
          : (rawDetails is Map
              ? Map<String, dynamic>.from(rawDetails)
              : const {}),
    );
  }
}

class MemoryItem {
  const MemoryItem({
    required this.id,
    required this.content,
    required this.display,
    required this.kind,
    required this.dataClass,
    required this.createdAt,
    this.tainted = false,
  });

  final String id;
  final Object? content;
  final String display;
  final String kind;
  final String dataClass;
  final int createdAt;
  final bool tainted;

  factory MemoryItem.fromJson(Map<String, dynamic> json) => MemoryItem(
        id: json['id']?.toString() ?? '',
        content: json['content'],
        display: json['display']?.toString() ?? '',
        kind: json['kind']?.toString() ?? '',
        dataClass: json['data_class']?.toString() ?? 'C0',
        createdAt: (json['created_at'] as num?)?.toInt() ?? 0,
        tainted: json['tainted'] == true,
      );
}

class CapabilitySpecItem {
  const CapabilitySpecItem({
    required this.id,
    required this.version,
    required this.summary,
    required this.tier,
    required this.network,
    required this.reversible,
    this.modes = const [],
  });

  final String id;
  final int version;
  final String summary;
  final String tier;
  final bool network;
  final bool reversible;
  final List<String> modes;

  String get tierLabel => switch (tier) {
        'R0' => 'Read only',
        'R1' => 'Low risk',
        'R2' => 'Asks first',
        'R3' => 'Needs review',
        _ => 'Restricted',
      };

  bool get isHighRisk => tier == 'R3' || tier == 'R4';

  factory CapabilitySpecItem.fromJson(Map<String, dynamic> json) {
    final rawModes = json['modes'];
    return CapabilitySpecItem(
      id: json['id']?.toString() ?? '',
      version: (json['version'] as num?)?.toInt() ?? 1,
      summary: json['summary']?.toString() ?? '',
      tier: json['tier']?.toString() ?? 'R1',
      network: json['network'] == true,
      reversible: json['reversible'] == true,
      modes: rawModes is List ? rawModes.map((e) => e.toString()).toList() : const [],
    );
  }
}

class ConnectorFieldDescriptor {
  const ConnectorFieldDescriptor({
    required this.key,
    required this.label,
    required this.placeholder,
    this.secret = false,
    this.optional = false,
  });

  final String key;
  final String label;
  final String placeholder;
  final bool secret;
  final bool optional;

  factory ConnectorFieldDescriptor.fromJson(Map<String, dynamic> json) =>
      ConnectorFieldDescriptor(
        key: json['key']?.toString() ?? '',
        label: json['label']?.toString() ?? '',
        placeholder: json['placeholder']?.toString() ?? '',
        secret: json['secret'] == true,
        optional: json['optional'] == true,
      );
}

class ConnectorItem {
  const ConnectorItem({
    required this.id,
    required this.name,
    required this.description,
    required this.connected,
    this.detail = '',
    this.error = '',
    this.fields = const [],
    this.note = '',
  });

  final String id;
  final String name;
  final String description;
  final bool connected;
  final String detail;
  final String error;
  final List<ConnectorFieldDescriptor> fields;
  final String note;

  factory ConnectorItem.fromJson(Map<String, dynamic> json) {
    final rawFields = json['fields'];
    return ConnectorItem(
      id: json['id']?.toString() ?? '',
      name: json['name']?.toString() ?? '',
      description: json['description']?.toString() ?? '',
      connected: json['connected'] == true,
      detail: json['detail']?.toString() ?? '',
      error: json['error']?.toString() ?? '',
      fields: rawFields is List
          ? rawFields
              .whereType<Map>()
              .map(
                (m) => ConnectorFieldDescriptor.fromJson(
                  Map<String, dynamic>.from(m),
                ),
              )
              .toList()
          : const [],
      note: json['note']?.toString() ?? '',
    );
  }
}

class NowPlayingInfo {
  const NowPlayingInfo({
    required this.title,
    this.paused = false,
    this.source = '',
  });

  final String title;
  final bool paused;
  final String source;

  bool get active => title.trim().isNotEmpty;

  factory NowPlayingInfo.fromJson(Map<String, dynamic>? json) {
    if (json == null) return const NowPlayingInfo(title: '');
    return NowPlayingInfo(
      title: json['title']?.toString() ?? '',
      paused: json['paused'] == true,
      source: json['source']?.toString() ?? '',
    );
  }
}

class SettingsSnapshotPayload {
  const SettingsSnapshotPayload({
    required this.privacyMode,
    required this.userName,
    required this.needsSetup,
    required this.micActive,
    required this.sttBackend,
    required this.ttsBackend,
    this.voiceReady = false,
    this.voiceOptions = const [], this.voiceChoice = "", this.voiceError = "",
    required this.llmBackend,
    this.startupStatus = 'Warming up systems…',
    this.startupReady = false,
    this.typingReady = false,
    this.micMuted = false,
    this.micFailed = false,
    this.themeMode = 'dark',
    this.nowPlaying,
  });

  final ReiPrivacyMode privacyMode;
  final String userName;
  final String startupStatus;
  final bool startupReady;
  final bool typingReady;
  final bool micMuted;
  final bool micFailed;
  final bool needsSetup;
  final bool micActive;
  final String sttBackend;
  final String ttsBackend;
  final bool voiceReady;
  final List<String> voiceOptions;
  final String voiceChoice, voiceError;
  final String llmBackend;
  final String themeMode;
  final NowPlayingInfo? nowPlaying;

  factory SettingsSnapshotPayload.fromJson(Map<String, dynamic> json) {
    final rawNowPlaying = json['now_playing'];
    return SettingsSnapshotPayload(
      privacyMode: ReiPrivacyMode.fromWire(json['privacy_mode']?.toString()),
      userName: (json['user_name'] ?? json['display_name'] ?? '').toString(),
      startupStatus: json['startup_status']?.toString() ?? 'Warming up systems…',
      startupReady: json['startup_ready'] == true,
      typingReady: json['typing_ready'] == true,
      micMuted: json['mic_muted'] == true,
      micFailed: json['mic_failed'] == true,
      needsSetup: json['needs_setup'] == true,
      micActive: json['mic_active'] == true,
      sttBackend: json['stt_backend']?.toString() ?? 'faster-whisper (base)',
      voiceReady: json['voice_ready'] == true,
      voiceOptions: (json['voice_options'] as List? ?? const []).whereType<String>().toList(),
      voiceChoice: json['voice_choice']?.toString() ?? '',
      voiceError: json['voice_error']?.toString() ?? '',
      ttsBackend: json['tts_backend']?.toString() ?? 'kokoro-onnx',
      llmBackend: json['llm_backend']?.toString() ?? 'llama.cpp + NIM',
      themeMode: json['theme_mode']?.toString() ?? 'dark',
      nowPlaying: rawNowPlaying is Map
          ? NowPlayingInfo.fromJson(Map<String, dynamic>.from(rawNowPlaying))
          : null,
    );
  }
}

class PrivacyModePayload {
  const PrivacyModePayload({required this.mode, required this.label});

  final ReiPrivacyMode mode;
  final String label;

  factory PrivacyModePayload.fromJson(Map<String, dynamic> json) =>
      PrivacyModePayload(
        mode: ReiPrivacyMode.fromWire(json['mode']?.toString()),
        label: json['label']?.toString() ?? '',
      );
}

class AuthStatePayload {
  const AuthStatePayload({required this.authenticated, this.reason});

  final bool authenticated;
  final String? reason;

  factory AuthStatePayload.fromJson(Map<String, dynamic> json) =>
      AuthStatePayload(
        authenticated: json['authenticated'] == true,
        reason: json['reason']?.toString(),
      );
}

class BridgeErrorPayload {
  const BridgeErrorPayload({required this.code, required this.userMessage});

  final String code;
  final String userMessage;

  factory BridgeErrorPayload.fromJson(Map<String, dynamic> json) =>
      BridgeErrorPayload(
        code: json['code']?.toString() ?? 'UNKNOWN_ERROR',
        userMessage: json['user_message']?.toString() ??
            'Something unexpected happened. Please try again.',
      );
}

/// Union wrapper for all inbound Python -> UI messages.
sealed class BridgeServerMessage {
  const BridgeServerMessage();

  static BridgeServerMessage? tryParse(
    BridgeEnvelope envelope, {
    void Function(String warning)? onWarning,
  }) {
    if (envelope.v != kBridgeProtocolVersion) {
      onWarning?.call(
        'Ignoring bridge message with unsupported version v=${envelope.v} '
        'type=${envelope.type}',
      );
      return null;
    }

    final p = envelope.payload;
    switch (envelope.type) {
      case 'state':
        return BridgeStateMessage(StatePayload.fromJson(p));
      case 'level':
        return BridgeLevelMessage(LevelPayload.fromJson(p));
      case 'transcript':
        return BridgeTranscriptMessage(TranscriptPayload.fromJson(p));
      case 'reply':
        return BridgeReplyMessage(ReplyPayload.fromJson(p));
      case 'confirm.request':
        return BridgeConfirmRequestMessage(ConfirmRequestPayload.fromJson(p));
      case 'activity':
        return BridgeActivityMessage(ActivityEntry.fromJson(p));
      case 'memory.list':
        final raw = p['items'];
        final items = raw is List
            ? raw
                .whereType<Map>()
                .map((e) => MemoryItem.fromJson(Map<String, dynamic>.from(e)))
                .toList()
            : const <MemoryItem>[];
        return BridgeMemoryListMessage(items);
      case 'capabilities.list':
        final raw = p['items'];
        final items = raw is List
            ? raw
                .whereType<Map>()
                .map(
                  (e) => CapabilitySpecItem.fromJson(
                    Map<String, dynamic>.from(e),
                  ),
                )
                .toList()
            : const <CapabilitySpecItem>[];
        return BridgeCapabilitiesListMessage(items);
      case 'connectors.list':
        final raw = p['items'];
        final items = raw is List
            ? raw
                .whereType<Map>()
                .map(
                  (e) => ConnectorItem.fromJson(Map<String, dynamic>.from(e)),
                )
                .toList()
            : const <ConnectorItem>[];
        return BridgeConnectorsListMessage(items);
      case 'settings.snapshot':
        return BridgeSettingsSnapshotMessage(
          SettingsSnapshotPayload.fromJson(p),
        );
      case 'privacy_mode':
        return BridgePrivacyModeMessage(PrivacyModePayload.fromJson(p));
      case 'auth.state':
        return BridgeAuthStateMessage(AuthStatePayload.fromJson(p));
      case 'error':
        return BridgeErrorMessage(BridgeErrorPayload.fromJson(p));
      default:
        onWarning?.call('unknown bridge message type: ${envelope.type}');
        return null;
    }
  }
}

final class BridgeStateMessage extends BridgeServerMessage {
  const BridgeStateMessage(this.data);
  final StatePayload data;
}

final class BridgeLevelMessage extends BridgeServerMessage {
  const BridgeLevelMessage(this.data);
  final LevelPayload data;
}

final class BridgeTranscriptMessage extends BridgeServerMessage {
  const BridgeTranscriptMessage(this.data);
  final TranscriptPayload data;
}

final class BridgeReplyMessage extends BridgeServerMessage {
  const BridgeReplyMessage(this.data);
  final ReplyPayload data;
}

final class BridgeConfirmRequestMessage extends BridgeServerMessage {
  const BridgeConfirmRequestMessage(this.data);
  final ConfirmRequestPayload data;
}

final class BridgeActivityMessage extends BridgeServerMessage {
  const BridgeActivityMessage(this.data);
  final ActivityEntry data;
}

final class BridgeMemoryListMessage extends BridgeServerMessage {
  const BridgeMemoryListMessage(this.items);
  final List<MemoryItem> items;
}

final class BridgeCapabilitiesListMessage extends BridgeServerMessage {
  const BridgeCapabilitiesListMessage(this.items);
  final List<CapabilitySpecItem> items;
}

final class BridgeConnectorsListMessage extends BridgeServerMessage {
  const BridgeConnectorsListMessage(this.items);
  final List<ConnectorItem> items;
}

final class BridgeSettingsSnapshotMessage extends BridgeServerMessage {
  const BridgeSettingsSnapshotMessage(this.data);
  final SettingsSnapshotPayload data;
}

final class BridgePrivacyModeMessage extends BridgeServerMessage {
  const BridgePrivacyModeMessage(this.data);
  final PrivacyModePayload data;
}

final class BridgeAuthStateMessage extends BridgeServerMessage {
  const BridgeAuthStateMessage(this.data);
  final AuthStatePayload data;
}

final class BridgeErrorMessage extends BridgeServerMessage {
  const BridgeErrorMessage(this.data);
  final BridgeErrorPayload data;
}
