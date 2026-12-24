# polar_tx 架构说明 / Architecture

写给要**改这个库**的人。只想用的人看 `README.md` 和
[`docs/index.html`](index.html)（图文设计指南）；写代码的约定看
[`CONTRIBUTING.md`](../CONTRIBUTING.md)。

---

## 1. 一句话结构

整个库只有**一条**信号链。两种架构（窄带 ADPLL 两点、宽带开环 DTC）不是
两条链路，而是同一条链路里换掉一个对象：

```
Waveform ─→ [CFR] ─→ polar_split ─┬─ 包络 u(t) ─→ 归一化/DPD/skew/量化 ─┐
                                  │                                    ├─→ DPA(code, θ) ─→ y ─→ 指标
                                  └─ 相位 θ(t) ─→ PhaseModulator ──────┘
```

`PhaseModulator` 是唯一的架构开关：

| 换成 | 得到 | 典型应用 |
| --- | --- | --- |
| `ADPLLTwoPoint` | 窄带 polar TX | BLE、BT EDR、LTE ≤20 MHz |
| `DTCPhaseModulator` | 宽带 polar TX | WiFi 6/7 ≤320 MHz、5G NR ≤200 MHz |
| `IdealPhaseModulator` | 调试基准（相位直通） | 分离幅度路径的问题 |

**这个设计是有代价换来的收益**：因为其余每一级（CFR、分解、包络量化、
skew、DPA、指标）都是共用的同一份代码，窄带和宽带的结果可以直接比较，
不需要"两边口径不同"的免责声明。改动共用级时请保持这个性质。

## 2. 模块地图

