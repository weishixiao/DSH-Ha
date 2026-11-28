// DSH-Ha optional jailbreak helper. This daemon must already run as root.
// It neither installs a jailbreak nor obtains privileges from entitlements.
#import <Foundation/Foundation.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <sys/wait.h>
// proc_pidpath is resolved at runtime: some public iOS SDKs omit libproc.h.
#ifndef PROC_PIDPATHINFO_MAXSIZE
#define PROC_PIDPATHINFO_MAXSIZE 4096
#endif
#include <dlfcn.h>
#include <spawn.h>
#include <poll.h>
#include <fcntl.h>
#include <signal.h>
#include <unistd.h>
#include <errno.h>
#include <CommonCrypto/CommonHMAC.h>
#include <CommonCrypto/CommonDigest.h>
#include <math.h>

static const NSUInteger MaxBytes = 65536;
static NSString *AllowedExecutable;
static NSString *JailbreakRoot;
static NSData *ClientSecret;
static NSMutableDictionary<NSString *, NSNumber *> *UsedRequests;
static NSData *hexData(NSString *hex) {
  if (hex.length != 64 || [hex rangeOfCharacterFromSet:[[NSCharacterSet characterSetWithCharactersInString:@"0123456789abcdef"] invertedSet]].location != NSNotFound) return nil;
  unsigned char bytes[32];
  for (NSUInteger i = 0; i < 32; i++) { unsigned value; sscanf([[hex substringWithRange:NSMakeRange(i * 2, 2)] UTF8String], "%2x", &value); bytes[i] = value; }
  return [NSData dataWithBytes:bytes length:32];
}
static NSDictionary *authenticate(NSDictionary *envelope) {
  if (![envelope[@"payload"] isKindOfClass:NSString.class] || ![envelope[@"mac"] isKindOfClass:NSString.class]) return nil;
  NSData *payload = [[NSData alloc] initWithBase64EncodedString:envelope[@"payload"] options:0], *signature = hexData(envelope[@"mac"]);
  if (!payload || !signature) return nil;
  unsigned char mac[CC_SHA256_DIGEST_LENGTH]; CCHmac(kCCHmacAlgSHA256, ClientSecret.bytes, ClientSecret.length, payload.bytes, payload.length, mac);
  const unsigned char *expected = signature.bytes; unsigned mismatch = 0;
  for (NSUInteger i = 0; i < sizeof(mac); i++) mismatch |= mac[i] ^ expected[i];
  if (mismatch) return nil;
  id value = [NSJSONSerialization JSONObjectWithData:payload options:0 error:nil];
  if (![value isKindOfClass:NSDictionary.class]) return nil;
  NSDictionary *request = value; NSString *nonce = request[@"id"]; NSNumber *timestamp = request[@"timestamp"];
  if (![nonce isKindOfClass:NSString.class] || nonce.length != 36 || ![timestamp isKindOfClass:NSNumber.class]) return nil;
  NSTimeInterval now = NSDate.date.timeIntervalSince1970;
  if (fabs(now - timestamp.doubleValue) > 60 || UsedRequests[nonce]) return nil;
  for (NSString *key in [UsedRequests.allKeys copy]) if (now - UsedRequests[key].doubleValue > 120) [UsedRequests removeObjectForKey:key];
  if (UsedRequests.count >= 4096) return nil;
  UsedRequests[nonce] = @(now); return request;
}
// Build the protocol prefix at runtime: RootHide may rewrite absolute path literals.
static NSString *logicalRoot(void) {
  return [NSString pathWithComponents:@[@"/", @"var", @"jb"]];
}
static NSString *const BundleID = @"io.github.weishixiao.dshha";
extern char **environ;

