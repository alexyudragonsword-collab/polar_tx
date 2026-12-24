<img src="docs/icon.png" width="120" align="right" alt="polartx icon">

# polartx — 数字极坐标发射机（Digital Polar TX）行为级仿真

面向 RFIC 系统设计的数字极坐标发射机 Python 行为仿真库，覆盖两种架构、一条可组合的信号链。

**图文设计指南**（中英双语）：浏览器打开 [`docs/index.html`](docs/index.html)——设计原理、九个成套示例的图文解读、经验教训、复现方法。

| 文档 | 读者 | 内容 |
|---|---|---|
| 本文件 | 想**用**这个库 | 快速开始、架构对照、结果表、路线图 |
| [`docs/index.html`](docs/index.html) | 想**理解**设计取舍 | 图文设计指南，13 节，中英双语 |
| [`docs/architecture.md`](docs/architecture.md) | 想**改**这个库 | 模块地图、数据流三个对象、实现要点、"加东西改哪里" |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | 要**提交**改动 | 测试/vendor/GUI/口径的约定——每条都有测试或 CI job 背书 |
| [`CHANGELOG.md`](CHANGELOG.md) | 想知道**怎么走到这一步** | 按开发轮次的变更记录，含被推翻的结论 |
| [`ROADMAP.md`](ROADMAP.md) | 想知道**还差什么** | 只写未完成项：被外部阻塞的、已知模型缺口、明确不做的 |
| [`docs/android.md`](docs/android.md) | 要**改 Android 版** | 可行性闸门、版本集、编译版实测买到了什么、刻意不做的功能 |
| [`AGENTS.md`](AGENTS.md) | 用 AI agent 开发 | 仓库级规则与导航（Project Cairn 入口）。`CLAUDE.md` 只有一行 `@AGENTS.md`，Codex 直接读 `AGENTS.md` |
| `examples/ex01`–`ex22` | 想看**可执行的例子** | 22 个成套脚本，CI 每次 push 全部跑一遍 |

```
Waveform → [CFR] → polar split → 包络路径（量化/skew/DPA 幅度码）─┐
                              └ 相位路径（PhaseModulator）────────┤→ DPA 重构 → EVM/ACLR/Mask/PSD
```

| 架构 | 相位调制器 | 应用 | 带宽 |
|---|---|---|---|
| **窄带** | ADPLL 两点调制（`ADPLLTwoPoint`，response/event 双引擎交叉验证） | 蓝牙 BLE GFSK、4G LTE | ≤ 20 MHz |
| **宽带** | 开环 DTC 相位调制器（`DTCPhaseModulator`，逐样本向量化） | WiFi 6/7、5G NR | ≤ 320 MHz |

相位路径引擎改编自姊妹库 [`pll_simulator`](../pll_simulator)（ADPLL/DTC/DCO/相噪/ΣΔ/LMS），波形与指标基础设施改编自 [`PA_DPD`](../PA_DPD)（OFDM/QAM/EVM/ACLR/Mask/CCDF/CFR/延迟对齐）——见 `src/polartx/vendor/`（逐文件注明出处，单一接缝，可随时切回 pip 依赖）。

## 快速开始

```bash
pip install -e .          # numpy / scipy / matplotlib
pytest tests/             # 419 个测试函数（参数化后实收更多）：物理量断言 + 与 padpd 逐位回归
python examples/ex01_ble_gfsk_adpll.py      # 图落在 examples/out/

polartx-gui               # 工作台：本地服务 + Edge/Chrome 应用窗口，关窗即退出
                          # （与 Android 是同一个页面；改参数即重算；只依赖标准库）
polartx-gui --tab         # 改用默认浏览器的普通标签页（Ctrl+C 停止）
```

**Android APK**：`android/` 用 Chaquopy 把真的 CPython + numpy/scipy/matplotlib 装进 APK，UI 是 WebView，计算全在本地，**零权限**。手动触发的 *Android APK* workflow 一次产出**两个** APK——解释版，以及把模块 Cython 编译成 `.so` 的编译版（50 / 117 个模块），这个集合由 CI 的 `compiled-wheel` job 每次 push 重新证明——同一集合编给 runner、
删掉 `.py` 后全量套件仍过（**更正 2026-12-22**：原写"上一次真机构建实测 42/101……分子待重测"，那是 2026-08-25 的数；
其间新加的五个建模模块因为没人把它们加进列表，一直以字节码出货，见 [`docs/android.md`](docs/android.md)）（`strings` 拿不到 docstring 了，但字面常量仍在——实测边界见 [`docs/android.md`](docs/android.md)）。两者由 `inspect_apk.py` 门禁证明确实不同。

**Windows 免安装 exe**：两条手动触发的 GitHub Actions 各打一个 onefile exe——`windows-exe`（PyInstaller：快、自解压）和 `windows-exe-nuitka`（Nuitka：MSVC 真编译、启动快、构建慢）。exe 就是 `polartx-gui`：起本地服务、用 Windows 自带的 Edge 开应用窗口，关窗即退出（控制台窗口保留，是服务日志）。上传前在 runner 上用 `packaging/smoke_webhost.py` 冒烟：页面及其资源、bridge、一次工作台运行、桌面专属的 RTL 导出，全部经冻结后的 exe。从 Actions → Run workflow 触发，下载 `polartx-gui[-nuitka]`。

