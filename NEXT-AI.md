# 下一位 AI 的工作入口

核对时间：2026-12-03。本文件记录最近一次实际核对结果；开工时须重新 fetch 和检查状态，不把历史数字当实时状态。

## 唯一当前工作区

- 目录：`E:\default-workspace\work\dsh-alpha2-migration`
- 当前本地分支：`alpha2-port-chain`
- 当前 HEAD：继续工作前用 `git log -1` 核实；已推最新修复至少包括 `2bda2f4`。
- 已确认用户与根代理后续推送均成功；远端权威基线为 `origin/main`，不要将本地工作分支或历史分支tip当最新发布。
- 远端权威基线为 `origin/main`。`main` 的“默认分支”只是 GitHub 默认显示和 CI 基线，不表示本机同名分支已同步。
- 本地 `main` 为 `1c65198`，相对 origin/main 落后93、多1独有提交。不要直接切换、reset、强推或丢弃该提交；先检查独有差异再决定是否保留。

## 历史远端分支

- `engine-mobile-candidate`：历史移动引擎／NodeMobile 候选和 JSONL 适配；tip874ab32，已全部包含在 origin/main。
- `import-source`：固定引擎源码分片导入；tip96ccacc，已全部包含在 origin/main。
- `verify-brand-goldens`：品牌、启动图与断言校验；tipf8a142c，已全部包含在 origin/main。
- 以上不是并行开发入口，不要按分支名重新实现。未删除任何分支。

## 已完成与未完成

已完成：263实际补丁应用+3显式验证退役；第二份独立输入按候选pins校验；135最终JS语法；完整Android目标扫描；真实alpha2 prepared receipt及输入核验；NodeMobile框架工件核验；Linux手动实验入口接入。正式pins/composition尚未切换，应用门通过不等于端到端交付通过。

当前优先任务：把已审计alpha2 iOS runtime完整接入macOS IPA构建（framework/header/runtime均24.22.3），收native七项最新绿色结果，随后正式composition/pins/CI/Releases下载闭环。Linux组成run47047677557已success，真实runtime位于 `E:\default-workspace\artifacts\ios-success-47047677557\evidence\ios-final\runtime.zip`，SHA256 `aad4241fc8174e93b9efbee858265576656e2ec1b057f878bed3e18a5b55a799`，185286116字节；根已逐62551payload文件验证sha/size及导入零错误。POSIX run47045844151已success，patched E和admission各1pass，pristine预期1fail，零skip。原native47051326294原七项实际7pass，driver因TAP转义hook证据解析拒绝；2bda2f4已修推自动复跑，结果待收。原47020177295锁换行故障、manifest旧Node、iOS源锚点和guestcanonical审计问题均已修复，不重新实现。

剩余交付：

1. 修复实际Linux组成失败，完成shared expanded与最终iOS imports审核/精确omissions、runtime.zip回读校验。
2. 真实POSIX E/admission恢复、native publication实验及相关集成验收；受控Windows测试不替代它们。
3. 审核后正式登记alpha2 composition/pins，跑新提交CI、修实际失败。
4. iOS构建成功后验证GitHub Releases上的IPA资产实际下载；明确unsigned与可直接安装之别。
5. 真机iOS17.1安装/helper配对/root操作未验证，单列交用户。

## 连续工作记录

每轮先读 `E:\default-workspace\deliverables\NEXT-SESSION.md` 与 `DELIVERY-STATUS.md`。它们是历史证据索引，最新事实若尚未同步以实际Git、运行和产物为准。本文件提供短入口，避免从上千行历史重新摸索。

用户已明确要求推送并启动构建。仅使用已配置凭据，不从历史日志、Desktop私有存储获取token，不输出凭据。用户已在终端成功push；此前“尚未推送/认证未完成”的旧结论已过期。GitHub API可能限流，网络可能重置；记录现场，不伪报通过。
