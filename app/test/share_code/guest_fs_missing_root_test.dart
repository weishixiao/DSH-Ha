import 'dart:io';

import 'package:dsh_app/share_code/guest_fs.dart';
import 'package:flutter_test/flutter_test.dart';

import 'support/fake_engine.dart';

class _DeniedDirectory implements Directory {
  @override
  List<FileSystemEntity> listSync({bool recursive = false, bool followLinks = true}) =>
      throw const FileSystemException('access denied', 'skills', OSError('access denied', 5));

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _DeniedGuestFs extends GuestFs {
  _DeniedGuestFs() : super(Directory.systemTemp);

  @override
  Directory dir(String guestPath) => _DeniedDirectory();
}

void main() {
  test('a missing skills parent is an absent skill on the actual filesystem', () {
    final fs = tempGuest();
    addTearDown(() => fs.root.parent.deleteSync(recursive: true));
    expect(fs.dir(GuestFs.skillsRoot).existsSync(), isFalse);
    expect(fs.readSkillForImport('weekly'), isNull);
  });

  test('access denied still propagates instead of treating the skill as absent', () {
    expect(
      () => _DeniedGuestFs().readSkillForImport('weekly'),
      throwsA(isA<FileSystemException>().having((e) => e.osError?.errorCode, 'error code', 5)),
    );
  });
}