```python
from polartx import ble_1m_adpll, wifi_dtc

p = ble_1m_adpll()                          # BLE LE-1M @ 2.44 GHz, fref 32 MHz
res = p.tx.run(p.make_waveform(600), seed=1)
print(res.evm(), res.check_mask()[0])       # 相位轨迹 EVM、BLE 发射 mask

p = wifi_dtc(bw=320e6, qam=4096)            # WiFi 7 @ 1.28 GS/s 基带
res = p.tx.run(p.make_waveform(), seed=1)
print(res.evm().db, res.aclr())             # -39.6 dB, ACLR ~ -58 dBc
```

## 首期结果（预设默认值）

| 链路 | 配置 | EVM | ACLR / Mask |
|---|---|---|---|
| BLE LE-1M | ADPLL 两点，环路 BW 100 kHz，−112 dBc/Hz DCO | 2.7%（相噪限制） | mask PASS |
| BLE，直通点增益误差 5% | 同上（两点校准规格图见 ex01） | 6.4% | — |
| BT EDR2 π/4-DQPSK / EDR3 8DPSK | 同一 ADPLL 相位路径 + **非恒包络** SRRC 包络路径（PAPR ~3.2 dB） | DEVM 1.8% / 1.8%（限值 20/13%） | mask PASS |
| WiFi 6 80/160 MHz 1024-QAM | 11-bit dithered DTC + 10-bit DPA + CFR 8.5 dB | **−40.9 / −39.5 dB** | −54/−58 dBc，PASS |
| WiFi 7 320 MHz 4096-QAM | 同上，WiFi-7 级锁定 LO | **−39.6 dB**（−38 达标） | −58 dBc，PASS |
| LTE 20 MHz 64/256-QAM（M2） | ADPLL 两点 @122.88 MHz + 压缩性 DPA + polar DPD | **−53.3 dB**（无 DPD −37.2） | ACLR1 −62.6 dBc，SEM PASS |
| 5G NR FR1 100 MHz 256-QAM（M3） | 开环 DTC @3.5 GHz，30 kHz SCS，491.52 MS/s | **−37.1 dB**（−29 达标） | ACLR1 −61.4 dBc，OBUE PASS |
| 5G NR FR2 200 MHz 64-QAM（M3） | 开环 DTC @28 GHz，120 kHz SCS，983.04 MS/s，毫米波 LO 受限 | **−27.6 dB**（−22 达标） | ACLR1 −47.5 dBc，OBUE PASS |

> **宽带行（WiFi / NR）是在 DTC / DPA 的更新时刻读的**：预设的硬件时钟是 4×（WiFi 4·BW，NR 4·FFT·SCS），默认网格与它相同，于是保持（ZOH）的 sinc 下垂与镜像不在网格上。ex22 把网格细化到 16×/32×、时钟不动：ACLR1 在这里**偏保守** 0.3–1.0 dB、mask 带外裕量（±fs/2 内）偏保守 0.5–2.9 dB，per-tone EVM 已收敛，scalar EVM 少算下垂（偏乐观至多 2.6 dB，4096-QAM）；表里的 PASS 只覆盖网格的 ±fs/2（WiFi ±2·BW），而更新时钟首镜像（约 −17 dBc，未滤波）落在时钟频率上——WiFi 在模板之内（模板到 5·BW），NR 在模板末点之外、按 `MaskSpec.at` 末值延平的约定照样计入——细网格上 WiFi/NR 模板因此全部 FAIL（超限 22–26 dB）。报告的 conventions 会写明这一条（`polartx.grid`）。详见 [`cairn/wideband-grid.md`](cairn/wideband-grid.md)。

关键设计数据（examples 复现）：

