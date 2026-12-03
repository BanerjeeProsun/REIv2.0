import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class ActivityPage extends StatefulWidget {
  const ActivityPage({
    super.key,
    required this.activities,
  });

  final List<ActivityEntry> activities;

  @override
  State<ActivityPage> createState() => _ActivityPageState();
}

class _ActivityPageState extends State<ActivityPage> {
  int _filterIndex = 0;

  static const _filters = ['All', 'Allowed', 'Confirm', 'Blocked'];

  List<ActivityEntry> get _filtered {
    return switch (_filterIndex) {
      1 => widget.activities
          .where((a) =>
              a.status?.toLowerCase() == 'allow' ||
              a.status?.toLowerCase() == 'success')
          .toList(),
      2 => widget.activities
          .where((a) => a.status?.toLowerCase() == 'confirm')
          .toList(),
      3 => widget.activities
          .where((a) =>
              a.status?.toLowerCase() == 'deny' ||
              a.status?.toLowerCase() == 'error')
          .toList(),
      _ => widget.activities,
    };
  }

  String _formatTs(double ts) {
    if (ts <= 0) return '';
    final dt = DateTime.fromMillisecondsSinceEpoch((ts * 1000).round());
    final hh = dt.hour.toString().padLeft(2, '0');
    final mm = dt.minute.toString().padLeft(2, '0');
    final ss = dt.second.toString().padLeft(2, '0');
    return '$hh:$mm:$ss';
  }

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    final items = _filtered;

    return ReiPageScaffold(
      title: 'Activity',
      subtitle: 'A live, auditable record of every action Rei takes.',
      actions: [
        ReiSegmentedControl(
          options: _filters,
          segmentWidth: 84,
          currentIndex: _filterIndex,
          onSelected: (i) => setState(() => _filterIndex = i),
        ),
      ],
      children: [
        if (items.isEmpty)
          const ReiEmptyState(
            iconAsset: 'assets/icons/activity.svg',
            title: 'No activity recorded yet',
            body:
                'Every decision, confirmation, and capability execution from the audit log will stream here.',
          )
        else
          for (final entry in items)
            ReiSurfaceCard(
              hoverable: true,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      ReiTag(
                        text: entry.stage,
                        ink: palette.primary,
                      ),
                      if (entry.status != null && entry.status!.isNotEmpty) ...[
                        const SizedBox(width: ReiSpacing.s8),
                        ReiTag(
                          text: entry.status!,
                          dot: true,
                          dotColor: (entry.status == 'deny' ||
                                  entry.status == 'error')
                              ? palette.error
                              : palette.primary,
                        ),
                      ],
                      if (entry.capability != null &&
                          entry.capability!.isNotEmpty) ...[
                        const SizedBox(width: ReiSpacing.s8),
                        Text(
                          entry.capability!,
                          style: ReiTypography.mono(palette.secondary),
                        ),
                      ],
                      const Spacer(),
                      Text(
                        _formatTs(entry.ts),
                        style: ReiTypography.utilityNav(palette.secondary),
                      ),
                    ],
                  ),
                  if (entry.summary != null && entry.summary!.isNotEmpty) ...[
                    const SizedBox(height: ReiSpacing.s10),
                    Text(
                      entry.summary!,
                      style: ReiTypography.reading(palette.primary),
                    ),
                  ],
                  if (entry.details.isNotEmpty) ...[
                    const SizedBox(height: ReiSpacing.s8),
                    Text(
                      entry.details.entries
                          .map((e) => '${e.key}: ${e.value}')
                          .join(' · '),
                      style: ReiTypography.mono(palette.secondary),
                    ),
                  ],
                ],
              ),
            ),
      ],
    );
  }
}
