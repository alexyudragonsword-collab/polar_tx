# Project Cairn 日志

本文件按倒序记录实质性进展——最新的一条在这行下面。每条保持简短，只写摘要和指针；结论沉淀进 `cairn/<topic>.md`。

## 2026-12-24 · 两个下游都跟完了 re-pin；fmcw_radar 独立确认了两份读数

- array_tx#17 由它的 #18 关闭（pin `bc18640`，它自己量的指纹 358 / 358，与副本上量的一致）。NR 时钟的结论回在
  polar_tx#22，它还没动作。
- fmcw_radar#68：它的 PR #69（0.2.46）合并后请我们关，已回复并关闭。它在 fref 100 MHz 的环路、真斜坡上量到：
  参考网格上的曲线连起来读，对 `pn_breakdown` 的量化两项 ≤ 0.8 dB，对 `pn_sampled` 差到 41 dB（110 MHz）。
- `dco_quant` 的白假设在斜坡下：它的环路上分辨不出（占记录的 0.27 %），ROADMAP B3 没有新数据点。
- **更正**：前一条记录里"文件路径检测 SNR +1.10 dB"是中间状态，它把导出改成整条之后是 0.12 dB。
- **更正**：我给用户和 fmcw_radar#68 的回复里先写了"与 `pn_sampled` 差 6–40 dB"，25 / 40 MHz 处其实是 1.3 / 4.5 dB；
  回复已改成"从 1.3 dB 拉开到 41 dB"。
- 见 `cairn/rxband-noise.md`「fmcw_radar 跟完之后量到的」。

## 2026-12-24 · NR 上的 outphasing / RF-DAC：`nr_outphasing` / `nr_rfdac`（array_tx E2）

- 先给方案与估算（scratch 里用组合把方案原型跑了一遍），用户选 A、界面不加。
- 根因：WiFi 预设的时钟在 WiFi 计划上（BW × 4），NR 突发在 FFT 网格上，比值在 NR 表 6 种组合上都是 1.2288。
  B8 给这两个预设定 4× 时钟时只验了 WiFi 突发。
- 两个新预设建在 `nr_dtc` 上；WiFi 版不变（指纹 172 / 172）。os 4 与"WiFi 预设 + 时钟随网格"逐位相同，
  时钟钉住后 os 16 收敛（FR2 400 MHz：对 os 32 ACLR1 ≤ 0.03 dB）。时钟随网格在 os 16 上 ACLR1 好 3–7 dB——那是更快的芯片。
- **写测试时撞到的**：按 4 符号读，per-tone EVM 在 os 4 与 os 16 之间差 0.13–0.17 dB，超出 0.1 的容差；`nr_dtc` 一样。
  换成 ex22 的 8 符号后在 0.03 以内。"per-tone EVM 在 os 4 已收敛"原来只对够长的突发成立 → ROADMAP B10，机理未核实。
- 见 `cairn/wideband-grid.md`「NR 上的 outphasing / RF-DAC」、CHANGELOG；测试 411 → 419 条，改坏 15 种 15 红。

## 2026-12-23 · re-pin 合并之后：回报上游，通知两个下游（在它们的副本上量过）

- PR #39 合并在 `bc18640`；按 polar_tx#38 的要求回了新提交与 pin（pllsim 23 个文件全在 `59c3adf`）。
- **array_tx#17**：副本上覆盖新的 `src/polartx`，指纹 358 / 358 逐位相同，单元测试 204 过 1 红（写死 `bc64cb2` 的那条），
  示例 24 过。它嫁接的 `export/clock_profile.py` 上游没改，只需换头注释。NR 时钟（它的 E2）在通知里写明还没结论。
- **fmcw_radar#68**：这次动它的数。先覆盖到 `b174c44`（3846 / 3846 不变），再到 `bc18640`：451 / 3846 变，chirp 0 / 310。
  原因是它的 `lo.py` 读 `pn_breakdown` 到 fref/2，新 pin 下那是带保持的连续时间谱（0.25 / 0.45 fref 处 −1.36 / −4.57 dB）；
  雷达指标变化很小（0.1 m 相噪旁瓣最多 −0.25 dB，检测 SNR +0.01 dB）。随包 LO 剖面要重导（两条测试红，重导后过）。
- 动的是下游直接读预算的地方，不是 response 引擎的噪声：预算换了含义（记录 → 连续时间输出），读它的代码全都跟着动。
- 两条 CI 备注：#39 与 main 上各有一个 macOS job 没分到 runner（0 步，重跑一次仍然没有）；#39 上同名的另一个真跑过并通过。
- 见 `cairn/rxband-noise.md`「下游量到的」。

## 2026-12-23 · vendored pllsim re-pin 到 59c3adf（polar_tx#38）：ADPLL 预算分成输出与记录两份

- 上游修了本仓提的 pll_simulator#94 并来请 re-pin。先在 scratch 预演再动仓库：三方合并 0 冲突，event 引擎与
  vendored `simulate()` 逐位不变。
- `adpll_rxband` 拿掉本仓补的保持因子，直接读上游的 `pn_breakdown` / `pn_sampled`；两份独立写的预算在
  LTE-20 上相差 ≤ 0.04 dB，`ldbc_hz` 的数没动。
- **这次才看见的**：`response` 引擎合成噪声用的是预算，而它返回的是参考时刻上的记录——改读 `pn_sampled`。
  旧 pin 上一直低 0.9–2.9 dB（靠近 fref/2）。ex06 ACLR2 −64.5 → −64.0 dBc，其余示例变化 ≤ 0.5 dB / 3 kHz。
- **更正**：估算时我说"不改直接换 pin，80 MHz 约低 7 dB"，那是 `dco_quant` 单项；总和是 1.5 dB（上游量的）。
- 上游在本仓环路上量出 `dco_quant` 的白假设在载波上不成立（低 1.5–2.9 dB），本仓 event 引擎复现到 0.2 dB 内；
  ROADMAP B3 改写成这一条。
- 见 `cairn/rxband-noise.md`「上游修了」、CHANGELOG；测试 6 → 9 条，改坏 13 种 12 红。

## 2026-12-22 · skew 与公共延迟分开估计（B9）：`cal.estimate_skew_joint`

- 先探后做：联合估计（公共延迟 + skew 对静态拟合残差求最小）在探针里纯延迟准到 0.01 ps，用户选了方案 A（只加估计器，不接界面）。
- 之前三种差分估计失败的原因找到了：相位参考用了命令相位。对着 `phase_out` 3 % 两点增益误差不影响，对着 `phase_cmd` 读成 1.2 ns。
- 色散通路单遍有比例偏差但零点读零，闭环收敛；强色散约 10 ps；非线性记忆下读数不是 skew（+18 ps 对旧的 −40 ps，残差 −20 dB）。
- **更正**：探针阶段我报"实测记忆链读 −38.5 ps、没有改善"，那是原型（Nelder-Mead）停在的一个局部极小；正式实现读 +18 ps、残差略低。两个数都不是 skew。
- 见 `cairn/polar-dpd-fit.md`「skew 与公共延迟分开」、ROADMAP B9、CHANGELOG；测试 4 → 9 条。

## 2026-12-22 · 上游线性模型缺保持：已提 pll_simulator#94

- 用户决定提。提之前在上游 main（24b4d64）上用 stock 预置重跑，不依赖 polar_tx：结论成立。
- 多出一条本仓看不到的后果：`adpll_100m_10p05g` 的 `analyze().jitter_fs` 118.09 fs 里含 fref 处的镜像，只积到 fref/2 是 105.60 fs（`simulate()` 105.87）。
- re-vendor 时 `adpll_rxband` 的保持因子可能重复乘，`tests/test_rxband.py` 会红——到时拿掉 polartx 侧的因子。
- 见 `cairn/rxband-noise.md`「留给上游的」、ROADMAP B3。

## 2026-12-22 · RX 频段噪声预算与时域对上；adpll_rxband 改连续时间口径（B3）

- B3 的前提（"超出 Welch 分辨能力，要极长记录"）没被量过，量了不成立：DTC 路径 ±0.2 dB / 0.06 s，ADPLL 事件引擎载波上 −0.3…+1.8 dB / 0.4 s。限制是引擎采样率，不是记录。
- 顺偏差查到：vendored ADPLL 线性预算是采样数据模型，缺调谐字保持。连续时间 = 采样谱 × sinc⁴(f/fref)（dco_quant 已带一个 sinc²）；用引擎的连续时间波形（线性插值，恰好成立）验证到 0.4–0.9 dB。
- `adpll_rxband` 改报连续时间：LTE-20 45 / 80 / 120 MHz −143.0 / −147.3 / −137.2 → −144.6 / −151.6 / −154.3；vendor 没动。
- 没验证的：fref/2 以外 DCO 自身噪声（输入规格）。上游模型口径问题记在 ROADMAP B3，是否提 issue 待定。
- 见 `cairn/rxband-noise.md`（新）、CHANGELOG；测试 2 → 6 条，十三种改坏各自变红。