- **两点调制**：response（线性化 z 域，整帧秒级）与 event（逐参考周期引擎）两引擎在失配全扫描上 EVM 吻合 <0.3%；匹配时 EVM 与环路带宽无关（测试固化）。
- **DTC 分辨率设计图**（ex03）：相位量化 EVM 与解析式 `(2π/2^B)/√12·√(1/osr)` 差 <0.2 dB；4096-QAM 需 ~10 bit，一阶误差反馈 dither 省 ~1 bit；INL 正弦项杂散、ZOH 更新时钟镜像均与闭式预测吻合（1–2 dB 内，测试断言）。
- **AM/PM skew**（ex04）：DPA 之后还有公共延迟（观测通路、群延迟）时用 `cal.estimate_skew_joint`，它把 skew 与公共延迟分开读（纯延迟下各 0.01 ps；要复数观测与调制器实际相位），包络检波式的 `estimate_env_skew` 会把那个延迟读成 skew。160 MHz 下 0.5 ns skew 即把 EVM 从 −39.5 打到 −21.8 dB；互谱相位斜率估计一遍到 0.5 ps 以内（0.0003 采样；LTE-20 上 10 ps 以内，0.0012 采样），校正后完全恢复（**更正 2026-12-21**：原写"估计精度 0.05 采样"，那是测试的容差不是实测；它等于 78 ps，足以让其后的 polar DPD 拟合在 14 bit 上丢 10 dB，测试已收到 0.005 采样。估计器量的是包络相对其命令的延迟，AM 与 PM 共同的延迟也会被读成 skew，见 `cairn/polar-dpd-fit.md`）——极坐标架构最尖锐的损伤，就是这条链的核心卖点。
- **带宽扩展**（ex02）：80 MHz OFDM 极坐标分解后包络/相位路径 99% 占用带宽 2.1×/3.2×；幅度域 hole punching 的 EVM 代价闭式可算（测试断言到 0.01 dB）。
- **π 跳变与直通 DAC 范围**（ex05，M2）：8DPSK 裸相位轨迹需要 fs/2=16 MHz 直通范围；2 MHz DAC 只削 1% 采样但环路"宿醉"使 DEVM 崩到 40%、ACP 恶化 ~20 dB（粗 mask 反而仍 PASS——**ACP 才是敏感指标**）；轨迹侧 2 MHz 斜率限制（矢量 hole punching）以 −32 dB 轨迹代价换回 DEVM 2.4%/零削波。OFDM polar 相反：LTE20 相位斜率 P99≈2×BW，直通 DAC 必须整体覆盖（test_lte_chain 固化）。
- **polar DPD 与两点校准**（ex06，M2）：AM-AM/AM-PM 逆 LUT 使 LTE EVM −37.0→−53.3 dB、ACLR1 −43.1→−63.2 dBc；由链路观测量拟合的 LUT（`PolarDPD.fit`，前向复增益样条求逆）与精确模型反演逐项相同（EVM −53.3、ACLR1 / ACLR2 −63.2 / −64.0 dBc；**2026-12-23**：原 −63.3 / −64.5，`response` 引擎的噪声改读参考时刻记录后远端高了 0.9–2.9 dB，见 `cairn/rxband-noise.md`），在纯静态 DPA 上 10 / 12 / 14 bit 都跟到精确逆（−65.7 / −77.1 / −83.9 dB）（**更正 2026-12-16**：原写"只差 0.5 dB"说的是箱均值拟合的 EVM（−52.6）；它的 ACLR1 / ACLR2 是 −58.8 / −59.3 dBc，差 4.5 / 5.2 dB，输出功率还低 0.26 dB，14 bit 静态 DPA 上停在 −65.6 dB。本句其余数字按 ex06 现状重测，原写 −37.2 / −44.5 / −62.6。见 `cairn/polar-dpd-fit.md`）。离线两点增益估计一发命中（注入 3%，估计 3.00%，EVM 恢复到噪声极限）。在线 sign-sign LMS 有定点版（`cal/dp_cal_fixed.py`，整数状态、每步 ±1 LSB=2⁻¹⁶）：BLE 5% 增益误差下尾段均值 0.9984、EVM 3.18%（浮点 0.9989、3.08%），金向量由 `python -m polartx.export.dp_cal_vectors` 导出供 RTL 逐位对照。RX 频段噪声解析预算 −145 dBc/Hz@45 MHz 量级（连续时间输出；参考时刻上的记录是 −141）。

## 包结构

```
src/polartx/
├── vendor/            # pllsim / padpd 改编移植子集（出处注释 + 单一接缝）
├── waveforms/         # Waveform 容器；BLE GFSK；BT EDR/EDGE（SRRC、线性化 GMSK C0）；通用 OFDM（SCS 可配，含 SC-FDMA/导频/前导）
├── polar/             # 极坐标分解/重构、hole punching、带宽扩展分析
├── phasemod/          # ★ PhaseModulator ABC；ADPLLTwoPoint（双引擎）；DTCPhaseModulator
├── dpa/               # 单元阵列失配（√N 律）、AM-AM/AM-PM、码表 DPA、Doherty/多核合路
├── chain.py           # ★ ChainConfig + PolarTX + PolarResult
├── fir.py             # 双抽头混合域 FIR TX（RFIC'26 类 MLO 陷波），与主链同口径
├── impairments.py     # 分数延迟 skew、ZOH、包络量化
├── cal/               # skew / 两点增益（含在线 LMS）/ DTC LUT / polar DPD / GMP 记忆 DPD
├── metrics/           # EVM/ACLR/PSD/mask/SEM/BLE Δf/EDR DEVM/接收机式 EVM/RX 频段噪声
├── analysis/          # 解析对照：DTC / 包络量化噪底、INL 杂散、ZOH 镜像（RX 频段噪声预算在 metrics/）
├── measured.py        # 实测数据通路（OpenDPD 格式）→ 测量定标 DPA
├── montecarlo.py      # 良率分析（spec 化、进程池并行）
├── export/rtl.py      # 定点化 + Verilog / Verilog-AMS 导出 + 金向量
├── selector.py        # 架构选择器（解析打分：ADPLL / DTC / outphasing / RF-DAC 四候选）
├── presets.py         # ★ 端到端预设（标准链路 + 文献对标）
├── guiutil.py         # ★ GUI 背后的全部计算（可脱离 GUI 测试）
├── guispec.py         # 前端契约：旋钮规格、指标含义、图数据格式
├── appbridge.py       # 单函数 JSON 桥（手机 WebView 与桌面宿主共用；逻辑都在 guiutil）
├── webhost.py         # 桌面/浏览器宿主：标准库本地服务 + 应用窗口
└── webui/www/         # 唯一的界面（HTML/JS），三个宿主显示同一份；Android 工程在仓库根 android/
```

