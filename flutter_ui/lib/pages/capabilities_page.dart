import 'package:flutter/material.dart';

import 'package:rei_ui/bridge/protocol.dart';
import 'package:rei_ui/theme/rei_tokens.dart';
import 'package:rei_ui/widgets/command_palette.dart';
import 'package:rei_ui/widgets/rei_components.dart';

class CapabilitiesPage extends StatelessWidget {
  const CapabilitiesPage({
    super.key,
    required this.capabilities,
    required this.onTryCapability,
  });

  final List<CapabilitySpecItem> capabilities;
  final ValueChanged<String> onTryCapability;

  @override
  Widget build(BuildContext context) {
    final palette = ReiPalette.of(context);
    return ReiPageScaffold(
      title: 'Capabilities',
      subtitle:
          'Everything Rei can do on this device, and how much trust each action needs.',
      children: [
        if (capabilities.isEmpty)
          const ReiEmptyState(
            iconAsset: 'assets/icons/capabilities.svg',
            title: 'No capabilities loaded',
            body:
                'Registered capabilities from core will appear here once connected.',
          )
        else
          LayoutBuilder(
            builder: (context, constraints) {
              final twoCols = constraints.maxWidth > 760;
              final itemWidth = twoCols
                  ? (constraints.maxWidth - ReiSpacing.s12) / 2
                  : constraints.maxWidth;

              return Wrap(
                spacing: ReiSpacing.s12,
                runSpacing: ReiSpacing.s12,
                children: [
                  for (final cap in capabilities)
                    SizedBox(
                      width: itemWidth,
                      child: ReiSurfaceCard(
                        hoverable: true,
                        onTap: () =>
                            onTryCapability(examplePhraseForCapability(cap.id)),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              cap.summary,
                              style:
                                  ReiTypography.productLabel(palette.primary),
                            ),
                            const SizedBox(height: ReiSpacing.s6),
                            Text(
                              cap.id,
                              style: ReiTypography.mono(palette.secondary),
                            ),
                            const SizedBox(height: ReiSpacing.s12),
                            Row(
                              children: [
                                ReiTag(
                                  text: cap.tierLabel,
                                  dot: true,
                                  dotColor: cap.isHighRisk
                                      ? palette.error
                                      : palette.secondary,
                                ),
                                const SizedBox(width: ReiSpacing.s8),
                                ReiTag(
                                  text: cap.network
                                      ? 'Uses network'
                                      : 'On-device',
                                ),
                                const Spacer(),
                                Text(
                                  'Try →',
                                  style: ReiTypography.utilityNav(
                                    palette.tertiary,
                                  ),
                                ),
                              ],
                            ),
                          ],
                        ),
                      ),
                    ),
                ],
              );
            },
          ),
      ],
    );
  }
}
