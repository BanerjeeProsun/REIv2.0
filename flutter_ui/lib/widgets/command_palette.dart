import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/state/rei_store.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class CommandEntry {
  const CommandEntry({
    required this.title,
    required this.subtitle,
    required this.examplePhrase,
    this.capabilityId,
    this.tier,
    this.network,
    this.pageTarget,
  });

  final String title;
  final String subtitle;
  final String examplePhrase;
  final String? capabilityId;
  final String? tier;
  final bool? network;
  final ReiPage? pageTarget;
}

String examplePhraseForCapability(String capabilityId) {
  return switch (capabilityId) {
    'apps.open' => 'Open Notepad',
    'apps.close' => 'Close Notepad',
    'web.open_url' => 'Open https://example.com in my browser',
    'media.set_volume' => 'Set volume to 40 percent',
    'media.control' => 'Pause the music',
    'system.lock' => 'Lock my computer',
    'system.power' => 'Shut down or restart PC',
    'system.type_text' => 'Type hello world',
    'files.download' => 'Download file from a trusted link',
    'memory.remember' => 'Remember that my favorite coffee is espresso',
    'email.list_recent' => 'Check my recent emails',
    'email.read' => 'Read the latest email',
    'email.send' => 'Send an email to Ada',
    'music.play' => 'Play lo-fi focus music',
    'clipboard.read' => 'Read what is on my clipboard',
    'clipboard.write' => 'Copy this summary to my clipboard',
    'screen.screenshot' => 'Take a screenshot',
    'window.manage' => 'Minimize the current window',
    'reminders.create' => 'Set a timer for 10 minutes',
    'system.info' => 'What is my battery level and time?',
    'system.display' => 'Toggle dark mode or set brightness to 70%',
    'files.search' => 'Find my quarterly report PDF',
    _ => capabilityId.replaceAll('.', ' '),
  };
}

class CommandPaletteOverlay extends StatefulWidget {
  const CommandPaletteOverlay({
    super.key,
    required this.capabilities,
    required this.onClose,
    required this.onPickPhrase,
    required this.onNavigatePage,
  });

  final List<CapabilitySpecItem> capabilities;
  final VoidCallback onClose;
  final ValueChanged<String> onPickPhrase;
  final ValueChanged<ReiPage> onNavigatePage;

  @override
  State<CommandPaletteOverlay> createState() => _CommandPaletteOverlayState();
}

class _CommandPaletteOverlayState extends State<CommandPaletteOverlay> {
  final _queryController = TextEditingController();
  final _searchFocus = FocusNode();
  int _selectedIndex = 0;

  @override
  void initState() {
    super.initState();
    _queryController.addListener(() {
      setState(() => _selectedIndex = 0);
    });
  }

  @override
  void dispose() {
    _queryController.dispose();
    _searchFocus.dispose();
    super.dispose();
  }

  List<CommandEntry> get _entries {
    final capEntries = widget.capabilities.map(
      (c) => CommandEntry(
        title: c.summary,
        subtitle: 'Say: "${examplePhraseForCapability(c.id)}"',
        examplePhrase: examplePhraseForCapability(c.id),
        capabilityId: c.id,
        tier: c.tierLabel,
        network: c.network,
      ),
    );

    final navEntries = ReiPage.values.map(
      (p) => CommandEntry(
        title: 'Go to ${p.label}',
        subtitle: 'Switch view (Ctrl+${p.tabIndex + 1})',
        examplePhrase: '',
        pageTarget: p,
      ),
    );

    final all = [...capEntries, ...navEntries];
    final q = _queryController.text.trim().toLowerCase();
    if (q.isEmpty) return all;
    return all.where((e) {
      return e.title.toLowerCase().contains(q) ||
          e.subtitle.toLowerCase().contains(q) ||
          (e.capabilityId?.toLowerCase().contains(q) ?? false);
    }).toList();
  }

