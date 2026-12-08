# alpha.2 Linux 手动组成实验

[English](README.en.md)

此入口尚未完成实际 Linux 全链运行。运行 `47020177295` 在安装前因 `Contract lock identity differs` 退出；原 fixture 记录的是 Windows CRLF 锁身份，Linux checkout 使用 Git blob 的 LF 字节。计划测试通过不代表 runtime 构建成功；正式 composition、pins、Node 版本配置和发行流程保持原样。

在干净 Linux checkout 中使用 Node 24.22.3 和 npm 11.20.0：

```sh
python3 -I -B tooling/experiments/alpha2-compose/run-alpha2-compose-experiment.py \
  --repo "$PWD" --work "$RUNNER_TEMP/alpha2-compose-experiment" \
  --node "$(command -v node)" --npm /absolute/pinned/npm/bin/npm-cli.js
```

也可手动触发 `Alpha2 composition experiment` Actions workflow；推送到 `main` 且改动本实验目录或该 workflow 时也会触发。入口要求这些文件已提交，且工作目录干净。workflow 只有 contents read 权限，不发布、不使用 secrets。

实际阶段为：新锁安装与退役验证 → 外部补丁记录及新副本校验 → 真实 prepare 收据 → RE2／just-bash → shared compose → iOS 特化及导入审计。实验合同统一追加 `--bin-links=false`；不删除安装链接、不放宽原树指纹或权限判定。原始合同与 omissions fixture 在使用前严格校验 SHA。

实验派生合同还固定使用以下已审核的 Git blob LF SHA-256；原 composition fixture `194d4294008124153dac088cd784cdd15bb702b24e26f1cb76beccea8a10741b` 与 omissions fixture `6ff0ffd7cd7e73f0336b6d17bbc1e8dc58ba2dbd432f0398bedb0496990fc6aa` 保持原始字节不变。

| 锁文件 | 批准的 Linux LF SHA-256 |
|---|---|
| `runtime/locks/dsh-0.2.3-alpha.2/package-lock.json` | `aef7b5b4ab6725496de093a6416000b6bbfdc7b7c0eb302ba2ce24510b35c821` |
| `runtime/ohos/process/package-lock.json` | `5a815fc00cafc62fca834fe3e2abf6792bd3263c1a386cb2948d6a4063ed8f30` |

`contract-recipe-change.json` 记录两项锁 SHA 的 before/after、追加的 `--bin-links=false` 和实际保存的实验合同 SHA。运行时仍对锁文件原始字节做 exact hash 校验：CRLF 或任何未知字节均失败，不做换行归一化或自动重算后接受。回归测试直接读取 `git show HEAD:<path>` 的 blob，与派生合同独立对照，不从宿主 CRLF 工作树取 Linux 值。

退出码：

- `0`：显式提供已审核的最终 iOS omissions 与 SHA，且所有组成／审计阶段完成。仍不代表 native、设备或发布验收通过。
- `1`：某个实际阶段失败；保留原始 stdout、stderr、退出码及输入身份。
- `3`：共享组成已通过，但缺最终 iOS 审核输入。生成 review-only 特化树、文件哈希全集及空例外审计报告，状态保持 `passed=false`，不自动生成白名单或最终 runtime。

最终 iOS omissions 已按运行 `47037906742` 的实际 importer 字节逐项审核，workflow 默认传入该 fixture 与固定 SHA；更改 importer 后仍须重新审核，未知导入和静态缺失继续失败。直接运行 runner 且未传最终 omissions 时仍走上述待审路径。workflow 保留日志、报告与文件身份，审计成功后上传 `ios-final/runtime.zip`；审核用树不是发布产物，不会自动上传到 Releases。