## 2026-12-22 · Android 编译集重测 50 / 117，改成 CI 持续验证（C6）

- 旧数 42 / 101 是 8 月的实测；重测发现五个建模模块（cartesian / outphasing / rfdac / grid / gainspline）因为"没被加进列表"一直以字节码出货。
- 实测（Py 3.11 宿主，无 .py 可回退）：解释版 / 旧 45 / 新 50 / 52 四组都是 479 passed / 2 skipped；复数幂模块 13 → 17，复数 libm 符号仍 0。
- 机制：集合单一出处 `packaging/android_compile_set.txt`；CI `compiled-wheel` job 每次 push 重证；`check_compiled_install.py` 防"绿但测的是源码"；`test_packaging.py` 要求每个模块有决定并核对文档里的 N / M。
- `guispec`、`webhost` 编得过但选择不编（内容公开 / 手机不导入）。
- CI（Py 3.10）编译版与解释版都是 456 passed / 28 skipped；真交叉编译两个 ABI 各 50 模块通过，APK 67 源码 + 100 原生（构建结论，非真机）。
- 顺带修：CI 三处 `pytest … -q` 与 addopts 叠成 `-qq`，不打印计数行。
- 见 `cairn/android-app.md`「编译集是测出来的」下的重测段、`docs/android.md`、CHANGELOG。ROADMAP C6 已删。

## 2026-12-21 · skew 校准 → polar DPD 拟合：量过，够用；估计器两处修正

- **更正担心**：`estimate_env_skew` 一遍到 0.5 ps 以内（LTE-20 9.5 ps），拟合能容忍 10 ps；不需要新的 skew 搜索。README 的"0.05 采样"是测试容差，不是实测。
- 拟合对残余 skew：14 bit 下 10 ps 免费、50 ps 丢 4.5 dB、78 ps 丢 10.5 dB；残差读数 1 ps 就抬 11 dB，可作这一步的验收量。
- 修：网格细于时钟的运行上估计器静默读出 −213 ns（注入 1 ns），现在抛异常；测试容差 0.05 → 0.005 采样。
- 没修的限度：AM 与 PM 共同的延迟被读成 skew，照修反伤 per-tone EVM 5.5 dB；只有事后的拟合残差能分出来。三种差分估计都不够稳，记 ROADMAP B9。
- 现有输出不动（指纹 172/172）。新测试 4 条 + 收紧 1 条，三种改坏各自变红。见 `cairn/polar-dpd-fit.md` 新增一节、CHANGELOG。

## 2026-12-16 · PolarDPD.fit 换成前向复增益样条（numbers-move：只有拟合表）

- **更正预期**：旧箱均值拟合在纯静态 DPA 上的 −65 dB 地板不是 64 段折线太粗（真曲线在箱中心取值 + 两端点就到 −83.8），是箱均值配箱中心的配对偏差（最低箱读高 27.6 %）和两端缺端点；另把满幅映到命令 0.898，白丢 0.52 dB 输出。
- 现在：`y ≈ u·G(env_cmd)`，8 节点三次 B 样条复增益最小二乘再求逆；线性化增益取实测峰值处的增益（峰值映到自己，不依赖外推）。估计器抽成 `gainspline.py`，与实测通路共用（实测通路逐位不变）。
- 纯静态 DPA 10 / 12 / 14 bit：−62.4 / −65.3 / −65.6 → −65.7 / −77.1 / −83.9 dB（= 精确逆）。ex06 拟合表 ACLR1 −58.8 → −63.3 dBc，与精确表相同。其余输出不动（指纹 172/172）。
- 新增 `fit_info["static_nmse_db"]`；经过 DPD 的测量、网格细于时钟的运行、样本不足都抛异常。`n_bins` → `n_knots`。
- 限度：skew / 记忆下拟合有偏（200 ps → −57.6），先校 skew；单元失配跟不上（σ 1 % 差 0.6 dB）。
- README ex06 一句更正（"只差 0.5 dB"只是 EVM）；`docs/index.html` 第 9 节补上一轮漏掉的同步，两张图换新。
- 测试 3 → 10 条，十种改坏各自变红；求逆网格 1025 → 65 不变红（量过，不敏感），如实记着。见 `cairn/polar-dpd-fit.md`、CHANGELOG。

## 2026-12-16 · 实测静态提取换成带旋转的复增益样条（numbers-move：实测通路）

- **更正**：纯静态器件上的 −35 dB 静态地板不是顶箱钳位，是提取时被丢掉的旋转（0.99° = −35.22 dB）；钳位是第二层（−55 dB），箱数无关。只换样条不带旋转地板不动。
- 静态模型 = 6 均匀节点三次 B 样条的复增益，最小二乘；`rotation_deg` 单列并加回 DPA 相位表；`chain_gain` 改为满幅处增益；`n_bins` → `n_knots`，旧路径不保留。
- 纯静态器件 −35.2 → −88.0 dB；OpenDPD 残差 −37.52 → −38.68（200 MHz −33.34 → −33.80，与直拟持平）；静态链路 + polar DPD −49.9 → −64.6 dB（到码底）。
- 合成热源：旋转 14.9°，静态 −12.1 → −18.2，慢状态 −37.0 → −39.1（增益 13.3 → 15.2 dB），平稳对照差 0.44 → 0.08 dB。
- 整链 ILA 20.6 → 21.7 dB；不让 ACLR 变差的余量缩到 0.26 dB。其余输出不动（指纹 172/172）。
- 限度：0.1 满幅以下的相位仍定得弱。新测试 3 条 + 改写 1 条，五种改坏各自变红。
- 见 `cairn/measured-memory.md`「静态模型」一节（含逐项拆解表）、CHANGELOG；ROADMAP B2 那一句删除，C3 删除，A1 的引用改指 AGENTS。

## 2026-12-11 · B8：outphasing / RF-DAC 的时钟与网格分开

- 三个拓扑共用 `chain.hold_onto_grid`；outphasing 的 CFR 与分解在时钟上、两路各自保持共用网格 LO；RF-DAC 码在时钟上，新增 `RFDAC.noise_phase`。
- 预设不再传 `update_oversampling=None`。默认（os 4）逐位不变：指纹 168/172，另 4 项只变报告里的网格说明。
- numbers-move 只在显式 `oversampling > 4`：WiFi 320 噪声开 os 16 的 ACLR1，outphasing −60.13 → −53.96，RF-DAC −64.73 → −60.86 dBc。
- 噪声关与 ex22 原来的手工保持一致（RF-DAC 逐位、outphasing 1e-15）；噪声开新量：ACLR1 偏保守 0.86 / 0.73 dB，per-tone EVM 收敛。
- 新测试 5 条（替换原来断言 NotImplementedError 的那条），七种改坏各自变红。FIR 预设未分开。见 `cairn/wideband-grid.md` 新增一节、CHANGELOG；ROADMAP B8 删除。

## 2026-12-11 · pllsim 重新 pin 到 bc64cb2（analyze() 读 TDC 增益误差，polar_tx#28）

- pll_simulator 拨一格审计（#83–#86）后来请；23 个 pllsim 文件统一 bc64cb2，正文变 5 个，`adpll.py` 三方合并无冲突。
- 指纹逐位不变 172/172（含 `notes`），22 个示例输出相同；本仓预设的 `tdc.gain_error` 全是 0。
- 增益误差非零时 `analyze()` 才有新东西：LTE-20 +0.05 噪声 ⊕ 谱线 495.3 对时域 489.7 fs（以前 189.1）；新测试钉住。
- 本仓扩展补同类缺口：只给 `mod_freq_dp` 抛 `TypeError`（以前被内核悄悄丢掉）。
- 限度：EDGE 预设在有理信道上，event 引擎随码沿摆动（2074.5 / 1844.0 fs @ 20 / 21 ps）；本仓走 response，不受影响。
- AGENTS / CONTRIBUTING：GitHub 改走 `gh api` REST（内置 MCP 下线）。见 `cairn/adpll-event-engine.md` 新增一节、CHANGELOG。

## 2026-11-18 · pllsim 重新 pin 到 3d8611f（扣除式 TDC dither，polar_tx#26）

