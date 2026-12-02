# alpha.2 Linux 手动组成实验

[English](README.en.md)

此入口尚未完成实际 Linux 全链运行。计划测试通过不代表 runtime 构建成功；正式 composition、pins、Node 版本配置和发行流程保持原样。

在干净 Linux checkout 中使用 Node 24.22.3 和 npm 11.20.0：

```sh
python3 -I -B tooling/experiments/alpha2-compose/run-alpha2-compose-experiment.py \
  --repo "$PWD" --work "$RUNNER_TEMP/alpha2-compose-experiment" \
  --node "$(command -v node)" --npm /absolute/pinned/npm/bin/npm-cli.js
```

也可手动触发 `Alpha2 composition experiment` Actions workflow。入口要求这些文件已提交，且工作目录干净。workflow 只有 contents read 权限，不发布、不使用 secrets。

实际阶段为：新锁安装与退役验证 → 外部补丁记录及新副本校验 → 真实 prepare 收据 → RE2／just-bash → shared compose → iOS 特化及导入审计。实验合同统一追加 `--bin-links=false`；不删除安装链接、不放宽原树指纹或权限判定。原始合同与 omissions fixture 在使用前严格校验 SHA。

退出码：

- `0`：显式提供已审核的最终 iOS omissions 与 SHA，且所有组成／审计阶段完成。仍不代表 native、设备或发布验收通过。
- `1`：某个实际阶段失败；保留原始 stdout、stderr、退出码及输入身份。
- `3`：共享组成已通过，但缺最终 iOS 审核输入。生成 review-only 特化树、文件哈希全集及空例外审计报告，状态保持 `passed=false`，不自动生成白名单或最终 runtime。

当前没有已审核的最终 iOS omissions。workflow 上传清单保留日志、报告与完整文件身份，不上传整个 review-only expanded 树；源码检查需要在原 runner 工作目录读取，或按同一配方重建。审核用 ZIP 不是最终 runtime，也不会发布到 Releases。