带 ★ 的是新人最先要读的五个文件；逐模块说明与"加东西改哪里"见
[`docs/architecture.md`](docs/architecture.md)。

## 建模口径与已知边界

- **仿真网格 ≠ 更新时钟**（polar_tx#22）：宽带预设的 `oversampling` 是网格，`update_oversampling`（默认 4）是 DTC / DPA 的更新时钟（`ChainConfig.f_clock`）。网格细于时钟时，整条数字链（CFR、极坐标分解、DPD、量化与 dither、DPA 编码）仍在时钟上跑，输出零阶保持到网格上，抖动按每次更新、LO 相噪在网格上——提高 `oversampling` 只换网格，不换芯片。默认两者相同（与分开之前逐位一致）。`update_oversampling=None` 回到旧行为（时钟随网格，提高 os 等于把 DTC/DPA 换快）。outphasing 与 RF-DAC 预设同样处理（2026-12-11 起；此前它们的时钟随网格）：outphasing 的 CFR 与分解在时钟上、两路分支各自保持并共用一份网格上的 LO，RF-DAC 的 I/Q 码在时钟上；只有双抽头 FIR 预设的时钟仍是它的网格。WiFi 预设的时钟在 WiFi 计划上（BW × 4），NR 突发在 FFT 网格上（FFT × SCS × 4，是前者的 1.2288 倍），所以 NR 上的 outphasing / RF-DAC 用 `nr_outphasing` / `nr_rfdac`（2026-12-24：时钟在 FFT 网格上，同 `nr_dtc`；os 4 上与"WiFi 预设 + 时钟随网格"逐位相同）；把 NR 突发交给 WiFi 预设会被拒绝，报错里写了出路。
- 波形保真度（F1–F4 升级后）：numerology 全部正确且逐位回归；**LTE 预设默认 SC-FDMA 真实上行**（PAPR 低 1.7 dB，平均效率 35.9→41.4%）；**EDGE 用数值提取的线性化 GMSK C0 脉冲**（提取 NMSE 自检，真实 GMSK 频谱裙，EVM 按规范对理想波形参考）；**BLE Δf2max 符号内最大值/99.9% 判据/漂移指标**齐备，调制指数容差窗有测试；OFDM 可选**导频 + 前导**与接收机式 EVM（`metrics.ofdm_rx.evm_rx`，确定性 CPE 完全恢复有证明；对快相噪已量化口径差 <1 dB）。**信道编码刻意排除**：TX 损伤链路上没有任何指标在比特映射之后测量。mask 仍为工程化模板。
- `ADPLLTwoPoint` response 模式是线性化模型（无 TDC 回绕、dither×调制耦合）；杂散类结论以 event 模式与解析预测背书。event 模式逐参考周期（解释执行约 0.3 Mcycles/s；装了 numba 时 vendored 内核编译，约 1.5 Mcycles/s，与解释执行逐位一致，CI `test-jit` 卡住），长帧验证用短段。
- 幅度域 hole punching 钳制包络动态范围与包络带宽，但相位路径保留 π 翻转（DTC 按 mod 2π 处理）。相位轨迹平滑已实现（`phase_interp="linear"|"smooth"` + `phase_slew_max_hz`），结论是**固定斜率上限下 smoothstep 因窗口加宽 1.5× 反而输给线性插值**（轨迹 EVM 与 ACP 双输，测试固化），故默认 `linear`。
- LO 相噪用"环内平坦"锁定近似（`lo_loop_bw`）。
- **mask 口径**（`metrics/sem.py`）：内置模板全部标记 `source="stylized"`，`is_conformance=False`——**工程近似，不是认证条款**（本仓无法访问 3GPP/IEEE 原文，不臆造限值）。但测量口径已按仪器惯例实现：限值按 mask 声明的 **RBW 积分**（LTE/NR 1 MHz、BLE/WiFi 100 kHz）而非逐 FFT bin 比较，因此裁决不再随 `nfft` 漂移；并**分开报告带内/带外裕量**——带内相切会把总裕量恒钉在 0.00 dB（18.6 dB 余量与 4.9 dB 余量读数相同），`mask OOB margin [dB]` 才是随设计变化的数。要做合规预判：用 `MaskSpec(basis="dBm_in_rbw", source="<条款号>")` 填入真实表格即可，`is_conformance` 会自动转真。
- **EVM 均衡口径 ↔ 实测仪器的对应**（比对论文/上测试仪时先看这条）。链路默认用 **scalar** EVM，好让频率相关（记忆型）失真保持可见；真实矢量信号分析仪按标准做**逐子载波均衡**（802.11 用前导 LTF 信道估计，3GPP 用参考信号 FDE），对应本库的 **per-tone**。两者只在存在频率响应的损伤上分叉：AM/PM skew 0.5 ns 时 scalar −21.8 dB vs per-tone −27.5 dB（差 5.6 dB），所以报告在该差值 >1 dB 时会自动补一行 `EVM per-tone eq [dB]`。干净链路上两者只差 ~0.5 dB，文献对标不受影响。**CPE 两种口径都不去除**，但实测这些预设 CPE 仅 0.01–0.6°（LO 锁相后相噪被高通整形到符号率以上），报告直接给出 `CPE rms [deg]`。
- **频谱仪口径不存在任何补偿**：ACLR/mask 是功率域测量，没有均衡器可言，因此 skew 的频谱再生**完全暴露**——且比 EVM 更早报警。WiFi 160 MHz 实测：0.2 ns skew 时 per-tone EVM 还有 −34.4 dB（1024-QAM 勉强可用），mask 已经 **FAIL**、ACLR 从 −58 掉到 −37.3 dB。这与 ex05 在 EDR 上得到的结论一致——**能骗人的是 EVM，说实话的是 ACP**。

