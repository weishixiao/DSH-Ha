import 'dart:async';

import 'package:dsh_app/phone/ios_root_tools_channel.dart';
import 'package:dsh_app/state/android_features.dart';
import 'package:dsh_app/state/hosts_state.dart';
import 'package:dsh_app/state/ios_root_tools_state.dart';
import 'package:dsh_app/ui/phone/ios_root_tools_section.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../shell/golden_harness.dart';
import 'support.dart';

const _methods = MethodChannel('dsh/phone');

Map<String, Object?> _root({
  bool requested = false,
  bool enabled = false,
  bool available = false,
  bool helperAvailable = false,
  int appUid = 501,
  int? helperUid,
  bool elevated = false,
  String? jailbreakRoot,
  String reasonCode = 'disabled',
  String? reason,
}) => {
  'schema': 1,
  'requestedEnabled': requested,
  'enabled': enabled,
  'available': available,
  'appUid': appUid,
  'helperAvailable': helperAvailable,
  'helperUid': helperUid,
  'elevated': elevated,
  'jailbreakRoot': jailbreakRoot,
  'reasonCode': reasonCode,
  'reason': reason,
};

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('status keeps explicit request separate from native helper elevation', () {
    final unprivileged = IosRootToolsStatus.fromMap(
      _root(
        requested: true,
        enabled: true,
        helperAvailable: true,
        helperUid: 501,
        reasonCode: 'ios_root_helper_not_root',
      ),
    );
    expect(unprivileged.requestedEnabled, isTrue);
    expect(unprivileged.enabled, isTrue);
    expect(unprivileged.available, isFalse);
    expect(unprivileged.elevated, isFalse);
    expect(unprivileged.helperUid, 501);
    expect(unprivileged.appUid, 501);

    final root = IosRootToolsStatus.fromMap(
      _root(
        requested: true,
        enabled: true,
        available: true,
        helperAvailable: true,
        helperUid: 0,
        elevated: true,
        jailbreakRoot: '/var/jb',
        reasonCode: 'available',
      ),
    );
    expect(root.requestedEnabled, isTrue);
    expect(root.available, isTrue);
    expect(root.elevated, isTrue);
    expect(root.jailbreakRoot, '/var/jb');

    final oldNativeMap = _root(enabled: true)..remove('requestedEnabled');
    final oldNative = IosRootToolsStatus.fromMap(oldNativeMap);
    expect(oldNative.requestedEnabled, isTrue, reason: 'ABI fallback keeps enabled as explicit intent');
    expect(oldNative.elevated, isFalse);
  });

  group('iOS root tools channel', () {
    late Map<String, Object?> status;
    late List<MethodCall> calls;

    setUp(() {
      status = _root(reasonCode: 'ios_root_helper_missing');
      calls = [];
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_methods, (
        call,
      ) async {
        calls.add(call);
        if (call.method == 'setRootEnabled') {
          final enabled = (call.arguments as Map)['enabled'] == true;
          status = _root(
            requested: enabled,
            enabled: enabled,
            available: false,
            helperAvailable: true,
            helperUid: 501,
            reasonCode: 'ios_root_helper_not_root',
          );
        }
        return status;
      });
    });

    tearDown(() {
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(_methods, null);
    });

    test('uses the shared dsh/phone ABI and reads native facts', () async {
      final api = IosRootToolsChannel();
      final result = await api.getRootState();
      expect(calls.single.method, 'getRootState');
      expect(result?.reasonCode, 'ios_root_helper_missing');
      expect(result?.elevated, isFalse);
    });

    test('pairing uses a one-way token setter and clearing sends an empty value', () async {
      const token = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
      final api = IosRootToolsChannel();
      await api.setRootPairingToken(token);
      expect(calls.single.method, 'setRootPairingToken');
      expect(calls.single.arguments, {'token': token});
      await api.setRootPairingToken('');
      expect(calls.last.arguments, {'token': ''});
    });

    test('writes only the explicit setting and reads back real readiness', () async {
      final api = IosRootToolsChannel();
      final result = await api.setRootEnabled(true);
      expect(calls.single.method, 'setRootEnabled');
      expect(calls.single.arguments, {'enabled': true});
      expect(result?.requestedEnabled, isTrue);
      expect(result?.enabled, isTrue);
      expect(result?.available, isFalse);
      expect(result?.elevated, isFalse);
      expect(result?.reasonCode, 'ios_root_helper_not_root');
    });
  });

  group('provider', () {
    test('is absent on Android and HarmonyOS', () {
      final android = ProviderContainer(overrides: [operatingSystemProvider.overrideWithValue('android')]);
      final ohos = ProviderContainer(overrides: [operatingSystemProvider.overrideWithValue('ohos')]);
      addTearDown(android.dispose);
      addTearDown(ohos.dispose);
      expect(android.read(iosRootToolsApiProvider), isNull);
      expect(ohos.read(iosRootToolsApiProvider), isNull);
    });

    test('native errors retain the last known request and expose a refresh path', () async {
      final api = _FakeRootApi(_root(requested: true, enabled: true));
      final container = ProviderContainer(
        overrides: [
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => FixedActiveHost(HostRef.local)),
        ],
      );
      addTearDown(container.dispose);
      container.read(iosRootToolsProvider);
      await Future<void>.delayed(Duration.zero);
      api.readError = PlatformException(code: 'ios_root_ipc_denied');
      await container.read(iosRootToolsProvider.notifier).refresh();
      expect(container.read(iosRootToolsProvider).failed, isTrue);
      expect(container.read(iosRootToolsProvider).status?.requestedEnabled, isTrue);
      api.readError = null;
      await container.read(iosRootToolsProvider.notifier).refresh();
      expect(container.read(iosRootToolsProvider).failed, isFalse);
    });

    test('an old read cannot restore the switch after an explicit change', () async {
      final api = _FakeRootApi(_root());
      final container = ProviderContainer(
        overrides: [
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => FixedActiveHost(HostRef.local)),
        ],
      );
      addTearDown(container.dispose);
      container.read(iosRootToolsProvider);
      await Future<void>.delayed(Duration.zero);
      final stale = Completer<IosRootToolsStatus?>();
      api.nextRead = stale.future;
      final pending = container.read(iosRootToolsProvider.notifier).refresh();
      expect(await container.read(iosRootToolsProvider.notifier).setEnabled(true), isTrue);
      stale.complete(IosRootToolsStatus.fromMap(_root()));
      await pending;
      expect(container.read(iosRootToolsProvider).status?.requestedEnabled, isTrue);
    });

    test('a selected remote host cannot enable the local tools', () async {
      final api = _FakeRootApi(_root());
      final container = ProviderContainer(
        overrides: [
          operatingSystemProvider.overrideWithValue('ios'),
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => _RemoteHost()),
        ],
      );
      addTearDown(container.dispose);
      container.read(iosRootToolsProvider);
      await container.read(iosRootToolsProvider.notifier).refresh();
      expect(await container.read(iosRootToolsProvider.notifier).setEnabled(true), isFalse);
      expect(api.setCalls, isEmpty);
    });
  });

  testWidgets('switch shows explicit request, keeps root readiness separate and sends native request', (tester) async {
    final api = _FakeRootApi(
      _root(
        requested: true,
        enabled: true,
        helperAvailable: true,
        helperUid: 501,
        reasonCode: 'ios_root_helper_not_root',
        reason: 'Helper is not root',
      ),
    );

    await tester.pumpWidget(
      goldenApp(
        brightness: Brightness.light,
        home: const Scaffold(
          body: IosRootToolsSection(
            view: IosRootToolsView(
              status: IosRootToolsStatus(
                requestedEnabled: true,
                enabled: true,
                paired: true,
                helperAvailable: true,
                helperUid: 501,
                reasonCode: 'ios_root_helper_not_root',
                reason: 'Helper is not root',
              ),
            ),
            localHost: true,
          ),
        ),
        overrides: [
          operatingSystemProvider.overrideWithValue('ios'),
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => FixedActiveHost(HostRef.local)),
        ],
      ),
    );
    await tester.pump();
    final control = find.byKey(const ValueKey('ios-root-tools-switch'));
    expect(tester.widget<Switch>(control).value, isTrue);
    expect(find.text('已启用，尚无 Root 权限'), findsOneWidget);
    expect(find.text('Helper is not root'), findsOneWidget);
    // The section itself never inferred elevation from the switch's value.
    expect(find.text('App UID：— · Helper UID：501 · Helper：可用 · 已提权：否'), findsOneWidget);

    await tester.tap(control);
    await tester.pump();
    expect(api.setCalls, [false]);
  });

  testWidgets('pairing input is obscured and accepts only a complete lowercase hex secret', (tester) async {
    usePhoneSurface(tester);
    final api = _FakeRootApi(_root());
    await tester.pumpWidget(
      goldenApp(
        brightness: Brightness.light,
        home: const Scaffold(
          body: SingleChildScrollView(
            child: IosRootToolsSection(view: IosRootToolsView(status: IosRootToolsStatus()), localHost: true),
          ),
        ),
        overrides: [
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => FixedActiveHost(HostRef.local)),
        ],
      ),
    );
    await tester.tap(find.text('请先配对 Root Helper'));
    await tester.pumpAndSettle();
    final input = find.byKey(const ValueKey('ios-root-pairing-input'));
    final field = tester.widget<TextField>(input);
    expect(field.obscureText, isTrue);
    expect(field.autocorrect, isFalse);
    expect(field.enableSuggestions, isFalse);
    final save = find.widgetWithText(TextButton, '保存配对密钥');
    await tester.enterText(input, 'ABC');
    await tester.pump();
    expect(tester.widget<TextButton>(save).onPressed, isNull);
    const token = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
    await tester.enterText(input, token);
    await tester.pump();
    expect(tester.widget<TextButton>(save).onPressed, isNotNull);
    await tester.tap(save);
    await tester.pumpAndSettle();
    expect(api.pairingCalls, [token]);
    expect(find.byKey(const ValueKey('ios-root-pairing-input')), findsNothing);
  });

  testWidgets('saved key stays unverified until an identity response, even after editing', (tester) async {
    usePhoneSurface(tester);
    final api = _FakeRootApi(_root(requested: true, enabled: true, reasonCode: 'ERR_IOS_ROOT_AUTH')..['paired'] = true);
    await tester.pumpWidget(
      goldenApp(
        brightness: Brightness.light,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Consumer(
              builder: (_, ref, _) => IosRootToolsSection(view: ref.watch(iosRootToolsProvider), localHost: true),
            ),
          ),
        ),
        overrides: [
          iosRootToolsApiProvider.overrideWithValue(api),
          activeHostProvider.overrideWith(() => FixedActiveHost(HostRef.local)),
        ],
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('已配对'), findsNothing);
    expect(find.text('已保存 · 未验证'), findsOneWidget);
    expect(find.text('清除配对密钥'), findsOneWidget);
    expect(find.textContaining('Helper：不可用'), findsOneWidget);
    expect(find.text('ERR_IOS_ROOT_AUTH'), findsOneWidget);
    await tester.tap(find.text('编辑'));
    await tester.pumpAndSettle();
    final input = find.byKey(const ValueKey('ios-root-pairing-input'));
    expect(tester.widget<TextField>(input).controller!.text, isEmpty);
    await tester.enterText(input, 'a' * 64);
    await tester.pump();
    await tester.tap(find.text('保存配对密钥'));
    await tester.pumpAndSettle();
    expect(api.pairingCalls, ['a' * 64]);
    expect(find.text('已保存 · 未验证'), findsOneWidget);
    expect(find.text('已配对'), findsNothing);
    expect(find.text('ERR_IOS_ROOT_AUTH'), findsOneWidget);

    Future<void> refresh() async {
      final button = find.text('刷新状态');
      await tester.ensureVisible(button);
      await tester.tap(button);
      await tester.pumpAndSettle();
    }

    api.current.addAll(
      _root(
        requested: true,
        enabled: true,
        helperAvailable: true,
        helperUid: 501,
        reasonCode: 'ios_root_helper_not_root',
      ),
    );
    await refresh();
    expect(find.text('已配对'), findsOneWidget);
    expect(find.text('已就绪'), findsNothing);
    expect(find.text('ERR_IOS_ROOT_AUTH'), findsNothing);
    api.current.addAll({'helperUid': 0, 'elevated': true, 'available': true, 'reasonCode': 'available'});
    api.current.remove('paired');
    await refresh();
    expect(find.text('读取或更新 Root 状态失败'), findsOneWidget);
    expect(find.textContaining('已提权：是'), findsNothing);
    expect(find.text('已就绪'), findsNothing);
    api.current['paired'] = true;
    await refresh();
    expect(find.text('已就绪'), findsOneWidget);
    final pending = Completer<IosRootToolsStatus?>();
    api.nextRead = pending.future;
    await tester.tap(find.text('刷新状态'));
    await tester.pump();
    final control = find.byKey(const ValueKey('ios-root-tools-switch'));
    expect(tester.widget<Switch>(control).value, isTrue);
    expect(tester.widget<Switch>(control).onChanged, isNull);
    expect(find.text('已配对'), findsNothing);
    expect(find.text('已就绪'), findsNothing);
    pending.complete(null);
    await tester.pumpAndSettle();
    expect(tester.widget<Switch>(control).value, isTrue);
    expect(find.text('读取或更新 Root 状态失败'), findsOneWidget);
    await refresh();
    expect(find.text('已就绪'), findsOneWidget);
    api.readError = PlatformException(code: 'ios_root_ipc_denied');
    await refresh();
    expect(tester.widget<Switch>(control).value, isTrue);
    expect(find.text('已配对'), findsNothing);
    expect(find.text('已就绪'), findsNothing);
    expect(find.textContaining('已提权：是'), findsNothing);
    expect(find.text('ios_root_ipc_denied'), findsOneWidget);

    api.readError = null;
    await refresh();
    expect(find.text('ios_root_ipc_denied'), findsNothing);
    final clear = find.text('清除配对密钥');
    api.pairingError = PlatformException(code: 'ios_root_pairing_unavailable', message: 'private details');
    await tester.ensureVisible(clear);
    await tester.tap(clear);
    await tester.pumpAndSettle();
    expect(find.text('ios_root_pairing_unavailable'), findsOneWidget);
    expect(find.textContaining('private details'), findsNothing);
    expect(find.text('已就绪'), findsNothing);
    api.pairingError = null;
    await refresh();
    expect(find.text('ios_root_pairing_unavailable'), findsNothing);
    await tester.ensureVisible(clear);
    await tester.tap(clear);
    await tester.pumpAndSettle();
    expect(api.pairingCalls.last, isEmpty);
    expect(clear, findsNothing);
    expect(find.text('请先配对 Root Helper'), findsOneWidget);
    expect(find.text('已就绪'), findsNothing);
  });

  testWidgets('remote host disables the explicit switch', (tester) async {
    await tester.pumpWidget(
      goldenApp(
        brightness: Brightness.light,
        home: const Scaffold(
          body: IosRootToolsSection(view: IosRootToolsView(status: IosRootToolsStatus()), localHost: false),
        ),
      ),
    );
    expect(tester.widget<Switch>(find.byKey(const ValueKey('ios-root-tools-switch'))).onChanged, isNull);
    expect(find.textContaining('不会向远程主机开放'), findsWidgets);
  });
}