```
src/polartx/
├── waveforms/        激励：base.Waveform 是所有下游代码看到的唯一形状
│   ├── base.py       Waveform 容器 + require_ofdm_ref()（缺参考直接抛错）
│   ├── ofdm.py       通用 OFDM 引擎（SCS 可配；WiFi 预设与 padpd 逐位一致）
│   ├── ble.py        GFSK（BT=0.5, h=0.5），恒包络
│   └── edr.py        π/4-DQPSK / 8DPSK（EDR），含线性化 GMSK C0 脉冲
├── polar/split.py    极坐标分解/重构 + 带宽扩展分析 + hole punching
├── phasemod/         ★ 架构开关
│   ├── base.py       PhaseModulator ABC + PhaseModResult(phase_out, diagnostics)
│   ├── adpll_tp.py   两点调制，双引擎（见 §4）
│   └── dtc_openloop.py  开环 DTC：量化/dither/增益误差/INL/抖动/LO 相噪
├── dpa/              数字 PA
│   ├── dpa.py        码表化 DPA（预计算后向量化）
│   ├── mismatch.py   温度计+二进制阵列失配 → 幅度表/INL/DNL
│   ├── characteristics.py  AM-AM/AM-PM：ideal | scpa | lut
│   └── combiner.py   Doherty / 多核合路 + Outphasing 合路（isolated / Chireix）
├── chain.py          ★ ChainConfig + PolarTX + PolarResult（见 §3）
├── fir.py            双抽头 FIR TX（RFIC'26 类 MLO 陷波），与主链同口径
├── outphasing.py     Outphasing（LINC/Chireix）TX：兄弟类包住 PolarTX 跑两路恒包络分支，
│                     合路器在 dpa/combiner.py；与主链同口径（见 §6 "新发射机拓扑"）
├── rfdac.py          RF-DAC：I/Q 两组电流单元阵列（失配复用 dpa/mismatch.py）、I/Q 失衡、
│                     LO 泄漏、时钟抖动（DTC 口径）、I²+Q² / (|I|+|Q|) 效率律
├── cartesian.py      数字 I/Q TX：CartesianTX 只读 ChainConfig 的 cfr_papr_db，包络/相位路径
│                     字段忽略并告警；CartesianResult 自带同名指标方法
├── impairments.py    分数延迟 skew 注入、ZOH、包络量化
├── cal/              校准
│   ├── skew.py       AM/PM 路径延迟失配：估计（包络检波式 / 与公共延迟联合）+ 修正
│   ├── twopoint.py   两点调制直接路径增益标定（离线估计器；在线 LMS 在调制器里）
│   ├── dp_cal_fixed.py  在线两点增益 sign-sign LMS 的定点版（逐位真值，可直接挂 `dp_cal`；
│   │                 RTL 对照用 `golden_trace`；只依赖 numpy，可单独 vendor）
│   ├── dtc_cal.py    开环 DTC 增益/INL 标定，从解调相位误差反推
│   ├── polar_dpd.py  极坐标 DPD：幅度/相位双 LUT，每个数字极坐标 TX 都有的那一对；`from_dpa` 反演码表，
│   │                 `fit` 从一次链路测量估前向复增益样条再求逆（见 `cairn/polar-dpd-fit.md`）
│   └── memory_dpd.py 笛卡尔记忆 DPD（GMP），包住整条极坐标链
├── metrics/          指标（`__init__.py` 汇出 EVM/ACLR/PSD/CCDF 等 padpd 指标）
│   ├── masks.py      各制式谱模板（`source="stylized"`，不是认证限值）
│   ├── sem.py        SEM 检查，按仪表的测量口径
│   ├── aclr_ext.py   多偏置 ACLR，蜂窝测量口径
│   ├── ble_metrics.py  BLE 调制质量：Δf、瞬态 ACP（stylized RF-PHY 口径）
│   ├── dpsk.py       EDR DPSK 载荷的差分 EVM（DEVM）
│   ├── ofdm_rx.py    接收机式 OFDM EVM：preamble 信道估计 + pilot CPE 跟踪
│   └── rxband.py     双工偏置处的 RX 频段噪声——FDD polar TX 的经典预算（连续时间口径，与时域引擎对过）
├── analysis/responses.py  解析对照：DTC / 包络量化噪底、INL 杂散、ZOH sinc 与镜像（RX 频段噪声预算在 metrics/rxband.py）
├── grid.py           仿真网格 vs DTC/DPA 更新时钟：一次运行的网格够不够细（报告 conventions 的 grid 条，
│                     与 array_tx `disclaimer_for` 同口径）与收敛判定 `grid_verdict`（ex22）
├── gainspline.py     静态模型的估计器：`y ≈ u·G(幅度)`，G 为三次 B 样条复增益的最小二乘闭式解；
│                     `measured.py`（实测采集）与 `cal/polar_dpd.py`（链路自校准）共用这一份
├── measured.py       实测数据通路 → 测量定标的 DPA 模型 + 残差记忆：OpenDPD 采集给快记忆
│                     （GMP-510），"完整源" npz 的 step / burst 组给慢状态（τ 辨识 +
│                     StateConditionedSpline）；`synthetic_thermal_source` 是无硬件的合成源
├── montecarlo.py     良率分析（spec 化、进程池并行）
├── export/rtl.py     定点化 + Verilog/Verilog-AMS 导出 + 金向量
├── export/dp_cal_vectors.py  定点两点增益 LMS 的金向量：BLE 场景逐参考周期的输入码与值码（默认 + 三个覆盖变体）
├── export/rtl_vectors.py  `emit_datapath` 各块（DTC EFM1、DPD LUT、CFR、相位累加、温度计码）与整条数字链（`datapath_golden`）的整数金向量流，供外部 RTL 逐样本对照
├── selector.py       架构选择器：给定需求，ADPLL / DTC / outphasing / RF-DAC 四候选解析打分
│                     （EVM 预算 + 各自效率律在截断瑞利分布上的平均；先达标再比效率）
├── presets.py        ★ 端到端预设（标准链路 + 文献对标）
├── guiutil.py        ★ GUI 背后的全部计算（可脱离界面测试）
├── guispec.py        前端契约：每个预设的旋钮（默认值读自预设函数签名）、指标含义、
│                     图数据格式与 matplotlib 渲染；只描述，不算物理
├── appbridge.py      页面的单函数 JSON 桥（薄封装；手机经 JavascriptInterface，桌面经 webhost）
├── webhost.py        桌面/浏览器宿主（`polartx-gui`）：标准库本地服务，GET 页面、POST /call 转
│                     appbridge；开 Edge/Chrome 的 --app 窗口（独立 profile），关窗即停服务
├── webui/www/        **唯一的界面**：index.html · app.js · charts.js · style.css；APK 把它当 assets
└── vendor/           改编移植区（见 §5）；下面只列 polartx 代码直接调用的 padpd 模块
    └── padpd/
        ├── pa/base.py · gmp.py · memory_polynomial.py   PAModel 接口、lstsq_fit、GMP / MP
        ├── pa/spline.py · spline_state.py   B 样条 MP / GMP（低条件数）与慢状态调度（阶段 2）
        ├── pa/thermal.py · drift.py · reference_pa.py   自加热虚拟 DUT（两极热网络驱动漂移状态）与它的 W-H 内核
        ├── pa/presets.py     gmp_opendpd_510 / mp_opendpd_500（抽取；DDR-Volterra 未 vendor）
        ├── pa/saleh.py · hb_import.py   Saleh、Wiener-Hammerstein（HB 导入）
        ├── gain_modulation.py   阶跃探针录音离线辨识慢增益调制 τ（阶段 2）
        ├── data/complete.py   "完整源"npz 容器：burst / step / cal_rx / atten / op 五组采集
        ├── data/align.py · dataset.py · io.py · opendpd.py   对齐、IQDataset、CSV/MAT/OpenDPD 读入
        ├── dpd/ila.py        ILA 预失真（cal/memory_dpd.py 用）
        ├── metrics/*.py · cfr.py · waveform/*.py · deploy/fixed_point.py   指标、CFR、OFDM/QAM、定点
```

