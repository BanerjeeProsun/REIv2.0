import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class MemoryPage extends StatelessWidget {
  const MemoryPage({
    super.key,
    required this.memories,
    required this.onRefresh,
    required this.onDelete,
  });

  final List<MemoryItem> memories;
  final VoidCallback onRefresh;
  final ValueChanged<String> onDelete;

  String _formatDate(int epochSeconds) {
    if (epochSeconds <= 0) return '';
    final dt = DateTime.fromMillisecondsSinceEpoch(epochSeconds * 1000);
    String pad(int n) => n.toString().padLeft(2, '0');
    return '${dt.year}-${pad(dt.month)}-${pad(dt.day)} '
        '${pad(dt.hour)}:${pad(dt.minute)}:${pad(dt.second)}';
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return ReiPageScaffold(
      title: 'Memory',
      subtitle: 'What Rei remembers about you, encrypted on this device.',
      actions: [
        ReiPillButton(
          label: 'Refresh',
          iconAsset: 'assets/icons/refresh.svg',
          small: true,
          onPressed: onRefresh,
        ),
      ],
      children: [
        if (memories.isEmpty)
          const ReiEmptyState(
            iconAsset: 'assets/icons/memory.svg',
            title: 'No memories yet',
            body: 'Ask Rei to remember something and it will appear here.',
          )
        else
          for (final mem in memories)
            ReiSurfaceCard(
              hoverable: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      ReiTag(text: mem.kind, ink: palette.primary),
                      const SizedBox(width: ReiSpacing.s8),
                      ReiTag(text: mem.dataClass),
                      if (mem.tainted) ...[
                        const SizedBox(width: ReiSpacing.s8),
                        ReiTag(
                          text: 'Untrusted',
                          dot: true,
                          dotColor: palette.error,
                          ink: palette.error,
                        ),
                      ],
                      const Spacer(),
                      Text(
                        _formatDate(mem.createdAt),
                        style: ReiTypography.utilityNav(palette.secondary),
                      ),
                      const SizedBox(width: ReiSpacing.s10),
                      ReiPillButton(
                        label: 'Delete',
                        small: true,
                        variant: ReiButtonVariant.ghost,
                        onPressed: () => onDelete(mem.id),
                      ),
                    ],
                  ),
                  const SizedBox(height: ReiSpacing.s12),
                  Text(
                    mem.display.isNotEmpty ? mem.display : '${mem.content}',
                    style: ReiTypography.reading(palette.primary),
                  ),
                ],
              ),
            ),
      ],
    );
  }
}