- fmcw_radar 要 pll_simulator#80 的扣除式 TDC dither；23 个 pllsim 文件统一 3d8611f，`adpll.py` 三方合并进本仓扩展件，无冲突。
- 指纹逐位不变：ADPLL 38/38、宽带 124/124、导出 43/43、22 个示例输出。dither 默认关。
- 只有 `notes` 变：BLE event 的 "never reached fout" 误报消失；event 模式多一条 "quantization follows the modulation"。
- 新测试钉住 dither 在本仓内核里被扣除（2 LSB：5.23 → 5.55 mrad，不扣则 89 mrad）、在线 dp_cal 照样收敛。
- 见 `cairn/adpll-event-engine.md` 新增一节、CHANGELOG。

## 2026-11-17 · padpd 重新 pin 到 a9220d6（numbers-move：只有整链 ILA）

- 27 个 padpd 文件统一 pin a9220d6（原 44cbcb3 + 两个 08b9725）；presets 重抽取正文不变；CascadePA 不拷（无人引用）。
- 指纹：宽带 124/124、GUI 报告、导出 43/43 逐位相同；热 PA / B2 / MP / GMP / 定点逐位相同；21/22 示例输出相同。
- 动的只有 ILA 保留最好一轮（PA_DPD d5750c2 / 70d6cc3）：ex09 整链 ILA −36.50 → −40.37 dB、ACLR −33.8 → −39.1；
  默认结构 13.0 → 15.6 dB；非静态链 4.0 → 14.7 dB。**更正**"ILA 拿频谱换 EVM"——是发散的第二轮（GMP-510 下）。
- OpenDPD 数据这轮在环境里，ex09 与 7 个原本 skip 的测试都跑了。
- 见 CHANGELOG 本条、`cairn/measured-memory.md` 更正段、`tests/test_memory_dpd.py`。

## 2026-11-16 · E1 合入与回报；默认网格确认不动

- PR #23 合入 main（0e7b7ac），CI 26/26 绿；#22 已回报结论、收敛表与 array_tx 重新 pin 的注意点（留给 array_tx 验收后关）。
- **更正下一条的"默认网格待定"**：用户确认默认网格先不动。镜像该不该建模（重建滤波 / 芯片 DPA 时钟）仍开放，ROADMAP B7 改为等口径。
- 见 `cairn/wideband-grid.md` 决定节。

## 2026-11-16 · E1（polar_tx#22）：仿真网格与 DTC/DPA 更新时钟分开；默认网格待定

- os 原来同时是网格和硬件时钟，提高 os = 换更快的芯片（读法 T 到 os 32 也不收敛）。决定预设硬件时钟是 4×，
  新增 `ChainConfig.f_clock` / 预设 `update_oversampling`：网格细于时钟时数字链在时钟上跑、输出零阶保持到网格。
- 读法 P（只换网格）：ACLR1 os 4 偏保守 0.3–1.0 dB、ACLR2 1.8–2.4 dB、可见带模板裕量 0.5–2.9 dB，per-tone EVM 已收敛，
  scalar EVM 少算下垂（至多 2.6 dB 偏乐观）；全幅模板 os 4 看不到更新时钟镜像（细网格超限 22–26 dB）。os 16 收敛，
  全幅镜像电平除外（os 32 还动 0.55 dB）。
- 默认逐位不变：宽带指纹 124/124、导出 43 文件；`update_oversampling=None` 与 issue 复现逐位相同。nr_dtc 波形透传 os 已修。
- 默认网格**没提**：提到 16 会让 WiFi/NR 模板全部因镜像 FAIL，是硬件建模问题（重建滤波 / 芯片时钟），待用户定。
  报告 conventions 加 grid 条（`polartx.grid`，与 array_tx `disclaimer_for` 同口径）。outphasing / RF-DAC 未分开。