带 ★ 的是新人最先要读的五个文件。

这张表是**文件级**的，并且由 `tests/test_docs_consistency.py` 卡死：新增一个
模块而不在这里给它一行，测试直接红；反过来，这里写了一个不存在的文件名也红。
之前 `cal/`、`metrics/`、`guiqt/` 只有目录级的一行概括，14 个模块的文件名一个
都查不到——那正是"改代码前必读"读不出东西来的状态。

## 3. 数据流三个对象

**`Waveform`**（`waveforms/base.py`）——激励和它的"真值"打包在一起：
`x`（复基带）、`fs`、`bw`、`kind`（`"ofdm"` / `"gfsk"` / `"dpsk"`）、
`ofdm_ref`（参考星座网格）、`meta`（numerology）。下游按 `kind` 分派，
所以加一种新调制 = 加一个 `kind` + 在 `metrics` 里给它一个评分函数。

**`ChainConfig`**（`chain.py`）——不属于相位调制器、也不属于 PA 的一切。
关键在于它是**架构无关**的：同一个 `ChainConfig` 驱动两种架构。最常用的
几个旋钮（`env_skew_s`、`env_floor`、`cfr_papr_db`、`fs_scale_fixed`、
`phase_slew_max_hz`）在 dataclass 的 docstring 里有量化说明。

`PolarTX(memory=...)` 是 DPA 合路、乘回 `fs_scale` 之后的最后一级，接任何
`y -> y` 可调用对象。从实测反演的残差记忆模型（`measured.fit_residual_memory`，
一个 vendored padpd `PAModel`）就挂在这里；它只在拟合时的尺度与采样率下有效，
所以调用方必须 `fs_scale_fixed=ch["fs_scale"]`、波形峰值放到同一满量程、
`wf.fs == ch["fs"]`（见 `cairn/measured-memory.md`）。

