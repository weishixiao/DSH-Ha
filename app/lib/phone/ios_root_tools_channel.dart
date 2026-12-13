// iOS jailbreak-only local root-tools channel. The native helper is the source
// of truth: requestedEnabled/enabled are user intent; available/elevated describe native facts.

import 'package:flutter/services.dart';

final class IosRootToolsStatus {
  const IosRootToolsStatus({
    this.requestedEnabled = false,
    this.enabled = false,
    this.available = false,
    this.paired = false,
    this.appUid,
    this.helperUid,
    this.helperAvailable = false,
    this.elevated = false,
    this.jailbreakRoot,
    this.reasonCode = 'ios_root_helper_missing',
    this.reason,
  });

  factory IosRootToolsStatus.fromMap(Map<Object?, Object?> map) {
    final enabled = map['enabled'] == true;
    final requested = map['requestedEnabled'];
    final appUid = map['appUid'];
    final helperUid = map['helperUid'];
    return IosRootToolsStatus(
      requestedEnabled: requested is bool ? requested : enabled,
      enabled: enabled,
      available: map['available'] == true,
      paired: map['paired'] == true,
      appUid: appUid is num ? appUid.toInt() : null,
      helperUid: helperUid is num ? helperUid.toInt() : null,
      helperAvailable: map['helperAvailable'] == true,
      elevated: map['elevated'] == true,
      jailbreakRoot: map['jailbreakRoot'] is String ? map['jailbreakRoot'] as String : null,
      reasonCode: map['reasonCode'] as String? ?? map['code'] as String? ?? 'ios_root_helper_missing',
      reason: map['reason'] is String ? map['reason'] as String : null,
    );
  }

  /// User's explicit persisted request, not proof that privileged access works.
  final bool requestedEnabled;

  /// Native persisted switch value. It never implies root access is available.
  final bool enabled;

  /// Native helper's computed capability, separate from the user request.
  final bool available;

  /// Native Keychain record present. Only helperAvailable confirms an identity response.
  final bool paired;
  final int? appUid;
  final int? helperUid;
  final bool helperAvailable;

  /// True only when the native helper reports both uid and euid 0.
  final bool elevated;
  final String? jailbreakRoot;
  final String reasonCode;
  final String? reason;
}

abstract interface class IosRootToolsApi {
  Future<IosRootToolsStatus?> getRootState();
  Future<IosRootToolsStatus?> setRootEnabled(bool enabled);
  Future<IosRootToolsStatus?> setRootPairingToken(String token);
}

final class IosRootToolsChannel implements IosRootToolsApi {
  const IosRootToolsChannel([this._methods = const MethodChannel('dsh/phone')]);

  final MethodChannel _methods;

  @override
  Future<IosRootToolsStatus?> getRootState() async {
    final value = await _methods.invokeMapMethod<Object?, Object?>('getRootState');
    return value == null ? null : IosRootToolsStatus.fromMap(value);
  }

  @override
  Future<IosRootToolsStatus?> setRootEnabled(bool enabled) async {
    final value = await _methods.invokeMapMethod<Object?, Object?>('setRootEnabled', {'enabled': enabled});
    return value == null ? null : IosRootToolsStatus.fromMap(value);
  }

  @override
  Future<IosRootToolsStatus?> setRootPairingToken(String token) async {
    final value = await _methods.invokeMapMethod<Object?, Object?>('setRootPairingToken', {'token': token});
    return value == null ? null : IosRootToolsStatus.fromMap(value);
  }
}
