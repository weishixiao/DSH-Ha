// iOS jailbreak root tools: one Dart owner for the user's explicit setting and
// the native helper's independently verified capability. No engine/remote RPC.

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../phone/ios_root_tools_channel.dart';
import 'android_features.dart';
import 'hosts_state.dart';

final iosRootToolsApiProvider = Provider<IosRootToolsApi?>((ref) {
  if (kIsWeb || ref.watch(operatingSystemProvider) != 'ios') return null;
  return const IosRootToolsChannel();
});

final iosRootToolsProvider = NotifierProvider<IosRootToolsController, IosRootToolsView>(IosRootToolsController.new);

final class IosRootToolsView {
  const IosRootToolsView({this.status, this.loading = false, this.saving = false, this.failed = false, this.errorCode});

  final String? errorCode;

  final IosRootToolsStatus? status;
  final bool loading;
  final bool saving;
  final bool failed;
}

class IosRootToolsController extends Notifier<IosRootToolsView> {
  IosRootToolsApi? get _api => ref.read(iosRootToolsApiProvider);
  int _revision = 0;

  @override
  IosRootToolsView build() {
    ref.watch(iosRootToolsApiProvider);
    unawaited(Future<void>.microtask(refresh));
    return const IosRootToolsView(loading: true);
  }

  Future<void> refresh() async {
    if (!ref.mounted) return;
    final api = _api;
    if (api == null || state.saving) return;
    final revision = ++_revision;
    state = IosRootToolsView(status: state.status, loading: true);
    try {
      final status = await api.getRootState();
      if (!ref.mounted || revision != _revision) return;
      state = IosRootToolsView(status: status ?? state.status, failed: status == null);
    } on PlatformException catch (error) {
      if (ref.mounted && revision == _revision) {
        state = IosRootToolsView(status: state.status, failed: true, errorCode: error.code);
      }
    } on MissingPluginException {
      if (ref.mounted && revision == _revision) {
        state = IosRootToolsView(status: state.status, failed: true);
      }
    }
  }

  Future<bool> setEnabled(bool enabled) =>
      _write((api) => api.setRootEnabled(enabled), (status) => status.requestedEnabled == enabled);

  /// The token lives only in the input/channel call; native owns Keychain storage.
  Future<bool> setPairingToken(String token) =>
      _write((api) => api.setRootPairingToken(token), (status) => status.paired == token.isNotEmpty);

  Future<bool> _write(
    Future<IosRootToolsStatus?> Function(IosRootToolsApi api) call,
    bool Function(IosRootToolsStatus status) accepted,
  ) async {
    final api = _api;
    if (api == null || state.saving || !ref.read(activeHostProvider).isLocal) {
      return false;
    }
    // A read issued before this explicit write must not restore the old switch.
    ++_revision;
    state = IosRootToolsView(status: state.status, saving: true);
    try {
      final status = await call(api);
      final ok = status != null && accepted(status);
      if (!ref.mounted) return ok;
      state = IosRootToolsView(status: status ?? state.status, failed: !ok);
      return ok;
    } on PlatformException catch (error) {
      if (ref.mounted) {
        state = IosRootToolsView(status: state.status, failed: true, errorCode: error.code);
      }
      return false;
    } on MissingPluginException {
      if (ref.mounted) {
        state = IosRootToolsView(status: state.status, failed: true);
      }
      return false;
    }
  }
}
