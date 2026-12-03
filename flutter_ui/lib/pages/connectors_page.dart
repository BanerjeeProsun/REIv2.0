import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class ConnectorsPage extends StatelessWidget {
  const ConnectorsPage({
    super.key,
    required this.connectors,
    required this.privacyMode,
    required this.pendingConnectorId,
    required this.connectorError,
    required this.onRequestPrivacyMode,
    required this.onConnect,
    required this.onDisconnect,
    required this.onClearError,
  });

  final List<ConnectorItem> connectors;
  final ReiPrivacyMode privacyMode;
  final String? pendingConnectorId;
  final String? connectorError;
  final ValueChanged<ReiPrivacyMode> onRequestPrivacyMode;
  final void Function(String connectorId, Map<String, String> params) onConnect;
  final ValueChanged<String> onDisconnect;
  final VoidCallback onClearError;

  String _iconFor(String cid) {
    return switch (cid) {
      'email' => 'assets/icons/mail.svg',
      'youtube' || 'spotify' => 'assets/icons/music.svg',
      _ => 'assets/icons/connectors.svg',
    };
  }

  Future<void> _openConnectDialog(
    BuildContext context,
    ConnectorItem connector,
  ) async {
    onClearError();
    await showGeneralDialog<void>(
      context: context,
      barrierDismissible: true,
      barrierLabel: 'Close connect dialog',
      barrierColor: ReiPalette.of(context).scrim,
      transitionDuration: ReiMotion.page,
      pageBuilder: (_, _, _) => _ConnectConnectorDialog(
        connector: connector,
        onSubmit: (params) => onConnect(connector.id, params),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final offline = privacyMode == ReiPrivacyMode.localOnly;

    return ReiPageScaffold(
      title: 'Connectors',
      subtitle:
          'Services Rei can use for you. Credentials stay in Windows Credential Manager.',
      children: [
        if (offline)
          ReiSurfaceCard(
            outlined: true,
            padding: const EdgeInsets.all(ReiSpacing.s20),
            child: Row(
              children: [
                ReiSvgIcon(
                  asset: 'assets/icons/local.svg',
                  size: 20,
                  color: palette.primary,
                ),
                const SizedBox(width: ReiSpacing.s16),
                Expanded(
                  child: Text(
                    "You're in Local Only mode, so connectors can't go online.",
                    style: ReiTypography.body(palette.primary),
                  ),
                ),
                const SizedBox(width: ReiSpacing.s16),
                ReiPillButton(
                  label: 'Use Local + Connectors',
                  small: true,
                  variant: ReiButtonVariant.capsule,
                  onPressed: () =>
                      onRequestPrivacyMode(ReiPrivacyMode.localPlusWeb),
                ),
              ],
            ),
          ),
        if (connectorError != null && connectorError!.isNotEmpty)
          Container(
            padding: const EdgeInsets.all(ReiSpacing.s14),
            decoration: BoxDecoration(
              color: palette.surface,
              borderRadius: BorderRadius.circular(ReiRadii.notice),
              border: Border.all(color: palette.error, width: 1),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    connectorError!,
                    style: ReiTypography.body(palette.error),
                  ),
                ),
                ReiPillButton(
                  label: 'Dismiss',
                  small: true,
                  variant: ReiButtonVariant.ghost,
                  onPressed: onClearError,
                ),
              ],
            ),
          ),
        if (connectors.isEmpty)
          const ReiEmptyState(
            iconAsset: 'assets/icons/connectors.svg',
            title: 'No connectors available',
            body: 'Available service connectors will appear here.',
          )
        else
          for (final c in connectors)
            ReiSettingRow(
              title: c.name,
              description: (c.connected && c.detail.isNotEmpty)
                  ? c.detail
                  : (c.error.isNotEmpty ? c.error : c.description),
              iconAsset: _iconFor(c.id),
              trailing: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  ReiTag(
                    text: c.connected ? 'Connected' : 'Not connected',
                    dot: true,
                    dotColor:
                        c.connected ? palette.primary : palette.secondary,
                    ink: c.connected ? palette.primary : palette.secondary,
                  ),
                  const SizedBox(width: ReiSpacing.s10),
                  ReiPillButton(
                    label: pendingConnectorId == c.id
                        ? 'Working…'
                        : c.connected
                            ? 'Disconnect'
                            : 'Connect',
                    small: true,
                    variant: c.connected
                        ? ReiButtonVariant.ghost
                        : ReiButtonVariant.outline,
                    onPressed: pendingConnectorId == c.id
                        ? null
                        : () {
                            if (c.connected) {
                              onDisconnect(c.id);
                            } else if (c.fields.isEmpty) {
                              onConnect(c.id, const {});
                            } else {
                              _openConnectDialog(context, c);
                            }
                          },
                  ),
                ],
              ),
            ),
      ],
    );
  }
}

class _ConnectConnectorDialog extends StatefulWidget {
  const _ConnectConnectorDialog({
    required this.connector,
    required this.onSubmit,
  });

  final ConnectorItem connector;
  final ValueChanged<Map<String, String>> onSubmit;

  @override
  State<_ConnectConnectorDialog> createState() =>
      _ConnectConnectorDialogState();
}

class _ConnectConnectorDialogState extends State<_ConnectConnectorDialog> {
  late final Map<String, TextEditingController> _controllers = {
    for (final f in widget.connector.fields) f.key: TextEditingController(),
  };

  @override
  void dispose() {
    for (final c in _controllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _submit() {
    final values = <String, String>{
      for (final e in _controllers.entries) e.key: e.value.text,
    };
    widget.onSubmit(values);
    Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) {
    return ReiDialogFrame(
      title: 'Connect ${widget.connector.name}',
      subtitle: widget.connector.note,
      maxWidth: 480,
      body: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          for (int i = 0; i < widget.connector.fields.length; i++) ...[
            if (i > 0) const SizedBox(height: ReiSpacing.s16),
            ReiInputField(
              controller: _controllers[widget.connector.fields[i].key]!,
              label: widget.connector.fields[i].label +
                  (widget.connector.fields[i].optional ? ' (optional)' : ''),
              placeholder: widget.connector.fields[i].placeholder,
              secret: widget.connector.fields[i].secret,
              autofocus: i == 0,
              onSubmitted: i == widget.connector.fields.length - 1
                  ? (_) => _submit()
                  : null,
            ),
          ],
        ],
      ),
      buttons: [
        ReiPillButton(
          label: 'Cancel',
          variant: ReiButtonVariant.outline,
          onPressed: () => Navigator.of(context).pop(),
        ),
        ReiPillButton(
          label: 'Connect',
          variant: ReiButtonVariant.primary,
          accentPrimary: true,
          onPressed: _submit,
        ),
      ],
    );
  }
}