**`PolarResult`**（`chain.py`）——一次运行的输出 **加上每一级的中间抽头**，
什么都不丢：`env_cmd` vs `env_code` 看幅度量化，`phase_cmd` vs `phase_out`
单独看相位调制器，`info["phasemod"]` 拿调制器自己的诊断。指标方法
（`evm/aclr/psd/check_mask/avg_efficiency`）按 `wf.kind` 分派。

## 4. 两个需要知道的实现要点

### 4.1 ADPLL 两点调制的双引擎

`ADPLLTwoPoint` 有两个模式，互为交叉验证：

- **`mode="response"`**（快，主力）：在基带 FFT 网格上构造两点复合响应
  `H_tp(f) = H_lp + dp_gain·(1+kdco_err)·H_hp`，整帧 FFT 滤波；相噪由
  `analyze()` 的总 PSD 合成叠加。整帧秒级。是**线性化**模型，不含
  ΣΔ dither × 调制这类非线性耦合。
- **`mode="event"`**（慢，真值）：把频率轨迹重采样到 `fref` 网格，逐参考
  周期跑 vendored ADPLL 引擎。

**event 引擎的前提**：TDC 量程至少覆盖一个 DCO 周期，构造时检查。每周期相位
推进**不是**限制（计数器数整周期，两点调制的 FCW 通路让 TDC 只看到残差）：
LTE-20 在 30% UI/周期下 EVM −44.5 dB，response 引擎 −53.3 dB；剩下的差是
vendored TDC 按**标称**周期归一化、调制后 DCO 偏离 df/f 带来的读数误差，线性
模型没有这一项。`ui_per_ref_cycle_p99` 与 `dco_dev_frac_p99` 留在诊断里作描述。
（2026-11-12 前这里写的是"推进必须 ≪ 1 UI"，是从 TDC 量程不足的 LTE-20 预设
归纳错的，见 `cairn/adpll-event-engine.md`。）凡是杂散类结论，一律以 event 模式或
解析预测背书（并固化成测试）。

### 4.2 EVM 均衡口径

链路默认 **scalar** EVM（保留频率相关/记忆型失真可见），真实 VSA 按标准做
**per-tone** 均衡（802.11 用 LTF 信道估计，3GPP 用 RS FDE）。两者只在存在
频率响应的损伤上分叉——AM/PM skew 0.5 ns 时差 5.6 dB。

因此 `PolarResult.evm_equalize_default` 声明了这个结果用哪种口径，报告层
读它，**保证画出来的星座图和打印的 EVM 是同一个口径**。加新的结果类型
（例如 `fir.py` 的双抽头链用 `per_tone`）时必须设这个属性。

CPE **两种口径都不去除**；这些预设里 CPE 只有 0.01–0.6°（LO 锁相后相噪被
高通整形到符号率以上），报告直接给出 `CPE rms [deg]`。

## 5. Vendored 代码

`vendor/pllsim/`（相位路径）与 `vendor/padpd/`（幅度路径与指标）是两个姊妹
仓库的**改编副本**，不是 git 子模块也不是 pip 依赖。每个文件头注明出处
commit 与路径，`tools/vendor_check.py` + CI 的 `vendor-drift` job 每次 push
校验漂移。改 vendored 文件的规矩见 `CONTRIBUTING.md` §3。