## 里程碑（均已完成）

> 这一节是**已完成**能力的清单。还没做的事在 [`ROADMAP.md`](ROADMAP.md)，
> 完整的开发过程在 [`CHANGELOG.md`](CHANGELOG.md)。

- **M2 — 已完成**：LTE 20 MHz 全链路（fft/信道带宽解耦 numerology、E-UTRA ACLR1/2、风格化 SEM）、polar DPD（精确反演 + 测量拟合）、离线两点增益估计、直通 DAC 范围模型 + 矢量 hole punching、BT ACP、RX 频段噪声解析预算。
- **M3 — 已完成**：5G NR FR1/FR2 链路（38.104 numerology、NR OBUE/ACLR）、开环 DTC 增益/INL LUT 校准（CW 训练两次迭代，INL 杂散 −47→−92 dBc，残差达量化地板）、两点增益**在线** sign-sign LMS（event 引擎逐周期挂钩，5% 误差收敛到 0.1% 内、EVM 回到匹配噪声底）、DPA 交织（首镜像梳齿抑制 >15 dB 并推到 N×f_dpa）、post-DPA 记忆效应挂钩（线性记忆被 per-tone 均衡吸收的教科书行为有测试固化）。
- **T1–T3（评审补强轮）— 已完成**：CI workflow（多平台 pytest + offscreen GUI + iverilog job）与 Windows exe 打包 workflow；**DPA 效率模型**（SCPA class-D 律，polar 的核心卖点定量化）；三个**文献级对标**；**供电推压 AM→PM**（静态 LUT 与 GMP-ILA 均无法修复的损伤，测试固化）；response↔event **PSD 级回归**；BLE 分数信道；DTC dither 码路径 **RTL**（Verilog≡整数金向量≡浮点引擎恒等式，三方逐位一致）；**并行 Monte Carlo**（spec 化、进程池、扩展抽取）；配置 JSON 序列化（GUI 存取）；**EDR 整包**时序与分段指标；**功率 ramp**（max-hold 瞬态 ACP 度量——Welch 平均看不见 keying 瞬态，这本身是个教训）。
- **M4 — 已完成**：
  - **功率检波 skew 校准**（`estimate_skew_by_acp`）：只用带外功率观测的试探延迟搜索+抛物线细化，2.3 ns 注入恢复到 0.25 ns 内——芯片上只有功率检波器时的现实方案。
  - **整链 ILA-GMP 记忆 DPD**（`cal/memory_dpd.py`，vendored ILA）：把整条极坐标链（压缩 DPA+AM-PM+线性/三次记忆）当黑盒 PA 拟合，EVM −19.8→**−68.8 dB**、ACLR −27.2→−54.2 dBc（52 系数）。关键发现：链路满量程必须固定（`fs_scale_fixed`），逐次归一化会让"PA"非静态、ILA 收益封顶在 ~4 dB（测试固化）。
  - **相位插值形状研究**：固定斜率上限下 smoothstep 因窗口加宽 1.5× 反而比线性插值差（轨迹 EVM 与 ACP 双输）——诚实结论入测试。
  - **Monte Carlo 良率**（`polartx.montecarlo`）：逐芯片种子抽取 DPA 失配/DTC 增益/skew；参考案例 40 芯片 skew σ=0.5 ns：良率 5% → 逐芯片 skew 校准后 **70%**。
  - **双 GUI**：Streamlit 网页版（`gui/`，`streamlit run gui/Home.py`）与 PySide6 原生桌面版（`polartx.guiqt`，`polartx-gui` 入口，计算在工作线程、matplotlib 画布内嵌、offscreen 冒烟测试）——**六页**：链路工作台 / 校准实验室 / Monte Carlo / FIR+Doherty（RFIC'26 对标 + 多核合路）/ 架构选择器 / RTL-AMS 导出，计算全部在可脱离 GUI 测试的 `polartx.guiutil`。有测试固化"每个 `bench_*` 都能从 GUI 到达"，防止库先行、GUI 落后。（更正说明，2026-10-29：这两个前端已在 GUI 改版中退役，见下一条。）