- 坑：固定 nfft 的 ACLR 在细网格上读坏 4 dB（已按保持倍数放大）；生成器非抽取一致；EFM1 在 1e-15 上翻码。
- 分支规矩改为 feat/* → PR → main（AGENTS / CONTRIBUTING）。测试 363 → 374。
- 见 `cairn/wideband-grid.md`（盘点表、收敛表、坑）、`examples/ex22_grid_convergence.py`。

全量结果（ex22；每格 os4−os16 与判定，括号内 os32−os16，`!` = os 16 未收敛；容差 ACLR/模板 0.3 dB、EVM 0.1 dB）：

| 工况 | 读法 | ACLR1 | ACLR2 | 模板裕量 ±fs₄/2 | EVM scalar | EVM per-tone | 模板裕量 全幅 |
|---|---|---|---|---|---|---|---|
| NR FR2 400 MHz 64-QAM · DPD off · noise off | T | +9.87✗ (-3.37!) | +11.44✗ (-4.21!) | -11.49✗ (+4.37!) | +0.02✓ (-0.00) | +0.02✓ (-0.00) | -5.66✗ (+2.59!) |
| NR FR2 400 MHz 64-QAM · DPD off · noise off | P | +0.63✗ (-0.03) | +2.38✗ (-0.11) | -2.39✗ (+0.07) | -0.50✗ (+0.05) | +0.00✓ (-0.00) | +41.77✗ (+0.56!) |
| NR FR2 400 MHz 64-QAM · DPD off · noise on | T | +3.88✗ (-1.12!) | +4.14✗ (-1.18!) | -4.26✗ (+0.98!) | -0.24✗ (+0.35!) | -0.21✗ (+0.38!) | -3.80✗ (+1.36!) |
| NR FR2 400 MHz 64-QAM · DPD off · noise on | P | +0.42✗ (-0.02) | +1.75✗ (-0.09) | -0.91✗ (+0.05) | -0.05✓ (+0.01) | +0.00✓ (+0.00) | +27.08✗ (+0.55!) |
| NR FR2 400 MHz 64-QAM · DPD on · noise off | T | +9.92✗ (-3.38!) | +11.42✗ (-4.18!) | -11.35✗ (+4.77!) | +0.02✓ (-0.00) | +0.02✓ (-0.00) | -5.44✗ (+2.83!) |
| NR FR2 400 MHz 64-QAM · DPD on · noise off | P | +0.63✗ (-0.03) | +2.38✗ (-0.11) | -2.20✗ (+0.07) | -0.49✗ (+0.05) | +0.00✓ (-0.00) | +41.73✗ (+0.56!) |
| NR FR2 400 MHz 64-QAM · DPD on · noise on | T | +3.88✗ (-1.13!) | +4.14✗ (-1.18!) | -4.26✗ (+0.97!) | -0.24✗ (+0.35!) | -0.21✗ (+0.38!) | -3.79✗ (+1.37!) |
| NR FR2 400 MHz 64-QAM · DPD on · noise on | P | +0.42✗ (-0.02) | +1.75✗ (-0.09) | -0.88✗ (+0.05) | -0.05✓ (+0.01) | +0.00✓ (+0.00) | +27.10✗ (+0.55!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD off · noise off | T | +0.30✗ (-0.00) | +4.62✗ (-0.37!) | -0.32✗ (-0.01) | +0.24✗ (-0.00) | +0.24✗ (-0.00) | -0.32✗ (-0.01) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD off · noise off | P | +0.31✗ (-0.02) | +2.15✗ (-0.10) | -0.48✗ (+0.03) | -0.07✓ (+0.01) | +0.00✓ (+0.00) | +19.45✗ (+0.56!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD off · noise on | T | +0.60✗ (-0.02) | +4.05✗ (-1.13!) | -0.79✗ (-0.22) | -0.01✓ (+0.27!) | +0.01✓ (+0.29!) | -0.79✗ (-0.22) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD off · noise on | P | +0.32✗ (-0.02) | +1.75✗ (-0.09) | -0.48✗ (+0.03) | -0.03✓ (+0.00) | +0.00✓ (+0.00) | +18.88✗ (+0.55!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD on · noise off | T | +9.21✗ (-3.30!) | +10.84✗ (-3.95!) | -11.38✗ (+4.07!) | +0.02✓ (-0.00) | +0.02✓ (-0.00) | -6.08✗ (+3.02!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD on · noise off | P | +0.63✗ (-0.03) | +2.37✗ (-0.11) | -2.86✗ (+0.07) | -0.49✗ (+0.05) | +0.00✓ (-0.00) | +41.12✗ (+0.56!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD on · noise on | T | +3.88✗ (-1.13!) | +4.15✗ (-1.18!) | -4.29✗ (+0.93!) | -0.24✗ (+0.35!) | -0.21✗ (+0.38!) | -3.76✗ (+1.39!) |
| NR FR2 400 MHz, Rapp PA (the issue's) · DPD on · noise on | P | +0.42✗ (-0.02) | +1.76✗ (-0.09) | -0.93✗ (+0.04) | -0.05✓ (+0.01) | +0.00✓ (+0.00) | +27.07✗ (+0.55!) |
| WiFi 320 MHz 1024-QAM · DPD off · noise off | T | +10.52✗ (-3.57!) | — | -12.07✗ (+3.97!) | -0.04✓ (-0.00) | -0.04✓ (-0.00) | -5.86✗ (+2.88!) |
| WiFi 320 MHz 1024-QAM · DPD off · noise off | P | +0.95✗ (-0.05) | — | -2.60✗ (+0.12) | -1.46✗ (+0.13!) | -0.05✓ (+0.01) | +42.11✗ (+0.53!) |
| WiFi 320 MHz 1024-QAM · DPD off · noise on | T | +5.96✗ (-1.85!) | — | -6.66✗ (+2.05!) | +0.36✗ (-0.10) | +0.36✗ (-0.10) | -5.27✗ (+2.20!) |
| WiFi 320 MHz 1024-QAM · DPD off · noise on | P | +0.80✗ (-0.04) | — | -1.94✗ (+0.08) | -1.05✗ (+0.10) | -0.03✓ (+0.01) | +39.06✗ (+0.53!) |
| WiFi 320 MHz 1024-QAM · DPD on · noise off | T | +10.56✗ (-3.63!) | — | -11.63✗ (+3.66!) | -0.04✓ (-0.00) | -0.04✓ (-0.00) | -6.01✗ (+2.92!) |
| WiFi 320 MHz 1024-QAM · DPD on · noise off | P | +0.96✗ (-0.05) | — | -2.69✗ (+0.07) | -1.46✗ (+0.13!) | -0.05✓ (+0.01) | +42.00✗ (+0.53!) |
| WiFi 320 MHz 1024-QAM · DPD on · noise on | T | +5.97✗ (-1.85!) | — | -6.69✗ (+2.21!) | +0.36✗ (-0.10) | +0.36✗ (-0.10) | -5.25✗ (+2.18!) |
| WiFi 320 MHz 1024-QAM · DPD on · noise on | P | +0.80✗ (-0.04) | — | -2.14✗ (+0.07) | -1.05✗ (+0.10) | -0.03✓ (+0.01) | +39.05✗ (+0.53!) |
| WiFi 320 MHz 4096-QAM · DPD off · noise off | T | +10.52✗ (-3.61!) | — | -11.50✗ (+3.82!) | -0.07✓ (-0.00) | -0.07✓ (-0.00) | -5.50✗ (+3.11!) |
| WiFi 320 MHz 4096-QAM · DPD off · noise off | P | +0.95✗ (-0.04) | — | -1.85✗ (+0.07) | -2.58✗ (+0.20!) | -0.11✗ (+0.02) | +42.60✗ (+0.53!) |
| WiFi 320 MHz 4096-QAM · DPD off · noise on | T | +5.90✗ (-1.84!) | — | -6.85✗ (+1.74!) | +0.57✗ (-0.18!) | +0.59✗ (-0.19!) | -5.00✗ (+1.80!) |
| WiFi 320 MHz 4096-QAM · DPD off · noise on | P | +0.80✗ (-0.03) | — | -1.69✗ (+0.09) | -1.50✗ (+0.13!) | -0.06✓ (+0.01) | +39.40✗ (+0.53!) |
| WiFi 320 MHz 4096-QAM · DPD on · noise off | T | +10.58✗ (-3.66!) | — | -11.10✗ (+4.68!) | -0.07✓ (-0.00) | -0.07✓ (-0.00) | -5.32✗ (+3.32!) |
| WiFi 320 MHz 4096-QAM · DPD on · noise off | P | +0.95✗ (-0.05) | — | -2.25✗ (+0.07) | -2.58✗ (+0.20!) | -0.11✗ (+0.02) | +42.55✗ (+0.53!) |
| WiFi 320 MHz 4096-QAM · DPD on · noise on | T | +5.91✗ (-1.84!) | — | -6.47✗ (+2.12!) | +0.57✗ (-0.18!) | +0.59✗ (-0.19!) | -4.94✗ (+2.02!) |
| WiFi 320 MHz 4096-QAM · DPD on · noise on | P | +0.80✗ (-0.03) | — | -1.70✗ (+0.10) | -1.50✗ (+0.13!) | -0.06✓ (+0.01) | +39.42✗ (+0.53!) |
| WiFi 80 MHz 1024-QAM · defaults | P | +0.81✗ (-0.04) | — | -1.61✗ (+0.03) | -1.17✗ (+0.10!) | -0.02✓ (+0.00) | +39.40✗ (+0.53!) |
| WiFi 160 MHz 1024-QAM · defaults | P | +0.82✗ (-0.04) | — | -2.12✗ (+0.06) | -1.42✗ (+0.12!) | -0.01✓ (+0.00) | +38.25✗ (+0.53!) |
| NR FR1 100 MHz 256-QAM · defaults | P | +0.51✗ (-0.02) | +2.24✗ (-0.10) | -1.96✗ (+0.07) | -0.65✗ (+0.06) | -0.00✓ (+0.00) | +40.78✗ (+0.55!) |
| NR FR2 200 MHz 64-QAM · defaults | P | +0.47✗ (-0.02) | +2.02✗ (-0.07) | -0.86✗ (+0.02) | -0.05✓ (+0.01) | -0.00✓ (+0.00) | +27.16✗ (+0.58!) |
| outphasing WiFi 320 MHz 1024-QAM · noise off | T | +16.09✗ (-8.78!) | — | -14.08✗ (+8.31!) | -0.03✓ (+0.00) | -0.03✓ (+0.00) | -5.69✗ (+2.87!) |
| outphasing WiFi 320 MHz 1024-QAM · noise on | T | +7.04✗ (-2.59!) | — | -7.38✗ (+3.14!) | +0.04✓ (-0.09) | +0.04✓ (-0.09) | -5.51✗ (+2.71!) |
| outphasing WiFi 320 MHz 1024-QAM · noise off | P (held by hand) | +0.99✗ (-0.05) | — | -2.80✗ (+0.10) | -1.46✗ (+0.13!) | -0.05✓ (+0.01) | +37.51✗ (+0.53!) |
| RF-DAC WiFi 320 MHz 1024-QAM · noise off | T | +5.95✗ (-2.86!) | — | -4.03✗ (+0.05) | -0.04✓ (+0.00) | -0.05✓ (+0.00) | -4.03✗ (+0.05) |
| RF-DAC WiFi 320 MHz 1024-QAM · noise on | T | +4.59✗ (-1.68!) | — | -4.40✗ (+1.98!) | +0.36✗ (-0.10) | +0.36✗ (-0.10) | -4.40✗ (+1.97!) |
| RF-DAC WiFi 320 MHz 1024-QAM · noise off | P (held by hand) | +0.84✗ (-0.04) | — | -0.94✗ (+0.05) | -1.46✗ (+0.13!) | -0.05✓ (+0.01) | +59.12✗ (+0.53!) |

## 2026-11-12 · C5 了结：adpll.py 进上游内核，pllsim 单一 pin 5564c64

- `dp_cal` 改成 TDC 内核里的步进函数 + 状态向量（照上游 TDC/Kdco 校准器），浮点 LMS 用 `lms_dp_step` 适配，
  定点版提供 `kernel_view/kernel_done`；manifest 撤掉 `pin_frozen`，新增 `core/tdcspurs.py`。
- 38/38 项指纹与改前逐位相同（含定点金向量码流）；numba 编译与解释 38/38 相同，新增 CI `test-jit`。
- 解释 0.36 s / numba 0.07 s（旧循环 0.41 s）；"~1–2 Mcycles/s"更正为实测；C4 一并了结。测试 360 → 363。
- 见 `cairn/adpll-event-engine.md` C5 节、`cairn/static-gates-and-refactor.md`。

## 2026-11-12 · B1 了结：LTE-20 预设的 TDC 只覆盖 1/4 个 DCO 周期

- fmcw_radar 的反例（polar_tx#19，扫频推进 495 % 照样跟得住）触发重查；真因是 1 ps × 7 bit = 127 ps 对 513 ps，
  "推进 ≪1 UI"规则是从这一个错配置归纳的。预设按 fout 算位数，构造时检查量程，删推进量告警。
- LTE-20 event EVM −14.7 → −44.5 dB（response −53.3 不变）；余下 ~9 dB 是 TDC 按标称周期归一化，保留为物理。
- 上游 v0.9.1 的 analyze() 本能报出这个错，C5 的旧 pin 让它没到我们手里。AGENTS / CONTRIBUTING / 架构文档已更正。
- 测试 359 → 360。见 `cairn/adpll-event-engine.md`。

## 2026-11-06 · 整条数字极坐标链的金向量（datapath_golden）

- `rtl_vectors` 加 cfr_clip / phase_acc / thermo / datapath 四组；`datapath_golden` 把 `emit_datapath` 的五个块按样本串成一条，级间位宽（取高位、AM-PM 左移 5 位相减）是新写下的约定，待 PR 审阅。
- WiFi-20 突发上：削顶 0.84 %，LUT 地址 192 个（CFR 门限 0.75 FS 所以高 1/4 地址不用），DTC 平均误差 < 0.01 LSB。
- 测试 357 → 359。下一步：dsp_ip 新增 cfr_clip、dtc_phase_acc、dpa_thermo_decode 与 polar_datapath。

## 2026-11-05 · 外部 RTL 对照用金向量：DTC 抖动 / DPD LUT 流 + dp_cal 三个覆盖变体

- 新 `export/rtl_vectors.py`：三套流（dtc_random 2048、dtc_ramp 4096、dpd_lut 8960），分别与 `efm1_int_golden`、`quantize_dpd_luts`、`emit_*` 的 golden / ROM 镜像逐值相同；两次导出逐字节相同。
- `dp_cal_vectors --variant`：ble_m5pct 0.99836 / 3.28 %，sat_top 0.99778 / 2.67 %（39 % 周期饱和），narrow 0.99857 / 3.81 %；默认集不变。
- 测试 351 → 357。下一步：dsp_ip 新增 `dtc_dither`、`polar_dpd_lut` 两个 IP，`dp_cal_lms` 加三组向量。

## 2026-11-05 · 在线两点增益 LMS 定点版 + 金向量（给 dsp_ip 的 RTL 对照）

- 新 `cal/dp_cal_fixed.py`（`FixedSignSignLMS`、`golden_trace`、`DpCalFixedConfig`）与 `export/dp_cal_vectors.py`；接口与浮点 `SignSignLMS` 相同，引擎侧零改动（`adpll.py` 只调 `.step` / `.value`）。
- 同一 BLE 场景：定点尾段 0.99842 / EVM 3.178 %，浮点 0.99887 / 3.076 %；越过 1.0 用 14 919 周期（下界 3 277）。sign-sign 只看符号，e 量化到 4 bit 仍收敛（0.99675 / 3.69 %）。
- 设计选择：步长取 2⁻¹⁶ 而非 2e-5（硬件里值寄存器每步 ±1 LSB），ema 取 2⁻¹⁰ 而非 1e-3（移位）；`.value` 赋值即复位两个累加器（浮点版不复位，但引擎每次 run 前都会赋初值，记录从复位开始才能逐位重放）。
- 导出 104 004 周期、约 1.3 MB；两次导出逐字节相同。测试 342 → 351。
- 下一步：dsp_ip `ip/dp_cal_lms` pin 本 PR 合并提交（RTL + lockstep），PR 由用户审阅合并。

## 2026-10-29 · GUI 改版 P4b：旧前端退役，桌面应用窗口

- 删 Streamlit / Qt 前端、其测试、打包入口与 extra，以及 P0 为旧前端立的 `_HONOURS` 表；`polartx-gui` 改指 `webhost`。
- 桌面开 Edge/Chrome `--app` 窗口（独立持久 profile → 关窗即停服务）；二次启动复用已运行宿主。
- 坑：Windows 上 `SO_REUSEADDR` 允许两个实例绑同一端口 → `_Server` 在 Windows 关掉，测试在 windows-latest 上卡。
- Windows exe 两条 workflow 各一个 job，冒烟改为 `packaging/smoke_webhost.py`（页面、bridge、工作台、RTL），CI 也跑它。
- 真 Chromium（Xvfb）验证关窗后宿主 <0.5 s 退出。测试 353 → 342。见 `cairn/gui-redesign.md` P4b 节。

## 2026-10-29 · GUI 改版 P4a：其余页面迁入

- 九页分三组；校准、实测数据上手机；效率与回退成为工作台指标；选型一键开到工作台；FIR / 选型 /
  合路 / 良率改画图数据（charts.js 加对数轴、反向轴、分类刻度、柱状图）；RTL 导出改由桌面宿主专属提供。
- 坑：拼接时 FIR 表单落进了合路输出容器，首跑合路即被冲掉——jsdom harness 抓到。
- 测试 345 → 353。见 `cairn/gui-redesign.md` P4a 节、`cairn/android-app.md`。

## 2026-10-29 · GUI 改版 P3：基线、扫描、历史、拓扑对比

- `run_sweep` / `run_compare` 只编排 `run_chain_report`，测试要求与逐点单跑逐项相等；桥方法 `sweep` / `compare`
  与页面同次接线。基线 Δ、叠画、历史（localStorage）在页面里。
- 扫描时指标键集会变（口径残差只在差距 >1 dB 才出现）→ 按并集取、缺点为 None。
- 对比页控件与工作台撞 id，浏览器测试抓到；id 加前缀，并断言全页 id 唯一。
- 测试 339 → 345。见 `cairn/gui-redesign.md` P3 节。

## 2026-10-29 · GUI 改版 P2：一个页面三个宿主，新工作台

- 页面移入 `src/polartx/webui/www`；APK 经 Gradle assets 源目录取同一份，桌面/浏览器用 `polartx-web`
  （标准库本地服务）。工作台：规格生成控件、改参数即重算（合并请求）、canvas 画报告数据、口径与告警常驻。
- `tests/test_webui.py` 真 Chromium 对真 bridge（CI 跳过即失败）；jsdom harness 改为加载全部脚本。
  两处 break-check 均红。
- 编译版 APK：本机 Cython 编译 `presets` 后 62 个旋钮默认值与纯 Python 一致。
- 测试 331 → 339。详见 `cairn/gui-redesign.md` P2 节、`cairn/android-app.md`。

## 2026-10-28 · GUI 改版 P1：界面规格层 guispec

- 旋钮规格（默认值读签名）、指标描述、图数据（PNG 由它画出）、运行告警与计算口径都进报告；桥按旋钮 id 收值、
  可不出 PNG。三端显示告警与口径。见 `cairn/gui-redesign.md` 的 P1 节。
- 两条测试：表单默认逐位重现预设；每个旋钮拨得动。break-check 两处均红。
- 抖动和 `loop_bw` 一样只在开噪声时起作用 → 标志改名 `noise_only`；LTE event 引擎越界告警此前被报告层吞掉。
- 测试 319 → 331。

## 2026-10-28 · GUI 改版启动：路线已定，P0 六处修正

- 审视三个前端（实际运行 + 截图），提案与原型见 `cairn/gui-redesign.md` 顶部链接。用户拍板：一套
  HTML/JS 界面三个宿主、桌面先用浏览器应用窗口、分 P0–P4 五个 PR。
- P0：旋钮→预设适用表收进 `guiutil._HONOURS`（RF-DAC 不再被 DTC 位数改成 11 bit；skew 不再出现在
  outphasing / RF-DAC / BLE）；outphasing 中和 skew 时告警；Bluetooth 报带内发射（BLE LE-1M
  −22.2 dBc 通用 ACLR → ±2 MHz −56.0 dBc）与频偏；校准计算移进 `guiutil`；默认预设按名字；首页文案。
- 新测试"每个声明的旋钮都拨得动"：`loop_bw` 在噪声关时差 6e-14——两点匹配下它只整形噪声，按物理改为
  开噪声比较，不放宽容差。
- 测试 307 → 319。本机 mypy 在 main 上也报 numpy 2.5 存根错（环境，CI 不受影响），用 `--python-version 3.12` 查。

## 2026-10-13 · test-gui 的 Bus error 是 PySide6 6.12.0，不是代码：guiqt 钉 `<6.12`

- 现象：推送 008cc90 后 CI 只有 `test-gui` 红，两次（含重跑）都在 Streamlit AppTest 跑 Chain Workbench 时 Bus error（退出码 135），
  第二次的栈停在 `import pandas` 的字节码编译 + 垃圾回收里；其余 11 个任务两次都绿。
- 证据：10-03 成功运行（8a10480）与 10-13 失败运行的 `Successfully installed` 逐项比对，只有 PySide6 6.11.2 → 6.12.0 不同
  （6.12 还新拉了 PySide6_WebEngine / PySide6_Pdf）；pandas 3.0.6、pyarrow 25.0.1、streamlit 1.65.0、numpy 2.4.6 完全一致。
- 复现：本地装 CI 同版本，在未动的 main 8a10480 和 008cc90 上跑同一条命令都 SIGSEGV（退出码 139，栈在 streamlit 组件扫描线程池里）；
  装回 PySide6 6.11.2 两边都过。
- 修法：`pyproject.toml` 的 `guiqt` 额外依赖加上限 `<6.12`，带注释指向本条；CI 的 `test-gui` 装的就是这个 extra。未改任何测试。
- 教训：`test-gui` 的三个前端依赖都不钉，上游一发版就能把绿变红；`test-floor` 守的是下限，上限没人守。

## 2026-10-13 · array_tx 带回四处修正：NR 400 MHz、nr_dtc fs_bb、CartesianTX 可钉满刻度、抖动开关不换 LO 实例

- 来源：姊妹库 array_tx 里程碑 1（4 单元 FR2 阵列）vendor 了 polar_tx@8a10480 后发现的。详见 CHANGELOG 本日条目。
- `fs_bb` 的错值只影响把 `TxPreset.fs_bb` 当采样率的调用方（array_tx 没有，它用 `wf.fs`）；GUI 的报告层若显示 fs_bb 会从 400 变 491.52 MS/s。
- `fs_scale_fixed` 进 `CartesianTX`：钉到突发自身峰值时与默认逐位相同（测试）；钉住后 1.3× 的驱动被截在满刻度而不是重标定。
- 抖动"抽了再置零"：`jitter_rms_s > 0` 的所有预设逐位不变（`rng.normal(0, s, n)` 本来就是这个调用）；
  改变的只有 `jitter_rms_s = 0` + `lo_pn` + `lo_pn_seed=None` 的组合，其 LO 样本现在与开抖动时相同（测试断言差值是白抖动而非另一个 LO 实例）。
- 测试 307 项全绿；未碰示例。

## 2026-10-03 · 虚拟 DUT 的 −35 dB 地板被上游修掉，阶段 2 重测

- PA_DPD bd55928（pin 08b9725）：`ThermalReferencePA` 的 FIR 对整段连续跑，只按块换 Saleh
  参数。重拷 `pa/thermal.py` + `gain_modulation.py`（只改 docstring，免 stale）；其余 padpd
  仍 44cbcb3（逐字节相同）；CI ref → 08b9725；`vendor_check --strict` 无 DRIFT、无 stale。
- 地板测试改为断言**消失**：冻结热状态时分块 = 连续调用（8.9e-16），平稳残差 < −38 dB；
  换回旧 thermal.py 变红。
- 旧 → 新：burst 状态 / 快记忆 −31.91 / −23.33（+8.6）→ −37.00 / −23.68（+13.3）；平稳
  −33.92 / −34.04 → −41.46 / −41.90；入链 −32.0 → −37.2；τ 5.13 / 29.59 → 5.14 / 29.64；
  冷启动假性增益 5.4 → 7.6；τ×10 −11.9 → −9.7。结论方向都没变，8.6 dB 确实只是下界。
- 平稳 −41.9 不是模型容量（16 节点 / 深度 8 只多 0.2 dB），限因未查。
- 笔记 `cairn/measured-memory.md` 阶段 2 一节（坑改为"已修"，附修前修后表）。

## 2026-10-03 · 更正：padpd pin 44cbcb3 现在在 PA_DPD 的 main 上

- PA_DPD 的 `main` 今天从 3aa1c24 快进到 5adf557（含 44cbcb3），并改为默认分支；
  polar_tx 文档提交以 PA_DPD PR #1 合进 main（ebe9ec4），`claude/digital-polar-tx-dev-r0c338`
  已删。
- 10-01 / 10-02 两条 LOG 与 `vendor/__init__.py`、architecture §5、CI 注释里"44cbcb3 不在
  main 上"的说法当时成立、现已过时；三处文档改为现状，LOG 旧条目保留不动。
- CI 仍按全 SHA + `fetch-depth: 0` 取 pin：分支名两天里变了两次，这条做法是对的。

## 2026-10-02 · 记忆反演阶段 2：慢状态在合成完整源上走通，三条认识被实测改掉

- `fit_residual_memory(ch, source=)`：step 组离线辨识 τ，burst 组训练残差
  `StateConditionedSpline`；`dpa_from_complete_source`、`synthetic_thermal_source`
  （新 vendor `pa/thermal.py`、`drift.py`、`reference_pa.py`，逐字节）。
- 验收：τ 5.13 / 29.59 µs（真值 5 / 30）；burst 上状态比 SplineGMP 好 8.6 dB；预热平稳
  主采集上差 0.12 dB；缺组报错点名；入链对实测 burst −32.0 dB。故意弄坏：不预热 → 对照
  差 3.1 dB 变红；τ ×0.01 → 增益 0.4 dB 变红。
- 改掉的认识：①平稳对照要预热且够长（PA_DPD 示例主采集冷启动 54 µs，假性好 5.4 dB——
  已写进 PA_DPD `docs/02_data_interface.md` §9，PA_DPD 63cd700）；②虚拟 DUT 分块 FIR 重启
  自带 −34.9 dB 地板，阶段 2 的 NMSE 受它限制（上游问题，未改 vendored 副本，测试钉住）；
  ③状态样条按结构秩亏 49/180，条件数改报张成空间上的值，阶段 1 数字不变。
- τ 用错：×0.3～×3 不敏感，×10 太慢反而差 12 dB——要测不要猜。
- **更正阶段 0 的 LOG**：44cbcb3 所在分支 `claude/digital-polar-tx-dev-r0c338` 后来被删，现在
  从 `claude/lucid-einstein-58n326` 可达，仍不在 main；文档改为"分支名会变、SHA 不会"。
- 分支 `feat/slow-memory`，PR #6。笔记 `cairn/measured-memory.md` 新增阶段 2 一节。

## 2026-10-01 · 记忆反演阶段 1：残差 GMP 进 chain.memory，"19 dB 是记忆"经住了对照

- `measured.py`：`static_prediction` / `fit_residual_memory` / `load_measured_dpa(with_memory)`，
  训练对 (静态输出, 实测输出) 除以 `chain_gain` 到链路尺度，前 80% 训后 20% 验。
  极坐标链路 `run()` 一行未动，`chain.py` 只改 `memory` 的 docstring。
- 数字（验证集）：160 MHz 静态 −19.95 / 无记忆残差 −19.97 / GMP-510 −37.5 / SplineGMP
  −37.7（直拟 −38.7，发表 −39.2）；200 MHz −20.54 / −20.56 / −33.3（发表 −33.7）。
  无记忆对照只买 0.02 dB → **19 dB 全是记忆**，不是分箱静态模型抹平了形状。
- 入链（峰值放到实测满量程、同采样率）：极坐标 DPD 静态 −32.0→−49.9，有记忆
  −19.75→−19.94；整链 ILA（GMP-510 结构）−19.75→−36.5，默认结构只 13 dB；
  ILA 让 ACLR 变差 4 dB，如实记。npz 往返逐位相同。链路+残差对实测 −37.8。
- 两个口径坑进 `cairn/measured-memory.md`：尺度必须等于链路 y 的尺度；对齐只做
  整数延迟（小数重采样让合成 DUT 复合从 −52 掉到 −46.6 dB）。
- 与方案出入：SplineGMP 条件数低 1.4 个量级而非 2–3；静态 64 箱地板 −35 dB 来自
  顶部稀疏箱钳位、与箱数无关（留待后定项，未动）。ROADMAP B2 改写。
- 分支 `feat/measured-memory`，两个 commit（阶段 0 / 阶段 1），PR #5。

## 2026-10-01 · 记忆反演阶段 0：padpd 子树重拷到 44cbcb3，差异归因为"全是上游前进"

- 疑问是 `pa/{base,gmp,memory_polynomial}.py` 与上游主干差 42/15/20 行是谁动的。
  全克隆 PA_DPD 后逐字节对照钉定 blob 44f9ee99：三个文件（以及其余 8 个 stale 文件）
  的 vendored 副本与钉定 blob **零差异**，本地从未改过——不需要回游，也不进 manifest。
- 上游变化内容：`lstsq_fit` 加 keyword-only 的 weights / penalty（默认同旧行为）、
  `basis_cond`、MP 的 `n_coeffs`/`gain_curve`、ILA 跳过末轮无用的 `model(x)`、
  psd 加 −200 dB 地板、hb_import 改用 `data/io.read_csv_columns`。重拷全部 19 个
  padpd 文件到 44cbcb3，新 vendor `pa/spline.py`、`pa/spline_state.py`、
  `gain_modulation.py`、`data/complete.py`，抽取 `pa/presets.py`（manifest 记 hash）。
- 验证走 dump-比对协议（`static-gates-and-refactor.md`）：ILA 链 EVM −20.12→−68.64、
  ACLR −27.21→−52.99、OpenDPD 160/200 静态 NMSE −19.93/−20.60、PSD/CFR/对齐输出
  哈希——重拷前后 JSON 逐字节相同。test_memory_dpd / test_measured / test_vendor_* 全绿。
- 校验器新增 `pin_frozen`：pllsim 的 adpll/frac 两条 pin 是**故意**停在 d7be4712
  （C5），以前 `--strict` 永远红；现在报 *frozen* 并带原因，`--strict` 可过而信息不丢。
  `__init__.py` 校验器不跟踪（裁剪版包装），`pa/__init__` 的注册表扩到全部 vendored 模型。
- 跨库往返：PA_DPD 侧写的 GMP npz 进 `tests/data/`，vendored `load_model` 读回后输出一致到
  浮点精度（BLAS 求和顺序在 macOS / 下限 job 差 1 ulp，`array_equal` 被 CI 抓到）。基线 323 passed。
- 坑：44cbcb3 是 PA_DPD `claude/digital-polar-tx-dev-r0c338` 的头，**不在其 main**（3aa1c24，
  落后 21 个提交）；CI 的 sibling checkout 要钉全 sha + `fetch-depth: 0`。

## 2026-09-30 · B7 收口：outphasing 两路共用一个 LO，3 dB 差距整个消失

- 修法绕开 `chain.py`：`DTCPMConfig.lo_pn_seed`（None 逐位不变；整数 = LO 样本走
  `default_rng([seed, 1])` 独立流），`OutphasingTX.run` 每次浅拷贝分支链钉住本次 seed。
  抖动/dither 仍独立；Ideal/ADPLL 无 LO 模型不受影响。改了 `phasemod/` 一个字段
  三行逻辑——用户看过 B7 说"继续"，视为放行；`chain.py` 仍未动。
- **更正**：阶段 1 说 outphasing 差 3 dB 是"两分支满功率、相噪不相消"，阶段 3 说
  其中约 3 dB 是独立 LO。实测是**全部**：共用 LO 后 −39.84 vs −40.00（地板差 0.4 dB，
  4 符号 −0.3），与选型器共模预算 0.44 一致；独立 LO 时 5.1 / 4.0 dB。原因：这条链
  地板由 LO 主导（−49），DTC 量化/抖动（−67/−55）各多付 5.5 dB 也不露头。
- 教训：分支级噪声"独立"要逐个来源问一遍，共享的硬件块（LO）不能跟着运行 seed 走。
- 数字变动：ACLR −49 → −53 dBc，分支相位 1 dB 容忍度 0.74° → 0.51°；ex19/ex20/README
  同步。ROADMAP B7 删除。分支 `feat/outphasing-shared-lo`，PR #4。

## 2026-09-30 · 阶段 3：选型器四候选，两个建模缺口被对照测试揪出

- `selector.py` 四候选：outphasing = DTC 地板逐项 +10log10(PAPR/2)（分支恒满幅）
  + 失配闭式（带内占比 −7.5 dB 为链路实测常数）；RF-DAC = 两轴量化/OSR + 抖动
  + 镜像 −IRR。效率各按自己的律在截断瑞利分布上积分，与链路差 < 0.01。
- **决定**（方案文档"阶段 3 前得定"）：排序 = 可行 → 达标 → 达标者中效率最高 →
  EVM 最低；`eta_avg_min` 为硬门槛。达标后的 EVM 裕度不值钱、效率值钱。
  验收：BLE 仍 ADPLL；320 MHz 4096-QAM 不选 outphasing（差 7.3 dB、效率更低）。
- **更正阶段 2**：RF-DAC 链没有 LO 相噪，同台表 −42.4 dB 比选型器乐观 15 dB。
  补 `RFDACConfig.lo_pn/lo_loop_bw`（同 DTC 字段与生成器），预设带同一 LO；
  RF-DAC 改为 −40.0 dB，与极坐标持平——两者同被 LO 限住。抽象没变，数字变了。
- **更正阶段 1 的认识**：outphasing 链两路 LO 相噪独立抽（seed/seed+1），真机共模；
  链路里 outphasing 比极坐标差的 ~5 dB 中约 3 dB 由此而来。修它要碰主链，记
  ROADMAP B7；选型器默认共模（`outphasing_shared_lo`），对照测试显式用 False。
- 一个模型边界：截断瑞利在 PAPR 3.4 dB（8DPSK）时削顶质量 11%，自身 PAPR 3.9 dB。
- ex20 加"最敏感旋钮 1 dB 容忍度"列：skew 0.03 ns / 分支相位 0.74° / I/Q 相位 0.62°。
  三前端经 `run_selector_report` 同步拿四行 + 效率 + 四曲线，`appbridge.py` 未动。
- 分支 `feat/selector-three-topologies`（叠在 `feat/rfdac-tx` 上），PR #3，base 先指
  #2 的分支，#2 合并后自动转 main。本地 317 passed / 11 skipped（+README 计数已修）。

## 2026-09-30 · RF-DAC 拓扑阶段 2：第三种架构进同一张表

- 按方案文档做：`rfdac.py`（I/Q 两阵列，失配复用 `dpa/mismatch.py`，I/Q 失衡 /
  LO 泄漏 / 抖动，`iq_cells` 效率律）+ `cartesian.py`（`CartesianTX` 吃同一个
  `ChainConfig` 只读 `cfr_papr_db`，其余字段非默认即 `UserWarning` 点名）。
  `CartesianResult` 自实现同名指标——这是第三个结果类，仍没有 isinstance 分派。
  `chain.py` / `ChainConfig` / `PolarResult` 未改一行。
- 五条验收成测试并有实测值：理想链 EVM 差 0.001 dB；单音镜像 = 解析 IRR 39.61 dB
  （精确），调制 EVM 退化贴 −IRR；I 阵列 INL/DNL 与 `DPA.inl_dnl()` 逐元素相等；
  6 dB 回退 42.5% < SCPA 50.9%、burst 平均 28.3% < 42.8%；`env_skew_s` 告警且逐位相同。
- 一个断言前提被实测推翻：10 bit 6+4 分段阵列 1% 失配只让误差到 −72 dB，比 CFR
  地板低 30 dB，EVM 不动。改为断言误差功率随 σ_cell 20 dB/十倍（实测 20.0），
  EVM 不变反而是分段的物理结论。另：4× 过采样把 3/4 量化噪声推到带外，8 bit
  只差 0.3 dB，分辨率测试用 6 bit（差 3 dB）。
- ex20 同台表（加噪）：极坐标 −40.0 / −58 / 42.8%；outphasing −37.1 / −49 / 40.0%；
  RF-DAC −42.4 / −60 / 28.0%。线性最好效率最差，教科书取舍成立。
- 判断：抽象第三次站住。下一步抽 `TXResult` Protocol 的信号仍是报告层出现
  isinstance，`ex20` 里的 `hasattr(res, "rfdac")` 是目前唯一一处分派，留待后定。
- 分支 `feat/rfdac-tx`，PR #2，CI 全绿（含 vendor-drift）。本地 303 passed / 11 skipped。

## 2026-09-30 · Outphasing 拓扑阶段 1：抽象站住了

- 按方案文档做：兄弟类 `OutphasingTX` 包住 `PolarTX` 跑两路恒包络分支，
  `OutphasingCombiner`（isolated / Chireix）合路，预设 `.tx` 别名进注册表。
  `chain.py` / `ChainConfig` / `PolarResult` 未改一行——抽象的核心检验。
- 五条验收全部成测试并有实测值：理想链 EVM 差 0.000 dB；1° 相位失配退化 vs 闭式
  预算差 0.35 dB 且单调；isolated 效率 = η_pa·E[cos²θ]（1e-9）、Chireix 43.9% >
  isolated 10.9%；θ>80° 占比 21%；`env_skew_s` 逐位无效而极坐标退化 20 dB。
- 同台表（ex19，真实 DTC + Rapp DPA）：EVM −37.1 vs −40.0，ACLR −49 vs −58，
  效率 Chireix 40.0% / 极坐标 42.8%。3 dB 差的物理：两分支满功率、相噪不随包络
  回退且两路独立不相消——这是拓扑本身的代价，不是实现 bug。
- 判断：抽象站得住。"兄弟类 + 同名指标方法 + 预设别名"两次（FIR、outphasing）
  都没碰主链；下一步该抽 `TXResult` Protocol 的信号是报告层出现 isinstance，
  目前没有。已知取舍：Chireix 负载调制只进效率律。
- 容器回收后环境被清空（pytest、Qt GL 库），`apt-get update` 后补装即可；
  main 基线在此环境下是 265 passed / 7 errors 而非 272，全是 `libEGL` 缺失。
- 分支 `feat/outphasing-tx`，PR #1。CI 11/12 绿；`vendor-drift` 红的根因是
  `pll_simulator` 已转 private，Actions 默认 token 取不到（`PA_DPD` 同 job 正常），
  `--fail-on-skip` 正确拒绝了 22 个不可校验文件——与本 PR 无关，main 同样会红。
  已加 `SIBLING_READ_TOKEN || github.token` 回退，需仓库 secret 或改回 public。

## 2026-09-13 · 查证 C3：上游已自行修复，顺势把 pllsim 子树推进到 931cfaf

- 任务是"把 `np.trapezoid` 的修法推回上游、由上游 agent 决定"。**查证后没有上报**：
  上游 `1b0f308` 早已自修，写法（两侧 `vars(np)`）比本仓更稳，还配了真的 numpy
  下限 job；扫过上游 `src/` 无同类残留。ROADMAP C3 的前提已不成立，按事实重写。
- 顺势完成 C3 后半句：`pllsim` 子树 39 个文件推进到 `931cfaf`（+2684/−516），
  补入上游新依赖 `core/jit.py`、`core/boundaries.py`；`jitter.py` 的本地补丁删除，
  manifest 3 条 → 2 条。**19 个配置逐值比对完全一致**，272 passed 不变。
- `adpll.py` / `frac.py` 没跟进，是结构性原因：上游把逐周期循环搬进 jit kernel
  （两条路径要求逐位一致、per-cycle 禁 numpy 数组操作），而本仓扩展每周期回调
  Python 对象做在线两点校准。记为 ROADMAP C5，不是待办漏项。
- 由此带出的真陷阱已堵：混合 pin + 浅 checkout 会让校验器**跳过**那两个唯一有
  本地改动的文件，而跳过原本不算失败。CI 改 `fetch-depth: 0` 并加
  `--fail-on-skip`（变异验证过）。细节见 `cairn/static-gates-and-refactor.md`。
- Android 编译集 42/101 是 2026-08-25 的实测，分母现已 103，**分子未重测**——
  历史记录一律不改，另立 ROADMAP C6。

## 2026-09-12 · 工程体检后的四批整改：静态闸门、类型、文档锚定、拆报告层、打包

- 体检（只读）结论：主干健康——277 项测试 0 失败、自身覆盖率 92.8%、vendor 0
  漂移、bandit 无中高危；短板全在工程外围。决策与教训见
  `cairn/static-gates-and-refactor.md`。
- **1a** ruff 进 CI（版本钉死），抓出 3 处真引用丢失 + 18 处死导入。
- **1b** mypy 进 CI。根因是 `ofdm_ref` / `fir_tx` 用 `object` 当占位，让穿过它的
  一切都不可检查；顺出 `seed=None` 下带 pilot 的波形死在算术里等真问题。
- **2** `docs/architecture.md` 补到文件级（14 个模块此前只有目录级概括），
  新增 `tests/test_docs_consistency.py` 两方向卡死，README 计数改为可核对的数。
- **3** 拆 `run_chain_report`（168 行 D(29) → A(3)），计算与绘图分离。验证不靠
  "套件还绿"：19 个配置的指标与图上每个 artist 逐值比对完全一致（协议见专题文档）。
- **4** 打包元数据：11 个 classifier（对着 trove 列表核过）、`[project.urls]`、
  PEP 561 `py.typed`（实测在 wheel 里）；版本两处一致与 py.typed 的"标记 +
  package-data 缺一不可"由 `tests/test_packaging.py` 卡死。ROADMAP C1 改写未删。
- **修订**：1b 声称的"mypy clean"是假的——本地 mypy 装在 uv 独立环境里看不见
  numpy/PySide6，把一切退化成 `Any`；CI 同环境跑出 9 个错（8 个真该修）。已在
  专题文档教训区就地更正并写明堵法。
- 未做（需授权）：合回 `main`；tag / release / PyPI（ROADMAP C1 剩余、C2）。

## 2026-08-25 · Android 面：Chaquopy + WebView，解释版与编译版

- 按 `python-android-apk` 技能全流程做完：可行性闸门 → appbridge → android/ 骨架
  → Cython 编译变体 → CI。详见 `cairn/android-app.md` 与 `docs/android.md`。
- 闸门结论 Python 3.10（scipy 的 Android wheel 到此为止），依据是姊妹库
  `pll_simulator` 同样三个二进制依赖的 14 次实测构建，不是推断——本仓代理封了
  `chaquo.com`，所以本地跑不了 Gradle，那是 CI 的事。
- 编译集 **42/101 模块**，用"删掉 .py 后套件仍过"证明：干净 venv 装 wheel、
  确认无 `.py` 可回退、**242 passed / 12 skipped**。
- 编译到底买到什么：**带对照组**测的，且第一次对照就失败（搜索串写错），
  改对后才成立——散文全无，**字面常量全在**。
- 工作区中途被容器回收静默退回 `22b7519`，从 origin `reset --hard` 恢复；
  Python 环境同时被清空，重装后 Qt 的 GL 库缺失使 `test_gui_qt` 从 skip 变
  ERROR，补装 `libegl1` 等后**真的跑起来**：全量 **264 passed / 10 skipped**。
- **真机侧载做了，暴露出一个真 bug**：构建全绿、APK 能装，但**运行按钮全无反应**
  ——`applyLang()` 的 `textContent` 把 21 个 `<label data-zh=…>` 包着的控件全删了。
  纯文本 parity 测试结构上看不见这类"运行时被销毁"。补了静态不变量 + jsdom
  真 DOM harness（CI 独立一步直接跑 node，不走会 skip 的包装）。详见
  `cairn/android-app.md`。
- **首次真构建：解释版成功（83.9 MB artifact），编译版挂在 `cpow` 未声明**。
  修在工具链（`-include complex.h` / `-lm` / 仅交叉路径的 `-Wl,--no-undefined`），
  不是移除模块——扫过生成 C 才发现 13/42 个模块都会调 `cpow`。详见
  `cairn/android-app.md`。
- **第二次构建否掉了那个修法**：带着 `-include complex.h` 仍报同一条错——
  **Bionic 在该 API 级别没有 `cpow` 这个函数**。真开关是 `-DCYTHON_CCOMPLEX=0`
  （Cython 自带复数实现，只用实数 libm）。上一次的"对照验证"做在了 glibc 上，
  而缺的从来不是 glibc 的声明——交叉编译的验证必须在目标侧约束下做。
- **同一版还把 CI 弄红了，我当时没看**：`test_android_parity.py` 裸 `read_text()`
  走 locale 编码，Windows runner 的 cp1252 撞上页面里的中英双语串，14 项挂
  `UnicodeDecodeError`（10 个 job 只红这 1 个）。已收口到统一的 UTF-8 helper。

## 2026-08-18 · Project Cairn 初始化

- 在已成熟的项目上做 retrofit：`polartx` 此时已有 238 项测试全绿、18 个 examples、两个 GUI、40 次提交。
- 配置：`git_policy: track`（本仓文档全公开，知识层同样公开最一致）、provider **暂缓对接**、`language: zh`、`migration_mode: inventory_only`。
- 原有的 `CLAUDE.md` 不是丢弃而是**升格**：内容整体搬进 `AGENTS.md` 并补上 Cairn 的规则层，`CLAUDE.md` 退化成一行 `@AGENTS.md` 存根。差异见本条下面的"初始化对 CLAUDE.md 的影响"。
- 本项目**不建** `cairn/ROADMAP.md`：根目录已有 `ROADMAP.md`（只写未完成项），再建一份会重演"两个文件抢同一个名字"的老问题。AGENTS.md 的阅读顺序里直接指向根目录那份。
- 历史清单（`inventory_only` 的产物）：见 `cairn/history-inventory.md`。
- 细节见 `AGENTS.md` 与 `.cairn/config.yaml`。