**pin 是按文件记的**：`pllsim` 子树 2026-12-23 起全部在上游 `59c3adf`（`analyze()` 报告连续时间
输出，参考时刻上的读数另给 `pn_sampled`——pll_simulator#94，本仓提的；三方合并进本仓扩展过的
`arch/adpll.py`，0 冲突；2026-12-11 起是 `bc64cb2`，拨一格审计的修复、`analyze()` 开始读
`tdc.gain_error`；2026-11-18 起是 `3d8611f`，扣除式 TDC dither；2026-11-12 起是 `5564c64`）。再往前
`arch/adpll.py` 与 `arch/frac.py` 停在 `d7be4712`（上游把逐周期循环搬进了 jit kernel，
本仓的 `dp_cal` 钩子每周期回调 Python 对象，装不进去）；现在 `dp_cal` 是内核里的一个
步进函数加状态向量，和上游自己的 TDC 周期 / Kdco 校准器同一种做法，`pin_frozen`
随之撤掉（经过见 `cairn/adpll-event-engine.md`）。校验器仍支持 `pin_frozen`，供今后
有意停住的 pin 用。`padpd` 子树
在 `44cbcb3`，2026-10-03 起在 PA_DPD 的 `main` 上（`main` 从 `3aa1c24` 快进过来，
并成为默认分支）；同日 `pa/thermal.py` 与 `gain_modulation.py` 两个文件单独推进到
`08b9725`（上游修了 `ThermalReferencePA` 每 128 采样重启 FIR 的 bug，见
`cairn/measured-memory.md`；`gain_modulation.py` 只改了 docstring，一起拷是为了
`--strict` 不报 stale），其余文件在两个 SHA 之间逐字节相同，pin 不动。CI 的
sibling checkout 因此钉 `08b9725`，`44cbcb3` 是它的祖先，靠 `fetch-depth: 0` 可达。在那之前它只在特性分支上，分支名还变过两次
（`claude/digital-polar-tx-dev-r0c338` → `claude/lucid-einstein-58n326`），所以本文
2026-10-01 / 10-02 两版写的"不在 main 上"在当时成立、现已过时。**分支名会变，SHA 不会**，
所以 CI 的 sibling checkout 仍钉全 sha 并 `fetch-depth: 0`（2026-10-01
从 `44f9ee99` 推进：当时三个 `pa/*.py` 与上游主干
差 42 / 15 / 20 行，逐字节对照钉定 blob 后确认**全是上游前进、本地零改动**，
故整体重拷；同批新 vendor `pa/spline.py`、`pa/spline_state.py`、
`gain_modulation.py`、`data/complete.py`，抽取 `pa/presets.py`）。`__init__.py`
是"裁剪版"包装（见 `vendor/__init__.py`），校验器不跟踪它们。

混合 pin 有个陷阱值得记住：sibling checkout 必须是全历史（`fetch-depth: 0`），
否则浅 checkout 解析不到另一个 commit，校验器会把那些文件**跳过**——而跳过的
恰好是唯一两个有本地改动的文件。CI 因此传 `--fail-on-skip`，跳过即红。

## 6. 加东西时应该改哪里