- **GUI 改版（P0–P4）— 已完成**：三份手写前端（Streamlit、Qt、Android 页面）已经漂移并算错过（DTC 位数旋钮被当作 RF-DAC 的 DAC 位数发出），合并为**一套 HTML/JS 界面、三个宿主**：手机 WebView、桌面应用窗口、浏览器标签。控件由 `guispec` 从预设签名生成（全取默认时与预设逐位相同、每个旋钮拨动必改输出，均有测试）；工作台改参数即重算，带基线、单控件扫描、历史与拓扑并排对比；FIR/合路/选型/良率报告返回图数据由页面自绘；RTL 导出只在桌面宿主出现。Streamlit 与 PySide6 前端及其 extra 已删除，`polartx-gui` 改指新宿主。过程与坑见 `cairn/gui-redesign.md`。
  - **RTL 导出**（`polartx.export.rtl`）：polar DPD 双 LUT（12b 幅度/14b 有符号相位）定点化 → `$readmemh` ROM Verilog + 自校验 testbench + 金向量 CSV，iverilog 零失配验证（256 向量）。
- **补强轮 2（评审加固 + 三个新特性）— 已完成**：
  - **真实 CI 首跑核实**：CI 触发在 `push:`，多平台矩阵（Ubuntu 3.10/3.11/3.12 + Windows + macOS）+ offscreen GUI + iverilog RTL + build 全部在真实 GitHub Actions 上**全绿**（此前误以为只在容器内跑过）。
  - **Vendor 漂移检查**（`tools/vendor_check.py` + CI job）：逐文件解析出处头，对照钉定上游分类 verbatim/adapted/extended/extracted（后两类以 body sha256 钉在 `vendor_manifest.json`），未申报改动即 DRIFT 非零退出；当前 37 verbatim + 1 extended（adpll 两点扩展）+ 1 extracted（frac）无漂移。
  - **架构选择器**（`polartx.selector`，仿 `pllsim.selector`）：给定需求排序**四种拓扑**——窄带 ADPLL 两点、宽带开环 DTC、outphasing（两路 DTC 分支 + Chireix）、笛卡尔 RF-DAC——并给建议。物理口径——四者共用综合器相噪；DTC 多付量化/抖动/INL 地板；ADPLL 环内 FM 无此地板但直通 DAC 覆盖 ~50 MHz 封顶；outphasing 继承 DTC 地板且每项独立分支噪声多付 10log10(PAPR/2) dB（两路恒满幅），再加分支相位失配闭式项（带内占比是链路实测常数）；RF-DAC 付 I/Q 两轴量化（摊到过采样率上）+ LO 抖动 + 镜像 −IRR。效率各按自己的律在截断瑞利包络分布上积分（与链路实测差 < 3 个点）。**排序规则**：可行 → 达标 → 达标者中效率最高 → EVM 最低；`eta_avg_min` 可把效率变成硬门槛。校准两点（0.2%）下窄带（BLE/LTE-20）判 ADPLL、宽带（WiFi/NR）判 DTC（达标且效率最高），320 MHz 4096-QAM 不会选 outphasing；未校准（0.5%）优势 ~10 MHz 即崩（正是在线两点校准的价值）。
  - **更全 RTL/AMS 导出**（`export/rtl.py` 扩展）：DPA 分段温度计译码器（金向量温度计字为 Python 大整数——127 段需 2^127−1，溢出 int64）、polar CFR 削波级、DTC 相位累加器数据通路，三者 iverilog 零失配；DPA 的 **Verilog-AMS `wreal` RNM** 模型（数字↔模拟协仿桥，烘焙 LUT 自校验 <1e-8）。
  - **多核 / Doherty 功率合路模型**（`dpa/combiner.py`）：N 核（主+峰）电流合路，信号（AM-AM/AM-PM 交接拐点、核间增益/相位失配）与效率（两区负载调制**导出**——理想 class-B 平顶、class-C 双凸；n_way=3 扩展 Doherty）皆由合路物理推出而非拟合；相位失配损耗与插损分离、失配蒙卡良率、`to_dpa_specs()` 直接入链。WiFi 80 MHz 1024-QAM 平均效率 43%→58% @ 同 −40.7 dB EVM。

## Examples