  void _activate(CommandEntry entry) {
    if (entry.pageTarget != null) {
      widget.onNavigatePage(entry.pageTarget!);
      widget.onClose();
    } else {
      widget.onPickPhrase(entry.examplePhrase);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final entries = _entries;
    final clampedIndex =
        entries.isEmpty ? 0 : _selectedIndex.clamp(0, entries.length - 1);

    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): widget.onClose,
        const SingleActivator(LogicalKeyboardKey.arrowDown): () {
          if (entries.isNotEmpty) {
            setState(() {
              _selectedIndex = (clampedIndex + 1) % entries.length;
            });
          }
        },
        const SingleActivator(LogicalKeyboardKey.arrowUp): () {
          if (entries.isNotEmpty) {
            setState(() {
              _selectedIndex =
                  (clampedIndex - 1 + entries.length) % entries.length;
            });
          }
        },
        const SingleActivator(LogicalKeyboardKey.enter): () {
          if (entries.isNotEmpty) {
            _activate(entries[clampedIndex]);
          }
        },
      },
      child: GestureDetector(
        onTap: widget.onClose,
        child: Container(
          color: palette.scrim,
          alignment: Alignment.topCenter,
          padding: const EdgeInsets.only(top: 88, left: 24, right: 24),
          child: GestureDetector(
            onTap: () {},
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640, maxHeight: 520),
              child: Container(
                padding: const EdgeInsets.all(ReiSpacing.s20),
                decoration: BoxDecoration(
                  color: palette.surface,
                  borderRadius: BorderRadius.circular(ReiRadii.card),
                  border: Border.all(color: palette.border, width: 1),
                ),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Row(
                      children: [
                        Expanded(
                          child: ReiInputField(
                            controller: _queryController,
                            focusNode: _searchFocus,
                            autofocus: true,
                            placeholder:
                                'Search capabilities, example phrases, or pages…',
                            onSubmitted: (_) {
                              if (entries.isNotEmpty) {
                                _activate(entries[clampedIndex]);
                              }
                            },
                          ),
                        ),
                        const SizedBox(width: ReiSpacing.s10),
                        ReiPillButton(
                          label: 'Esc',
                          small: true,
                          variant: ReiButtonVariant.outline,
                          onPressed: widget.onClose,
                        ),
                      ],
                    ),
                    const SizedBox(height: ReiSpacing.s16),
                    Flexible(
                      child: entries.isEmpty
                          ? Padding(
                              padding: const EdgeInsets.all(ReiSpacing.s24),
                              child: Text(
                                'No matching commands or capabilities.',
                                textAlign: TextAlign.center,
                                style: ReiTypography.body(palette.secondary),
                              ),
                            )
                          : ListView.separated(
                              shrinkWrap: true,
                              itemCount: entries.length,
                              separatorBuilder: (_, _) =>
                                  const SizedBox(height: ReiSpacing.s6),
                              itemBuilder: (context, index) {
                                final entry = entries[index];
                                final selected = index == clampedIndex;
                                return _PaletteRow(
                                  entry: entry,
                                  selected: selected,
                                  onTap: () => _activate(entry),
                                );
                              },
                            ),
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

class _PaletteRow extends StatefulWidget {
  const _PaletteRow({
    required this.entry,
    required this.selected,
    required this.onTap,
  });

  final CommandEntry entry;
  final bool selected;
  final VoidCallback onTap;

  @override
  State<_PaletteRow> createState() => _PaletteRowState();
}

class _PaletteRowState extends State<_PaletteRow> {
  bool _hovered = false;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final active = widget.selected || _hovered;
    return MouseRegion(
      cursor: SystemMouseCursors.click,
      onEnter: (_) => setState(() => _hovered = true),
      onExit: (_) => setState(() => _hovered = false),
      child: GestureDetector(
        onTap: widget.onTap,
        child: Container(
          padding: const EdgeInsets.symmetric(
            horizontal: ReiSpacing.s16,
            vertical: ReiSpacing.s12,
          ),
          decoration: BoxDecoration(
            color: active ? palette.surfaceHover : palette.canvas,
            borderRadius: BorderRadius.circular(ReiRadii.nav),
            border: Border.all(
              color: widget.selected ? palette.focus : palette.border,
              width: 1,
            ),
          ),
          child: Row(
            children: [
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      widget.entry.title,
                      style: ReiTypography.bodyStrong(palette.primary),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      widget.entry.subtitle,
                      style: ReiTypography.utilityNav(palette.secondary),
                    ),
                  ],
                ),
              ),
              if (widget.entry.capabilityId != null) ...[
                const SizedBox(width: ReiSpacing.s8),
                Text(
                  widget.entry.capabilityId!,
                  style: ReiTypography.mono(palette.secondary),
                ),
              ],
              if (widget.entry.tier != null) ...[
                const SizedBox(width: ReiSpacing.s8),
                ReiTag(text: widget.entry.tier!),
              ],
            ],
          ),
        ),
      ),
    );
  }
}