typedef const char *(*RootMap)(const char *);
static NSString *mapped(NSString *path) {
  RootMap map = (RootMap)dlsym(RTLD_DEFAULT, "jbroot");
  NSString *root = logicalRoot();
  NSString *relative = [path isEqual:root] ? @"/" : [path hasPrefix:[root stringByAppendingString:@"/"]] ? [path substringFromIndex:root.length] : path;
  const char *value = map ? map(relative.fileSystemRepresentation) : NULL;
  return value && value[0] == '/' ? [NSString stringWithUTF8String:value] : path;
}
static NSDictionary *failure(NSString *code, NSString *message) {
  return @{@"ok": @NO, @"error": @{@"code": code, @"message": message}};
}
static NSDictionary *posixFailure(NSString *operation) {
  int code = errno;
  return failure(@"ERR_IOS_ROOT_IO", [NSString stringWithFormat:@"%@: errno=%d (%s)", operation, code, strerror(code)]);
}
static BOOL text(id value, NSUInteger max, BOOL empty) {
  return [value isKindOfClass:NSString.class] && (empty || [value length] > 0)
    && [value lengthOfBytesUsingEncoding:NSUTF8StringEncoding] <= max
    && [value rangeOfString:[NSString stringWithFormat:@"%C", (unichar)0]].location == NSNotFound;
}
static NSString *pathValue(id value) {
  if (!text(value, 4096, NO) || ![value hasPrefix:@"/"]) return nil;
  NSString *root = logicalRoot();
  return [value hasPrefix:[root stringByAppendingString:@"/"]] || [value isEqual:root] ? mapped(value) : value;
}
static NSDictionary *identity(void) {
  struct utsname system; memset(&system, 0, sizeof(system)); uname(&system);
  return @{@"ok": @YES, @"uid": @(getuid()), @"euid": @(geteuid()),
    @"jailbreakRoot": JailbreakRoot ?: @"", @"machine": @(system.machine),
    @"system": @(system.sysname), @"release": @(system.release), @"protocol": @1};
}
static BOOL peerAllowed(int fd) {
  pid_t pid = 0; socklen_t bytes = sizeof(pid);
  if (getsockopt(fd, SOL_LOCAL, LOCAL_PEERPID, &pid, &bytes) != 0 || bytes != sizeof(pid) || pid <= 0) return NO;
  char path[PROC_PIDPATHINFO_MAXSIZE]; memset(path, 0, sizeof(path));
  typedef int (*PidPath)(int, void *, uint32_t);
  PidPath pidPath = (PidPath)dlsym(RTLD_DEFAULT, "proc_pidpath");
  if (!pidPath || pidPath(pid, path, sizeof(path)) <= 0) return NO;
  char *resolved = realpath(path, NULL);
  if (!resolved) return NO;
  BOOL same = [AllowedExecutable isEqualToString:@(resolved)]; free(resolved);
  return same;
}
static NSDictionary *readFile(NSDictionary *args) {
  NSString *path = pathValue(args[@"path"]);
  NSNumber *limit = args[@"maxBytes"] ?: @(MaxBytes);
  if (!path || ![limit isKindOfClass:NSNumber.class] || limit.integerValue < 1 || limit.integerValue > MaxBytes)
    return failure(@"ERR_IOS_ROOT_INPUT", @"Expected an absolute path and maxBytes 1..65536.");
  int fd = open(path.fileSystemRepresentation, O_RDONLY | O_NOFOLLOW | O_NONBLOCK);
  if (fd < 0) return posixFailure(@"open");
  struct stat s; if (fstat(fd, &s) != 0) { int code = errno; close(fd); errno = code; return posixFailure(@"fstat"); }
  if (!S_ISREG(s.st_mode)) { close(fd); return failure(@"ERR_IOS_ROOT_FILE_TYPE", @"Only regular files can be read."); }
  NSMutableData *data = [NSMutableData dataWithLength:limit.unsignedIntegerValue + 1];
  ssize_t count = read(fd, data.mutableBytes, data.length); int code = errno; close(fd);
  if (count < 0) { errno = code; return posixFailure(@"read"); }
  BOOL truncated = (NSUInteger)count > limit.unsignedIntegerValue;
  data.length = MIN((NSUInteger)count, limit.unsignedIntegerValue);
  return @{@"ok": @YES, @"path": path, @"contentBase64": [data base64EncodedStringWithOptions:0],
    @"bytes": @(data.length), @"truncated": @(truncated), @"size": @(s.st_size)};
}
static NSDictionary *listFiles(NSDictionary *args) {
  NSString *path = pathValue(args[@"path"]);
  NSNumber *limit = args[@"limit"] ?: @100;
  if (!path || ![limit isKindOfClass:NSNumber.class] || limit.integerValue < 1 || limit.integerValue > 200)
    return failure(@"ERR_IOS_ROOT_INPUT", @"Expected an absolute path and limit 1..200.");
  NSError *error; NSArray *names = [NSFileManager.defaultManager contentsOfDirectoryAtPath:path error:&error];
  if (!names) return failure(@"ERR_IOS_ROOT_IO", [NSString stringWithFormat:@"list: %@ (%ld)", error.domain, (long)error.code]);
  names = [names sortedArrayUsingSelector:@selector(compare:)];
  NSMutableArray *items = [NSMutableArray array];
  for (NSString *name in names) {
    if (items.count >= limit.unsignedIntegerValue) break;
    struct stat s; NSString *entry = [path stringByAppendingPathComponent:name];
    if (lstat(entry.fileSystemRepresentation, &s) != 0) return posixFailure(@"lstat");
    [items addObject:@{@"name": name, @"size": @(s.st_size), @"mode": @(s.st_mode),
      @"type": S_ISDIR(s.st_mode) ? @"directory" : S_ISLNK(s.st_mode) ? @"symlink" : S_ISREG(s.st_mode) ? @"file" : @"other"}];
  }
  return @{@"ok": @YES, @"path": path, @"entries": items, @"truncated": @(names.count > items.count)};
}
static NSDictionary *writeFile(NSDictionary *args) {
  NSString *path = pathValue(args[@"path"]);
  NSString *content = args[@"content"];
  if (!path || !text(content, MaxBytes, YES)) return failure(@"ERR_IOS_ROOT_INPUT", @"Expected an absolute path and UTF-8 content up to 65536 bytes.");
  NSData *data = [content dataUsingEncoding:NSUTF8StringEncoding];
  int fd = open(path.fileSystemRepresentation, O_WRONLY | O_CREAT | O_NOFOLLOW | O_NONBLOCK, 0600);
  if (fd < 0) return posixFailure(@"open");
  struct stat s;
  if (fstat(fd, &s) != 0) { int code = errno; close(fd); errno = code; return posixFailure(@"fstat"); }
  if (!S_ISREG(s.st_mode)) { close(fd); return failure(@"ERR_IOS_ROOT_FILE_TYPE", @"Only regular files can be written."); }
  if (ftruncate(fd, 0) != 0) { int code = errno; close(fd); errno = code; return posixFailure(@"ftruncate"); }
  NSUInteger offset = 0;
  while (offset < data.length) {
    ssize_t count = write(fd, (const char *)data.bytes + offset, data.length - offset);
    if (count < 0 && errno == EINTR) continue;
    if (count <= 0) { int code = errno; close(fd); errno = code; return posixFailure(@"write (file may be partially changed)"); }
    offset += (NSUInteger)count;
  }
  if (fsync(fd) != 0) { int code = errno; close(fd); errno = code; return posixFailure(@"fsync (file was changed)"); }
  close(fd); return @{@"ok": @YES, @"path": path, @"bytesWritten": @(offset)};
}
static NSDictionary *execute(NSDictionary *args) {
  NSString *executable = pathValue(args[@"executable"]), *cwd = pathValue(args[@"cwd"]);
  NSArray *arguments = args[@"argv"]; NSNumber *timeout = args[@"timeoutMs"] ?: @10000;
  if (!executable || !cwd || ![arguments isKindOfClass:NSArray.class] || arguments.count > 64
      || ![timeout isKindOfClass:NSNumber.class] || timeout.integerValue < 1 || timeout.integerValue > 30000)
    return failure(@"ERR_IOS_ROOT_INPUT", @"Expected absolute executable/cwd, argv <=64 items and timeoutMs 1..30000.");
  NSUInteger total = 0;
  for (id argument in arguments) { if (!text(argument, 8192, YES)) return failure(@"ERR_IOS_ROOT_INPUT", @"Invalid argv."); total += [argument lengthOfBytesUsingEncoding:NSUTF8StringEncoding]; }
  if (total > MaxBytes) return failure(@"ERR_IOS_ROOT_INPUT", @"argv exceeds 65536 UTF-8 bytes.");
  int output[2]; if (pipe(output) != 0) return posixFailure(@"pipe");
  posix_spawn_file_actions_t actions; posix_spawn_file_actions_init(&actions);
  posix_spawn_file_actions_addopen(&actions, STDIN_FILENO, "/dev/null", O_RDONLY, 0);
  posix_spawn_file_actions_adddup2(&actions, output[1], STDOUT_FILENO);
  posix_spawn_file_actions_adddup2(&actions, output[1], STDERR_FILENO);
  posix_spawn_file_actions_addclose(&actions, output[0]); posix_spawn_file_actions_addclose(&actions, output[1]);
  typedef int (*SpawnChdir)(posix_spawn_file_actions_t *, const char *);
  SpawnChdir addChdir = (SpawnChdir)dlsym(RTLD_DEFAULT, "posix_spawn_file_actions_addchdir_np");
  int chdirError = addChdir ? addChdir(&actions, cwd.fileSystemRepresentation) : ENOSYS;
  if (chdirError != 0) { posix_spawn_file_actions_destroy(&actions); close(output[0]); close(output[1]); errno = chdirError; return posixFailure(@"spawn cwd"); }
  posix_spawnattr_t attr; posix_spawnattr_init(&attr);
  posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETPGROUP); posix_spawnattr_setpgroup(&attr, 0);
  char **argv = calloc(arguments.count + 2, sizeof(char *));
  argv[0] = strdup(executable.fileSystemRepresentation);
  for (NSUInteger i = 0; i < arguments.count; i++) argv[i + 1] = strdup([arguments[i] UTF8String]);
  char *env[] = {"PATH=/var/jb/usr/bin:/var/jb/bin:/usr/bin:/bin:/usr/sbin:/sbin", "HOME=/var/root", "LANG=en_US.UTF-8", NULL};
  pid_t pid = 0; int code = posix_spawn(&pid, executable.fileSystemRepresentation, &actions, &attr, argv, env);
  for (NSUInteger i = 0; i < arguments.count + 1; i++) free(argv[i]); free(argv);
  posix_spawn_file_actions_destroy(&actions); posix_spawnattr_destroy(&attr); close(output[1]);
  if (code != 0) { close(output[0]); errno = code; return posixFailure(@"posix_spawn"); }
  fcntl(output[0], F_SETFL, O_NONBLOCK);
  NSMutableData *data = [NSMutableData data]; BOOL truncated = NO, timedOut = NO; int status = 0;
  NSTimeInterval deadline = NSProcessInfo.processInfo.systemUptime + timeout.doubleValue / 1000.0;
  while (YES) {
    char buffer[4096]; ssize_t count;
    NSUInteger drained = 0;
    while (drained < MaxBytes && (count = read(output[0], buffer, sizeof(buffer))) > 0) {
      drained += (NSUInteger)count;
      NSUInteger keep = MIN((NSUInteger)count, MaxBytes - data.length);
      if (keep > 0) [data appendBytes:buffer length:keep];
      if ((NSUInteger)count > keep) truncated = YES;
    }
    pid_t waited = waitpid(pid, &status, WNOHANG);
    if (waited == pid) break;
    if (waited < 0 && errno != EINTR) { int error = errno; close(output[0]); errno = error; return posixFailure(@"waitpid"); }
    if (NSProcessInfo.processInfo.systemUptime >= deadline) { timedOut = YES; kill(-pid, SIGKILL); while (waitpid(pid, &status, 0) < 0 && errno == EINTR) {} break; }
    struct pollfd item = {.fd = output[0], .events = POLLIN}; poll(&item, 1, 25);
  }
  // A detached child must never retain the helper or its output descriptor.
  kill(-pid, SIGKILL);
  char tail[4096]; ssize_t count;
  NSUInteger drained = 0;
  while (drained < MaxBytes && (count = read(output[0], tail, sizeof(tail))) > 0) {
    drained += (NSUInteger)count;
    NSUInteger keep = MIN((NSUInteger)count, MaxBytes - data.length);
    if (keep) [data appendBytes:tail length:keep]; if ((NSUInteger)count > keep) truncated = YES;
  }
  close(output[0]);
  return @{@"ok": @YES, @"exitCode": WIFEXITED(status) ? @(WEXITSTATUS(status)) : @(-1),
    @"signal": WIFSIGNALED(status) ? @(WTERMSIG(status)) : @0, @"timedOut": @(timedOut),
    @"outputBase64": [data base64EncodedStringWithOptions:0], @"truncated": @(truncated)};
}
static NSDictionary *dispatch(NSDictionary *request) {
  if (![request[@"v"] isEqual:@1] || !text(request[@"id"], 64, NO) || ![request[@"args"] isKindOfClass:NSDictionary.class])
    return failure(@"ERR_IOS_ROOT_INPUT", @"Invalid protocol envelope.");
  NSString *op = request[@"op"]; NSDictionary *args = request[@"args"];
  if ([op isEqual:@"identity"] || [op isEqual:@"device_info"]) return identity();
  if ([op isEqual:@"file_list"]) return listFiles(args);
  if ([op isEqual:@"file_read"]) return readFile(args);
  if ([op isEqual:@"file_write"]) return writeFile(args);
  if ([op isEqual:@"exec"]) return execute(args);
  return failure(@"ERR_IOS_ROOT_OPERATION", @"Unknown typed operation.");
}
static void serve(int fd) {
  struct timeval timeout = {.tv_sec = 3}; setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
  int yes = 1; setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof(yes));
  NSDictionary *response; NSDictionary *request;
  if (!peerAllowed(fd)) response = failure(@"ERR_IOS_ROOT_PEER", @"Peer executable does not match the root-installed DSH-Ha app.");
  else {
    NSMutableData *data = [NSMutableData data]; char byte; ssize_t count;
    while ((count = read(fd, &byte, 1)) == 1 && byte != '\n' && data.length <= 262144) [data appendBytes:&byte length:1];
    if (count != 1 || data.length > 262144) response = failure(@"ERR_IOS_ROOT_INPUT", @"Incomplete or oversized request.");
    else {
      id value = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
      request = [value isKindOfClass:NSDictionary.class] ? authenticate(value) : nil;
      response = request ? dispatch(request) : failure(@"ERR_IOS_ROOT_AUTH", @"Pairing authentication is missing, expired or already used.");
    }
  }
  NSMutableDictionary *envelope = [response mutableCopy]; envelope[@"v"] = @1;
  if (text(request[@"id"], 64, NO)) envelope[@"id"] = request[@"id"];
  NSMutableData *data = [[NSJSONSerialization dataWithJSONObject:envelope options:0 error:nil] mutableCopy];
  [data appendBytes:"\n" length:1];
  const char *bytes = data.bytes; NSUInteger left = data.length;
  while (left) { ssize_t count = write(fd, bytes, left); if (count < 0 && errno == EINTR) continue; if (count <= 0) break; bytes += count; left -= count; }
}
// --socket @app-container: a TrollStore-signed App is sandboxed like any other App and
// may only open a socket inside its own data container. The container is found through
// the container manager's metadata so that reinstalling the App, which changes the
// container UUID, needs only a daemon restart. An ambiguous or absent match is an error:
// binding a stale container would leave the App unable to connect.
static NSString *appContainerSocket(NSString *bundleID) {
  NSString *root = @"/private/var/mobile/Containers/Data/Application";
  NSError *error; NSArray<NSString *> *names = [NSFileManager.defaultManager contentsOfDirectoryAtPath:root error:&error];
  if (!names) { fprintf(stderr, "ERR_IOS_ROOT_SOCKET: list %s: %s\n", root.UTF8String, error.localizedDescription.UTF8String); return nil; }
  NSMutableArray<NSString *> *matches = [NSMutableArray array];
  for (NSString *name in names) {
    NSString *metadata = [[root stringByAppendingPathComponent:name] stringByAppendingPathComponent:@".com.apple.mobile_container_manager.metadata.plist"];
    NSData *data = [NSData dataWithContentsOfFile:metadata];
    if (!data) continue;
    id plist = [NSPropertyListSerialization propertyListWithData:data options:0 format:NULL error:NULL];
    if ([plist isKindOfClass:NSDictionary.class] && [plist[@"MCMMetadataIdentifier"] isEqual:bundleID])
      [matches addObject:[root stringByAppendingPathComponent:name]];
  }
  if (matches.count != 1) {
    fprintf(stderr, "ERR_IOS_ROOT_SOCKET: %lu App data containers carry %s; pass --socket an explicit path.\n",
      (unsigned long)matches.count, bundleID.UTF8String);
    return nil;
  }
  return [matches.firstObject stringByAppendingPathComponent:@"dshha.sock"];
}
int main(int argc, const char *argv[]) {
  @autoreleasepool {
    if (getuid() != 0 || geteuid() != 0) { fprintf(stderr, "ERR_IOS_ROOT_NOT_ROOT: start through an already privileged bootstrap.\n"); return 77; }
    NSString *app; NSString *socketPath; NSString *secretFile;
    for (int i = 1; i < argc; i++) {
      if (strcmp(argv[i], "--allow-app") == 0 && i + 1 < argc) app = @(argv[++i]);
      else if (strcmp(argv[i], "--socket") == 0 && i + 1 < argc) socketPath = @(argv[++i]);
      else if (strcmp(argv[i], "--client-secret-file") == 0 && i + 1 < argc) secretFile = @(argv[++i]);
      else { fprintf(stderr, "Usage: dsh-ha-root-helper --allow-app /installed/DSH-Ha.app --client-secret-file /root-only/token [--socket /resolved/path|@app-container]\n"); return 64; }
    }
    struct stat secretInfo;
    int secretFD = secretFile ? open(secretFile.fileSystemRepresentation, O_RDONLY | O_NOFOLLOW) : -1;
    if (secretFD < 0 || fstat(secretFD, &secretInfo) != 0 || !S_ISREG(secretInfo.st_mode) || secretInfo.st_uid != 0 || (secretInfo.st_mode & 077)) {
      if (secretFD >= 0) close(secretFD); fprintf(stderr, "ERR_IOS_ROOT_PAIRING: secret file must be root-owned mode 0600.\n"); return 78;
    }
    char secret[66] = {0}; ssize_t secretBytes = read(secretFD, secret, 65); close(secretFD);
    NSString *token = secretBytes > 0 ? [[NSString alloc] initWithBytes:secret length:(NSUInteger)secretBytes encoding:NSUTF8StringEncoding] : nil;
    ClientSecret = hexData([token stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]); memset(secret, 0, sizeof(secret));
    if (!ClientSecret) { fprintf(stderr, "ERR_IOS_ROOT_PAIRING: expected 64 lowercase hex characters.\n"); return 78; }
    UsedRequests = [NSMutableDictionary dictionary];
    NSBundle *bundle = app ? [NSBundle bundleWithPath:app] : nil;
    NSString *executable = bundle.executablePath; struct stat info;
    if (![bundle.bundleIdentifier isEqual:BundleID] || !executable || lstat(executable.fileSystemRepresentation, &info) != 0
        || !S_ISREG(info.st_mode) || info.st_uid != 0 || (info.st_mode & 022)) {
      fprintf(stderr, "ERR_IOS_ROOT_APP: --allow-app must name root-owned, non-group/world-writable DSH-Ha executable (%s).\n", BundleID.UTF8String); return 78;
    }
    char *real = realpath(executable.fileSystemRepresentation, NULL);
    if (!real) { perror("realpath app"); return 78; } AllowedExecutable = @(real); free(real);
    // Descriptor inheritance would expose accepted IPC sockets to a spawned tool.
    // Listening and accepted sockets are marked close-on-exec below.
    JailbreakRoot = mapped(logicalRoot());
    if ([JailbreakRoot isEqual:logicalRoot()]) {
      char *root = realpath(logicalRoot().fileSystemRepresentation, NULL);
      if (root) { JailbreakRoot = @(root); free(root); } else JailbreakRoot = @"";
    }
    if ([socketPath isEqual:@"@app-container"]) {
      socketPath = appContainerSocket(BundleID);
      if (!socketPath) return 78;
    }
    socketPath = socketPath ?: mapped([logicalRoot() stringByAppendingPathComponent:@"var/run/dshha.sock"]);
    if (!text(socketPath, sizeof(((struct sockaddr_un *)0)->sun_path) - 1, NO) || ![socketPath hasPrefix:@"/"]) return 78;
    struct stat previous;
    if (lstat(socketPath.fileSystemRepresentation, &previous) == 0) {
      if (!S_ISSOCK(previous.st_mode) || previous.st_uid != 0) { fprintf(stderr, "ERR_IOS_ROOT_SOCKET: existing path is not a root-owned socket.\n"); return 78; }
      if (unlink(socketPath.fileSystemRepresentation) != 0) { perror("unlink socket"); return 78; }
    }
    int listener = socket(AF_UNIX, SOCK_STREAM, 0); if (listener < 0) { perror("socket"); return 71; }
    fcntl(listener, F_SETFD, FD_CLOEXEC);
    struct sockaddr_un address = {.sun_family = AF_UNIX}; strlcpy(address.sun_path, socketPath.fileSystemRepresentation, sizeof(address.sun_path));
    umask(0077);
    if (bind(listener, (struct sockaddr *)&address, sizeof(address)) != 0 || chown(socketPath.fileSystemRepresentation, 0, 501) != 0
        || chmod(socketPath.fileSystemRepresentation, 0660) != 0 || listen(listener, 4) != 0) { perror("bind/listen"); close(listener); return 71; }
    while (YES) { int fd = accept(listener, NULL, NULL); if (fd < 0) { if (errno == EINTR) continue; perror("accept"); return 71; } fcntl(fd, F_SETFD, FD_CLOEXEC); @autoreleasepool { serve(fd); } close(fd); }
  }
}