| 脚本 | 内容 |
|---|---|
| `ex01_ble_gfsk_adpll.py` | BLE 频率轨迹/眼图、EVM vs 两点失配设计图（双引擎）、Δf1/Δf2、BLE mask、相噪分解 |
| `ex02_polar_bandwidth_expansion.py` | 极坐标带宽扩展、包络零点、hole-punch 权衡 |
| `ex03_dtc_phase_modulator.py` | DTC 分辨率设计图（含 dither）、INL 杂散 vs 预测、ZOH 镜像、LO 相噪贡献 |
| `ex04_wifi_polar_chain.py` | WiFi 80/160/320 EVM/ACLR/Mask 总表、星座图、CFR CCDF、skew 灵敏度与校准闭环 |
| `ex05_edr_pi_jump.py` | π 跳变问题：直通 DAC 范围 × 轨迹斜率限制对 DEVM/ACP/mask 的联合影响 |
| `ex06_lte20_polar_chain.py` | LTE20 全链路：DPD on/off/拟合、两点校准、E-UTRA ACLR/SEM、RX 频段预算、DPA 特性反演 |
| `ex07_nr_polar_and_cal.py` | NR FR1/FR2 链路与星座、DTC LUT 校准前后频谱、在线两点 LMS 收敛轨迹、DPA 交织镜像 |
| `ex08_m4_dpd_mc_rtl.py` | ACP 搜索 skew 校准、整链 ILA-GMP 记忆 DPD、Monte Carlo 良率直方图、DPD LUT RTL 导出+iverilog |
| `ex09_measured_dpa.py` | **OpenDPD 真实 DPA 实测数据**：AM-AM/AM-PM 提取（一条复增益样条，最小二乘；带采集的整体旋转，一直跟到满幅）、静态极坐标 NMSE（≈−20 dB，与含记忆 GMP 的 −39 dB 差距即器件记忆）、实测特性入链 + polar DPD（−32.5→−64.6 dB，10 bit 码的量化底；12 / 14 bit −76.0 / −83.1）；**记忆从同一份实测反演成残差 GMP-510 进 `chain.memory`**（`polartx.measured.fit_residual_memory`）：验证集 NMSE 静态模型 −19.99 / 加无记忆多项式 −19.99（0.00 dB——19 dB 确实全是记忆）/ 加残差 **−38.7**（200 MHz −33.8，发表 −39.2 / −33.7；与 PA_DPD 直拟的 −38.7 / −33.8 持平）、SplineGMP 同精度条件数低 23×；记忆进链后极坐标 DPD 只买 0.2 dB，整链 ILA 买回 **21.7 dB**（EVM −19.74 → −41.45，ACLR −38.3 → −38.6 dBc；**更正 2026-11-17**：原写的 16.7 dB 与 ACLR 变差到 −33.8 是 ILA 第二轮发散的结果，PA_DPD a9220d6 的 ILA 只保留不比最好一轮差 1 dB 以上的迭代。**更正 2026-12-16**：静态提取从 64 箱均值换成复增益样条后本行数字全部重测，此前是 −19.95 / −19.97 / −37.5（200 MHz −33.3）、polar DPD −32→−50、ILA 20.6 dB，见 CHANGELOG）。需 `git clone --depth 1 https://github.com/lab-emi/OpenDPD.git ../OpenDPD` |
| `ex10_dpa_efficiency.py` | **效率——polar 存在的理由**：SCPA vs class-B 回退效率律、各预设调制平均效率（恒包络 85% → WiFi CFR8.5 43%）、CFR 深度的效率-EVM 权衡 |
| `ex11_benchmarks.py` | 文献级对标（数字 polar TX 代际扫描 2005→2024）：Staszewski JSSC'05 EDGE（DEVM 2.0% vs ~2–3%）、Madoglio ISSCC'14 LTE-20（−31.1 vs ~−30 dB）、**Ben Bassat ISSCC/JSSC'20 Intel WiFi 6**（160 MHz 1024-QAM，裸 −28.6 / DPD −38 dB）、**Degani RFIC'24 Intel WiFi 7**（16nm FinFET，3.3V SC-DPA，320 MHz 4096-QAM/MCS13，EVM −37 属 −38 dB class，SCPA 峰值效率 34.7%）；802.11n 老对标保留为可导入历史锚点 |
| `ex15_fir_notch_mlo.py` | **Borokhovich RFIC'26 Intel FIR+Doherty polar DTX（WiFi MLO）**：双抽头混合域 FIR 陷波器（`polartx.fir`，两条 DPA 链延迟合路，`H=1+e^{-jωD}`），陷波偏移可配（陷在共存 RX 信道抑制发射机带外噪声），实测机理——**FIR 只陷相关内容**故实际深度受随机噪底限制（确定性 ~25 dB，含随机噪底 ~9 dB）；恒 BW·Δf 律；数字 Doherty 6 dB 回退效率凸起（35% vs SCPA 23%） |
| `ex12_supply_pushing.py` | 供电推压 AM→PM：6 dB/倍频程律、静态 LUT 与 ILA 均无法修复（GMP 基不表达纹波积分相位）、BLE 分数信道扫描（EVM 平坦） |
| `ex13_packet_and_ramp.py` | EDR 整包（GFSK 头→guard→8DPSK 载荷分段指标）、功率 ramp 设计图（max-hold 瞬态 ACP：硬开关 −20 → 2 µs ramp −56 dBc） |
| `ex14_fidelity.py` | 波形保真：SC-FDMA vs CP-OFDM（低 PAPR→更高 polar 平均效率）、接收机式 EVM（前导信道估计 + 导频 CPE 跟踪）、EDGE 线性化 GMSK C0、BLE 认证 Δf2max/调制指数容差 |
| `ex16_architecture_selector.py` | **架构选择器（四候选）**：目标制式决策表（BLE/LTE→ADPLL，WiFi/NR→DTC；outphasing 与 RF-DAC 同表打分、报效率）+ EVM-带宽交叉图（校准两点 vs 未校准 ADPLL 曲线、~50 MHz 覆盖封顶、outphasing / RF-DAC 两条带宽无关曲线） |
| `ex17_rtl_ams_datapath.py` | **更全 RTL/AMS 导出**：CFR 削波 + DTC 相位累加器 + DPA 温度计译码器（iverilog 零失配）+ DPA Verilog-AMS `wreal` RNM 模型（数字↔模拟协仿桥，LUT 自校验） |
| `ex18_doherty_combining.py` | **多核/Doherty 合路**：效率-回退（单核 vs 2/3 路、理想-B vs class-C）、核间失配交接拐点 + 蒙卡良率、Doherty-DPA 入 WiFi 链（平均效率 43%→58% @ 同 EVM） |
| `ex19_outphasing_vs_polar.py` | **Outphasing（LINC/Chireix）vs 极坐标同台**（`polartx.outphasing`，兄弟类包住同一条 WiFi 160 MHz 链跑两路恒包络分支）：同波形同 CFR 同 DTC 同 DPA 同 seed 的一张表——EVM −39.8 vs −40.0 dB（两路分支共用一个 LO 后两者同被 LO 限住；阶段 1 两路独立抽 LO 相噪时是 −37.1）、ACLR −53 vs −58 dBc、平均效率 Chireix 40% / isolated 10% vs 极坐标 43%、θ>80° 占比 21%；分支谱比信道宽得多；各自最敏感的旋钮（极坐标 AM/PM skew 对 outphasing 逐位无效；outphasing 的分支相位失配 1° 与闭式预算差 0.35 dB） |
| `ex20_three_topologies.py` | **极坐标 vs outphasing vs 笛卡尔（RF-DAC）三架构同台**（`polartx.cartesian` + `polartx.rfdac`：I/Q 两组电流单元阵列直接画星座，无包络路径、无相位路径，与 DPA 共用同一套单元失配模型、同一个 LO 相噪）：一条命令一张表——EVM −40.0 / −39.8 / **−40.0** dB（三者同被同一个 LO 限住）、ACLR −58 / −53 / −60 dBc、平均效率 **43% / 40% / 28%**（RF-DAC 付 \|I\|+\|Q\| 交 I²+Q²，6 dB 回退 42.5% vs SCPA 50.9%），再加各自最敏感旋钮的 **1 dB 容忍度**：极坐标 AM/PM skew 0.03 ns、outphasing 分支相位 0.51°、RF-DAC I/Q 相位 0.62°；全库效率律 vs 回退一张图；RF-DAC 的 I/Q 失配 EVM 贴着 −IRR 闭式（0.1 dB/1° → IRR 39.6 dB）；`env_skew_s` 传给 RF-DAC 链会**告警而不是静默无效** |
| `ex21_slow_memory.py` | **慢状态（热）记忆从"完整源"实测容器反演**（`polartx.measured.dpa_from_complete_source`，无硬件：合成源来自 vendored 自加热虚拟 DUT `ThermalReferencePA`，写盘再读回）：`step` 组离线辨识 τ **5.14 / 29.64 µs**（真值 5 / 30）；`burst` 组上残差阶梯 静态模型 −18.2 / +无记忆 −19.0 / +仅快记忆 SplineGMP −23.9 / **+慢状态 −39.1 dB**（慢状态独占 15.2 dB），而在预热的平稳主采集上慢状态只差 0.08 dB（快记忆 −43.5）——不可观就不该变好；入链（DPA + 状态记忆，冷启动）对实测 burst −39.1 dB；τ 用错的代价（×10 慢时反而差 12.5 dB）。（**更正 2026-12-16**：静态提取换样条后重测；此前静态 −12.1 里有 6 dB 是提取时丢掉的 10° 旋转，阶梯是 −12.1 / −18.8 / −23.7 / −37.0、慢状态 13.3 dB。）虚拟 DUT 冻结热状态时与连续调用逐采样一致（PA_DPD 08b9725 修掉了此前钉住所有数字的 −35 dB 分块 FIR 重启地板） |
| `ex22_grid_convergence.py` | **宽带链的网格收敛**（polar_tx#22 / array_tx E1）：容差先写死（与 os 16 比 ACLR 0.3 dB、EVM 0.1 dB），FR2 400 MHz（默认 DPA 与 issue 里的 Rapp PA）、WiFi 320 MHz 1024/4096-QAM，DPD 开/关 × 噪声开/关，两种读法——时钟随网格（T：每档都是更快的芯片，永不收敛）与时钟钉在 4×（P：只换网格，os 16 收敛）；P 下 ACLR1 os 4 偏保守 0.3–1.0 dB、ACLR2 1.8–2.4 dB、±fs/2 内 mask 裕量 0.5–2.9 dB，per-tone EVM 已收敛，scalar EVM 被下垂拉低至多 2.6 dB，全幅模板在 4·BW 的更新时钟镜像上 FAIL（os 4 看不到）；outphasing / RF-DAC 在 WiFi 320 MHz 与 NR FR2 400 MHz（`nr_outphasing` / `nr_rfdac`）上各一点，同样两种读法（P 下 ACLR1 偏保守 0.4–1.0 dB，per-tone EVM 已收敛；NR 上读法 T 到 os 32 仍每档变好 1–9 dB）；三个拓扑的库内路径与手工保持在噪声关时一致（outphasing 差 1e-15 的舍入）|

## 许可 / License

MIT（见 [`LICENSE`](LICENSE)）。`src/polartx/vendor/` 下是两个姊妹仓库的改编副本，
逐文件注明来源 commit 与路径，沿用其上游条款；`tools/vendor_check.py` 记录了
拷贝了什么、本地改了什么、为什么改，CI 的 `vendor-drift` job 每次 push 校验。

版本历史见 [`CHANGELOG.md`](CHANGELOG.md)：按开发轮次记录每一轮做了什么、为什么，
以及几处结论被推翻的地方（上面的路线图小节给的是现状，CHANGELOG 给的是到达路径）。