class _FakeRootApi implements IosRootToolsApi {
  _FakeRootApi(this.current);
  final Map<String, Object?> current;
  final setCalls = <bool>[];
  final pairingCalls = <String>[];
  Object? readError;
  PlatformException? pairingError;
  Future<IosRootToolsStatus?>? nextRead;

  @override
  Future<IosRootToolsStatus?> getRootState() async {
    if (readError case final error?) throw error;
    if (nextRead case final pending?) {
      nextRead = null;
      return pending;
    }
    return IosRootToolsStatus.fromMap(current);
  }

  @override
  Future<IosRootToolsStatus?> setRootEnabled(bool enabled) async {
    setCalls.add(enabled);
    return IosRootToolsStatus.fromMap({...current, 'requestedEnabled': enabled, 'enabled': enabled});
  }

  @override
  Future<IosRootToolsStatus?> setRootPairingToken(String token) async {
    pairingCalls.add(token);
    if (pairingError case final error?) throw error;
    if (token.isEmpty) {
      current.addAll(
        _root(
          requested: current['requestedEnabled'] == true,
          enabled: current['enabled'] == true,
          reasonCode: 'ios_root_pairing_required',
        ),
      );
    }
    current['paired'] = token.isNotEmpty;
    return IosRootToolsStatus.fromMap(current);
  }
}

class _RemoteHost extends ActiveHostController {
  @override
  HostRef build() => const HostRef.ssh('lab');
}
