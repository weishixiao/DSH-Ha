// The only UI for locally available iOS jailbreak root file tools. The switch
// reflects the user's persisted request; readiness is displayed independently.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../l10n/l10n.dart';
import '../../state/ios_root_tools_state.dart';
import '../common/app_dialog.dart';
import '../common/list_page_row.dart';
import '../theme/app_icons.dart';

class IosRootToolsSection extends ConsumerWidget {
  const IosRootToolsSection({super.key, required this.view, required this.localHost});

  final IosRootToolsView view;
  final bool localHost;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    // A failed refresh keeps the previous switch setting, not proof of identity.
    final busy = view.loading || view.saving;
    final snapshot = view.status;
    final inconsistent = snapshot != null && !snapshot.paired && snapshot.helperAvailable;
    final status = view.failed || busy || inconsistent ? null : snapshot;
    final saved = status?.paired == true;
    final ready = status != null && status.enabled && status.helperAvailable && status.available && status.elevated;
    final pairingTitle = status == null
        ? l10n.iosRootPairingTitle
        : !saved
        ? l10n.iosRootPairingRequired
        : status.helperAvailable
        ? l10n.iosRootPaired
        : l10n.mediaConfigKeySaved;
    final canEdit = localHost && !busy;
    final subtitle = busy
        ? l10n.phoneControlReadingEllipsis
        : status == null
        ? l10n.iosRootFailed
        : ready
        ? l10n.iosRootReady
        : status.requestedEnabled
        ? l10n.iosRootUnavailable
        : l10n.iosRootDisabled;

    return ListPageCard(
      title: l10n.iosRootTitle,
      children: [
        ListPageRow(
          icon: ready ? AppIcons.verified : AppIcons.permissions,
          title: l10n.iosRootTitle,
          subtitle: l10n.iosRootDescription,
          subtitleMaxLines: 4,
          trailing: Switch.adaptive(
            key: const ValueKey('ios-root-tools-switch'),
            value: view.status?.requestedEnabled ?? false,
            onChanged: canEdit && view.status != null
                ? (enabled) => unawaited(_setEnabled(context, ref, enabled))
                : null,
          ),
        ),
        ListPageRow(
          key: const ValueKey('ios-root-tools-status'),
          icon: ready ? AppIcons.verified : AppIcons.warning,
          title: subtitle,
          subtitle: status == null
              ? null
              : AppLocale.isEnglish
              ? 'App UID: ${status.appUid ?? '—'} · Helper UID: ${status.helperUid ?? '—'} · '
                    'helper: ${status.helperAvailable ? 'available' : l10n.phoneDecisionUnavailable} · '
                    'elevated: ${status.elevated ? 'yes' : 'no'}'
              : 'App UID：${status.appUid ?? '—'} · Helper UID：${status.helperUid ?? '—'} · '
                    'Helper：${status.helperAvailable ? '可用' : l10n.phoneDecisionUnavailable} · '
                    '已提权：${status.elevated ? '是' : '否'}',
          subtitleMaxLines: 3,
        ),
        ListPageRow(
          icon: AppIcons.apiKey,
          title: pairingTitle,
          meta: canEdit && saved ? l10n.commonEdit : null,
          subtitle: l10n.iosRootPairingHint,
          subtitleMaxLines: 4,
          onTap: canEdit ? () => unawaited(_pair(context, ref)) : null,
        ),
        if (saved)
          ListPageRow(
            icon: AppIcons.delete,
            title: l10n.iosRootPairingClear,
            onTap: canEdit ? () => unawaited(ref.read(iosRootToolsProvider.notifier).setPairingToken('')) : null,
          ),
        if (busy)
          const ListPageRow(
            leading: SizedBox.square(
              dimension: 18,
              child: CircularProgressIndicator(strokeWidth: 2, strokeCap: StrokeCap.round),
            ),
            title: '…',
          ),
        if (!localHost) ListPageRow(icon: AppIcons.remoteHost, title: l10n.iosRootDescription, subtitleMaxLines: 4),
        if (view.errorCode case final code? when code.isNotEmpty)
          ListPageRow(icon: AppIcons.warning, title: code, titleMaxLines: 2)
        else if (status?.reason case final reason? when reason.isNotEmpty)
          ListPageRow(icon: AppIcons.warning, title: reason, subtitle: status!.reasonCode, subtitleMaxLines: 2)
        else if (status != null && status.enabled && !ready && status.reasonCode.isNotEmpty)
          ListPageRow(icon: AppIcons.warning, title: status.reasonCode, titleMaxLines: 2),
        ListPageRow(
          icon: AppIcons.refresh,
          title: l10n.iosRootRefresh,
          onTap: busy ? null : () => unawaited(ref.read(iosRootToolsProvider.notifier).refresh()),
        ),
      ],
    );
  }

  Future<void> _pair(BuildContext context, WidgetRef ref) async {
    final token = await showAppDialog<String>(context: context, builder: (_) => const _RootPairingDialog());
    if (token == null || !context.mounted) return;
    final ok = await ref.read(iosRootToolsProvider.notifier).setPairingToken(token);
    if (ok || !context.mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(context.l10n.iosRootFailed)));
  }

  Future<void> _setEnabled(BuildContext context, WidgetRef ref, bool enabled) async {
    final ok = await ref.read(iosRootToolsProvider.notifier).setEnabled(enabled);
    if (ok || !context.mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(context.l10n.iosRootFailed)));
  }
}

class _RootPairingDialog extends StatefulWidget {
  const _RootPairingDialog();

  @override
  State<_RootPairingDialog> createState() => _RootPairingDialogState();
}

class _RootPairingDialogState extends State<_RootPairingDialog> {
  final _controller = TextEditingController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: Text(context.l10n.iosRootPairingTitle),
    content: TextField(
      key: const ValueKey('ios-root-pairing-input'),
      controller: _controller,
      obscureText: true,
      autocorrect: false,
      enableSuggestions: false,
      smartDashesType: SmartDashesType.disabled,
      smartQuotesType: SmartQuotesType.disabled,
      maxLength: 64,
      onChanged: (_) => setState(() {}),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: Text(context.l10n.commonCancel)),
      TextButton(
        onPressed: RegExp(r'^[0-9a-f]{64}$').hasMatch(_controller.text)
            ? () => Navigator.pop(context, _controller.text)
            : null,
        child: Text(context.l10n.iosRootPairingSave),
      ),
    ],
  );
}