| 想加 | 改哪里 | 别忘了 |
| --- | --- | --- |
| 新调制/新制式 | `waveforms/` 加生成器；`metrics/` 加评分 | `presets.py` 加预设，`metrics/masks.py` 加模板 |
| 新相位调制架构 | `phasemod/` 实现 `PhaseModulator` | docstring 写清适用域并在越界时告警（§4.1） |
| 新损伤 | `impairments.py` 或 `ChainConfig` 加字段 | 单调性/标度律测试，字段注释写单位 |
| 新指标 | `metrics/` | 声明测量口径；输入不足要抛异常，不返回 NaN |
| 新对标预设 | `presets.py` 的 `bench_*` + `polartx.__all__` | 必须进 `guiutil.PRESETS`（有测试挡） |
| 新标准预设 | `presets.py` + `guiutil._registry` | 在 `guispec._presets_table` 声明它的旋钮（默认值不手填，读签名）：表单默认必须逐位重现预设、每个旋钮都要拨得动（`test_guispec.py`） |
| 新指标键 | `guiutil.run_chain_report` | 在 `guispec._METRICS` 写标签、单位与好坏方向，否则 `test_every_reported_metric_is_described` 红 |
| 新 GUI 页面 | `guiutil.py` 放计算，`webui/www/` 放界面（只此一份） | jsdom harness、`test_webui.py`（真 Chromium）都要覆盖；只在电脑上有意义的方法放 `webhost.DESKTOP_METHODS`，页面在手机宿主下隐藏它 |
| 新发射机拓扑 | 兄弟类包住 `PolarTX`（照 `fir.py` / `outphasing.py`），自带结果类并提供同名指标方法 `evm/aclr/psd/check_mask/avg_efficiency` + `evm_equalize_default`，预设带 `.tx` 别名进 `guiutil.PRESETS` | **不在 `ChainConfig` 加开关、不改 `chain.py`**；理想链下 EVM 必须与极坐标理想链一致（有测试挡），不适用的 `ChainConfig` 字段在 docstring 里列明，且被设成非默认值时要**告警**而不是静默忽略（照 `cartesian.py` 的 `ignored_chain_settings` 与 `outphasing.py` 的 `OUTPHASING_IGNORED_FIELDS`，有测试挡） |
| 页面能力（手机/桌面/浏览器同一页） | `appbridge.py` 加方法 + `webui/www/app.js` 加 render | 必须**同一次改动**里配对，`test_android_parity.py` 双向卡死；`test_webui.py` 在真 Chromium 里对真 bridge 驱动 |

## 7. 已知边界

- `mode="response"` 是线性化模型；杂散结论不以它为准。
- 宽带链默认网格 = DTC/DPA 更新时钟（4×）：输出在更新时刻读，保持的下垂与镜像不在网格上。
  `ChainConfig.f_clock` / 预设 `update_oversampling` 把两者分开，提高 `oversampling` 只换网格
  （ex22、`cairn/wideband-grid.md`）；outphasing / RF-DAC 2026-12-11 起同样分开（三者共用
  `chain.hold_onto_grid`），只有双抽头 FIR 链的时钟仍是它的网格。
  WiFi 预设的时钟按 WiFi 计划（BW × 4），NR 预设（`nr_dtc` / `nr_outphasing` / `nr_rfdac`）按 FFT 网格
  （FFT × SCS × 4）；突发不在链的计划上时 `chain.clock_hold` 拒绝并指明该用哪个预设。
- 各制式 mask/SEM 是**工程化模板**（`source="stylized"`），不是认证限值；
  `MaskSpec.is_conformance` 为此存在。
- RX 频段的相位噪声是解析预算（`metrics/rxband.py`），在时域引擎够得着的范围内与它对过
  （`tests/test_rxband.py`）。同一个环路有两份谱：`adpll_rxband` 的 `ldbc_hz` 是**连续时间输出**
  （调谐字保持一个参考周期，接收机看到的），`ldbc_hz_sampled_model` 是**参考时刻上的记录**（TDC 看到的、
  两个引擎返回的）——LTE-20 上两者在 45 MHz 差 3.6 dB、80 MHz 差 10.6 dB。两份都直接读 vendored 的
  `analyze()`（`pn_breakdown` / `pn_sampled`）；`response` 引擎合成噪声用后者（`cairn/rxband-noise.md`）。
  （**更正 2026-12-23**：原写"不是 vendored 环路分析的采样数据口径……45 MHz 差 1.6 dB、80 MHz 差 4.3 dB……
  超过 fref/2 时 DCO 自身的噪声是输入规格，没有仿真对照"。那是旧 pin 的情形：vendored 预算只有一份、
  两种读数都不是，保持是本仓补的。pllsim 59c3adf 起上游自己分开了两份，DCO 那一项也有了模型。）
  （**更正 2026-12-22**：原写"远端噪底超出可行记录长度的 Welch 分辨能力，以 `analysis/responses.py`
  的解析预算为主"。分辨能力不是限制，量过是几秒；预算也不在那个模块里。）
- 信道编码刻意排除：TX 损伤链路上没有任何指标在比特映射之后测量。
