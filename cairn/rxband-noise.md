---
type: project_topic
status: active
summary: "RX 频段（远端）相位噪声预算的时域交叉验证：代价是几秒不是'极长记录'；真正的限制是引擎的采样率。同一个 ADPLL 有两份谱——连续时间输出与参考时刻上的记录；2026-12-23 起两份都由 vendored pllsim（59c3adf）给出，本仓补的保持因子已拿掉，response 引擎的噪声读记录那一份。"
tags: [polartx, 相位噪声, RX频段, ADPLL, 采样数据, 保持]
contains: [decision, lesson, pitfall, experience]
created: "2026-12-22"
updated: "2026-12-23（pllsim 59c3adf：上游分开了两份读数；dco_quant 的白假设在载波上不成立）"
related: [adpll-event-engine.md, wideband-grid.md]
authoring_mode: ai_generated
---
# RX 频段噪声预算：时域交叉验证与连续时间口径

## 起因（ROADMAP B3）

B3 写的是："−160 dBc/Hz @ 80 MHz 这类指标超出可行记录长度的 Welch 分辨能力……这是物理限制不是偷懒……
要验证需要极长记录 + 频段抽取，代价要先算。"`metrics/rxband.py` 的模块 docstring 是同一句话。
**这句话从来没被量过，量了发现不成立。**

## 代价：几秒（lesson）

直接对**相位误差**做 Welch（仿真器拿得到命令相位和输出相位），没有载波可泄漏；平坦噪底约 100 次平均
就收敛到 ±0.6 dB，所需记录只由"分辨率带宽 × 平均次数"决定，与电平多低无关。

| 路径 | 偏移 | 时域 − 预算 | 仿真耗时 |
|---|---|---|---|
| 开环 DTC（`wifi_dtc` 160，约 −141 dBc/Hz） | 45–300 MHz | −0.2 … +0.1 dB | 0.06 s |
| 开环 DTC（`nr_dtc`，约 −143） | 45–200 MHz | ±0.1 dB | 0.19 s |
| ADPLL 事件引擎，载波（`lte20_adpll`） | 1–20 MHz | −0.3 … +1.8 dB | 0.4 s（5 万周期） |

记录拉长到 300 万周期（1σ 0.07 dB）读数不变，所以偏差是系统性的，不是方差。

**真正的限制是网格，不是记录**：ADPLL 模型要求 `fs_bb ≤ fref`，LTE-20 的 fref 是 122.88 MHz，采样记录最远
看到 61 MHz；而且它在 61 MHz 以内给的是**混叠后**的谱。另外 `response` 模式的噪声就是从这份预算合成的，
量回去是循环论证，只有 `event` 引擎的读数算数。

## 三种口径（pitfall）

> **2026-12-23**：下表第 2 行（"vendored 预算"）是旧 pin bc64cb2 的情形。59c3adf 起 vendored 的
> `DcoQuantPhase` 就是第 1 行的序列，`analyze().pn_breakdown` 是第 3 行，`pn_sampled` 是第 1 行；
> 第 2 行那个"两种读数都不是"的中间态不存在了。表里的实测数字不受影响（引擎没变）。

LTE-20 的远端噪底由 DCO 量化决定。同一个量化噪声，三种说法：

| 口径 | 形状 | 45 MHz | 80 MHz |
|---|---|---|---|
| 在参考时刻采样（引擎记录的 `phase_err_out`） | 平坦，L0 = Kdco²(2π)²/(12·fref³) = −141.9 dBc/Hz | −141.9 | — |
| vendored 预算 `DcoQuantPhase`（频率噪声 / f²） | L0 · sinc²(f/fref) | −143.8 | −149.0 |
| 调谐字保持一个参考周期（引擎的连续时间波形） | L0 · sinc⁴(f/fref) | −145.8 | −156.2 |

引擎里 `fv` 在一个周期内不变，所以相位误差在两个参考时刻之间**恰好**是一条直线——把采样记录线性插值
（8×）就得到它的连续时间波形，不是近似。实测（噪声关、带 LTE 调制）：采样记录平坦在 −141.5…−141.8；
连续时间在 20–80 MHz 贴着 sinc⁴ 那一行（0.3–0.5 dB），80 MHz 处读 −155.9。

对经 TDC / 参考进来的项，vendored 预算是**正确的采样模型**（z 域，以 fref 为周期）：把 TDC 换成 20 ps、
DCO 细 30 倍，远端由 TDC 量化主导，采样记录读预算（0.4 dB 内），连续时间读低 sinc⁴（0.4 dB 内；45 MHz
处两者差 4.0 dB）。所以规律是：**凡是经调谐字作用到输出的，连续时间谱 = 采样谱 × sinc⁴(f/fref)**
（频率被保持一次 sinc²，相位是它的积分再一次）；`dco_quant` 那一项 vendored 已经带了一个 sinc²。

超过 fref/2，z 域模型把带内噪声在 fref 附近重复成镜像（LTE-20：120 MHz 处总预算 −137.2，同时把 DCO 自身
噪声在 fref 旁（122.6 MHz）"压"到 −168.7）。保持的调谐字没有这个镜像：引擎连续时间波形在 120 MHz 读 −185，比它低 48 dB。

## 决定：`adpll_rxband` 报连续时间口径（decision）

> **2026-12-23**：决定不变（`ldbc_hz` 是连续时间输出），实现变了：下面"polartx 侧包一层"的三条规则已拿掉，
> `adpll_rxband` 直接读 vendored 的 `pn_breakdown`；`ldbc_hz_sampled_model` 从"vendored 原样"改为
> `pn_sampled`（参考时刻上的记录）。见本文末「上游修了」。下表"采样模型（旧）"一行是旧 pin 的数。

接收机看到的是连续时间输出。polartx 侧包一层，不动 vendor：

- 经调谐字的项（`ref`、`tdc_quant` 等）× sinc⁴；`dco_quant` × sinc²（补上缺的那一个）。
- DCO 自身噪声：fref/2 以内用预算的环路整形项；以外用自由振荡的 Leeson 曲线（每周期只动一次的环路
  修不了周期内的东西）。
- 返回 `ldbc_hz`（连续时间，该用的数）、`ldbc_hz_sampled_model`（vendored 原样）、`breakdown`、`beyond_fnyq`。

LTE-20 的数字因此变了（ex06 打印）：

| 偏移 | 30 MHz | 45 MHz | 60 MHz | 80 MHz | 120 MHz |
|---|---|---|---|---|---|
| 连续时间（新） | −142.3 | −144.6 | −147.5 | −151.6 | −154.3 |
| 采样模型（旧） | −141.6 | −143.0 | −144.6 | −147.3 | −137.2 |

验证（`tests/test_rxband.py`）：DCO 自身噪声置零后，引擎连续时间波形在 30–80 MHz 与 `ldbc_hz` 相差 0.4–0.9 dB，
80 MHz 处比采样模型低 6.9 dB，120 MHz 处低 48 dB。

**没有被仿真验证的**：fref/2 以外 DCO 自身的噪声。引擎只在参考时刻有它，周期之间它做什么引擎不知道；
那一项是输入规格（Leeson 曲线），不是结果。

## 调制下的读数（experience）

最初看到"带调制时远端比预算高 1.5–3.6 dB"，拆开是三件事，没有一件是预算错：

1. **口径**：上面的采样 vs 连续时间。采样记录平坦，预算带 sinc²，45 / 60 MHz 处正好差 2.0 / 3.9 dB。
2. **载波上量化器是停着的**：纯载波时 DCO 量化不够白，引擎读得比预算低 1.3–1.7 dB；调制把它搅白，才到
   预算假设的 L0。所以预算是"锁定且带调制"的预算。
   （**更正 2026-12-23**：1.3–1.7 dB 是对着旧预算量的，旧预算多带的那个 sinc² 碰巧像这个环路上的谱形，
   所以看起来贴合。对着新的两份读数，30 / 45 / 55 MHz 处载波上低 1.5 / 2.0 / 2.2 dB（记录）、
   1.7 / 2.4 / 2.9 dB（连续时间），10 MHz 处反而高 1.5 dB；上游量到相邻相关系数 0.49。ROADMAP B3。）
3. **TDC 按标称周期归一化的误差**（`cairn/adpll-event-engine.md`）：与 (Δf/f)² 成正比（调制幅度减半，降 6 dB），
   被环路低通，只在几个环路带宽内：LTE-20 在 1 MHz 处 +8 dB，20 MHz 处约 −143.6 dBc/Hz，30 MHz 以外看不见。
   它不在任何预算里。

"噪声开 − 噪声关"两次运行相减**不能**用来分离随机项：环里有量化器，两次运行的量化序列不同，差值把量化噪声
算了两遍（读数比预算高 3–6 dB）。

## 上游修了：pllsim 59c3adf，两份读数（2026-12-23，decision / pitfall）

pll_simulator#94 由上游 PR #104 关闭，并来提了 re-pin（polar_tx#38）。vendored pllsim 整棵子树
bc64cb2 → 59c3adf（上游 14 个提交，10 个动到被拷文件，13 个文件有改动）。

**上游的模型**：`analyze()` 现在有两份——

- `pn_breakdown` / `jitter_fs`：连续时间输出。经调谐字到达输出的项 = 参考速率序列 × sinc⁴(f/fref)；DCO 自身
  直接通过 `|1 − hold·H|²`，再加采样折叠后被环路送回来的镜像（`HeldOscillatorImages`）。
- `pn_sampled`：参考时刻上的相位，以 fref 为周期，到 fref/2 有意义。DCO 项含折叠进来的随机游走
  （fref/4 处比 Leeson 线高 0.9 dB，0.45 fref 处 3.1 dB），`dco_quant` 是序列本身。

**和本仓原来补的那一层对比**（LTE-20，1–200 MHz 共 12 个点，旧 pin 上的 `adpll_rxband` 对新 `pn_breakdown`）：
总和相差 ≤ 0.04 dB，分项只有 `dco` 差到 0.1 dB（本仓在 fref/2 处从环内曲线硬切到自由振荡，上游连续过渡，
另有镜像项）。两份独立写的模型对上了，所以 PR #35 的数不用改：30 / 45 / 60 / 80 / 120 MHz 仍是
−142.3 / −144.7 / −147.5 / −151.6 / −154.3（45 MHz 动了 0.02 dB，四舍五入跨了一格）。

**本仓改的两处**：

1. `adpll_rxband` 不再自己乘保持：`ldbc_hz` ← `pn_breakdown`，`ldbc_hz_sampled_model` ← `pn_sampled`。
   不改直接换 pin 会把保持乘两遍：45 / 80 MHz 处总和各低 1.5 dB（`tests/test_rxband.py` 三条变红）。
   超过 fref/2，`ldbc_hz_sampled_model` 是记录的混叠（80 MHz 读的就是 fref − 80 MHz 的值），不是接收机
   看到的电平；`beyond_fnyq` 标着。
2. **`response` 引擎的噪声改读 `pn_sampled`**（pitfall）。它返回的是更新时刻上的序列，和 event 引擎一样，
   所以该用记录那一份。不改的话它拿到的是输出读数，45 MHz 处少 3.5 dB、55 MHz 处少 5.4 dB。
   旧 pin 上它读的是那份"两种都不是"的预算，比记录低 0.9 dB（fref/4）到 2.9 dB（0.45 fref）——
   这是一直存在、这次才看见的偏差。`diagnostics["pn_jitter_fs"]` 跟着改成这份记录的抖动
   （LTE-20 192.85 fs；`analyze().jitter_fs` 是输出的，186.92 fs）。

**实测**（`tests/test_rxband.py`，LTE-20，噪声全开）：

| 引擎 − 模型（dB） | 30 MHz | 45 MHz | 55 MHz |
|---|---|---|---|
| event，带 LTE 调制：记录 − `pn_sampled` | +0.7 | +0.2 | +0.3 |
| event，带 LTE 调制：连续时间波形 − `pn_breakdown` | +0.5 | −0.2 | −0.4 |
| event，只有载波：记录 − `pn_sampled` | −1.5 | −2.0 | −2.2 |
| response，载波：记录 − `pn_sampled` | −0.1 | −0.1 | 0.0 |
| response − event（带调制） | −0.7 | −0.2 | −0.2 |

TDC 量化主导的环路（20 ps TDC、DCO 细 30 倍）：记录对 `pn_sampled`、连续时间对 `pn_breakdown` 都在
0.1–0.4 dB，两份读数在 45 MHz 相差 4.0 dB。

**什么变了、什么没变**（对 main b174c44 逐数组比过）：

- 逐位不变：event 引擎（开 / 关噪声）、vendored `simulate()`、response 引擎关噪声、全部宽带 DTC 链。
- 变了：`analyze()` 的预算（LTE-20 `jitter_fs` 189.13 → 186.92，BLE / EDR 1774.59 → 1774.21）；
  response 引擎开噪声的输出。后者在指标上的大小：LTE-20 相位误差 2.340 → 2.385 mrad rms，ex06 的
  ACLR1 / ACLR2 −63.3 / −64.5 → −63.2 / −64.0 dBc，EVM 不变（−53.3）；BLE 相位误差 26.07 → 26.09 mrad，
  ex01 的 Δf2 最小值 166.2 → 163.6 kHz（LE-1M）、399.8 → 398.3 kHz（LE-2M）；ex13 / ex14 各动 0.2 / 1 kHz。
  其余 15 个示例的打印逐字相同。
- 指纹 172 项里 50 项变，全在 ADPLL 预设上。其中只有 `analyze`（12 项）与 response 开噪声的链路是数值变化；
  其余是结果对象里多了上游的一条说明文字（"记录是参考时刻上的相位"），波形逐位相同。

**剩下的限度**：`dco_quant` 的"白"假设，见上面「调制下的读数」第 2 条的更正与 ROADMAP B3。上游还留着
两条不影响本仓的：杂散表仍是记录口径；bang-bang 线性化偏低 13–14 %（本仓预设全是 TDC 模式）。

**改坏检查**：13 种（本仓侧 7 种：两份读数对调、多乘一次保持、response 读输出、噪声高 3 dB 等；
vendored 侧 6 种：保持少一次方、输出不乘保持、记录的 DCO 用 Leeson 线、`dco_quant` 少 sinc² 等），
12 种变红。不变红的一种是拿掉 `HeldOscillatorImages`：这个环路带宽相对 fref 很窄，那一项只有 0.1 dB，
本仓的测试量不出来，它由上游对细分环路的测试守着。

## 下游量到的（2026-12-23，experience）

合并后在两个下游的**副本**上覆盖新的 vendored 文件再录指纹（不动它们的仓库；通知是 array_tx#17、fmcw_radar#68）。

| 下游 | 指纹 | 为什么 |
|---|---|---|
| array_tx `5921240` | 358 / 358 逐位相同 | 不建 ADPLL 链；只用到嫁接的 `export/clock_profile.py`，上游未改 |
| fmcw_radar `bf04650` | 451 / 3846 变（chirp 0 / 310） | `lo.py` 直接读 `analyze().pn_breakdown` 到 fref/2 |

- **读预算的下游都会动，不只是 response 引擎开噪声的路径**（pitfall）。预算的数值含义换了（记录 → 连续时间输出），
  任何把 `pn_breakdown` 当"环路在 fref/2 以内做了什么"来用的代码都跟着变。
- fmcw_radar 的 LO 谱（fref 100 MHz，DCO 处）：0.10 / 0.25 / 0.45 fref 处 −0.21 / −1.36 / −4.57 dB；0.05 fref 以下 ≤ 0.05 dB。
  距离相关把近端滤掉之后，雷达指标只动一点：0.1 m 相噪旁瓣最多 −0.25 dB，检测 SNR +0.004 … +0.012 dB。
- 导出成文件的剖面放大了这件事：文件止于 0.482 fref，之外按最后一点持平，这个平台低了 5.28 dB，
  同一台雷达走文件路径检测 SNR +1.10 dB。平台是 fmcw_radar 自己的外推方式，原样报给了它。
- 分两步覆盖（先到上一个 pin `b174c44`，再到 `bc18640`）才能说"451 项全是这一次的"：它落后两个 pin。

### fmcw_radar 跟完之后量到的（2026-12-24，fmcw_radar#68 的回复，PR #69 / 0.2.46）

它的数，不是本仓量的；记在这里因为那是另一个环路（fref 100 MHz）、真斜坡上对两份读数的独立确认。

- **复现**：两步覆盖它照做，`b174c44` 3846 / 3846 不变，`bc18640` 459 项（本仓 451；多的 8 项是末位，随机器）。
- **参考网格上的曲线用直线连起来 = 连续时间那一份里经调谐字的各项**。频率在两个参考时刻之间保持，相位就是线性的，
  所以连起来的谱是记录的谱乘 sinc⁴。噪声关、24 个斜坡，量化两项（`tdc_quant + dco_quant`，DCO 处 dBc/Hz）：

  | 偏移 [MHz] | 25 | 40 | 45 | 60 | 75 | 110 | 150 |
  |---|---|---|---|---|---|---|---|
  | 曲线，连起来 | −118.8 | −124.5 | −126.1 | −131.8 | −137.7 | −151.4 | −146.8 |
  | `pn_breakdown` | −119.3 | −124.9 | −126.6 | −131.9 | −138.4 | −152.2 | −147.4 |
  | `pn_sampled` | −117.5 | −120.0 | −120.3 | −120.0 | −117.5 | −110.3 | −120.4 |

  对 `pn_breakdown` ≤ 0.8 dB；对 `pn_sampled` 从 25 MHz 的 1.3 dB 拉开到 110 MHz 的 41 dB。带噪声的记录对
  `pn_sampled` × sinc⁴ ≤ 0.7 dB（25–110 MHz）。与本仓在 LTE-20 上带调制量到的 ±0.6 dB 同一量级。
- **记录不带 DCO 在两个参考时刻之间做的事**：经调谐字的项整份都在记录里，DCO 自己的那部分一点不在。它因此只合成
  剩下的那部分。fref/2 以上 DCO 那一项（`|1 − hold·H|²` 加折回的镜像）它量不了——逐周期引擎只在参考时刻上有 DCO
  的噪声；本仓用的是同一个引擎，同样量不了，这一项的依据仍只有上游细分 32 步的验证。
- **`dco_quant` 的白假设在斜坡下**：它的环路上分辨不出，这一项在 fref/10 以上只占记录的 0.27 %（`tdc_quant` 68 %）。
  没有新的数据点，ROADMAP B3 照旧。
- 它据此去掉了 fref/2 处"只有 DCO"的拼接（每 look SNR −0.0005 dB），导出文件改成写整条。
  **更正**：上面写的"走文件路径检测 SNR +1.10 dB"是中间状态（新 pin + 仍止于 0.482 fref 的旧文件），重导整条之后
  文件路径与在线分析只差 0.12 dB，就是那份配置自带的 3 dB 偏移。
- 它 pin 在 `bc18640`；它 vendor 的文件在 `bc18640` 与 `4b9c079` 之间逐字相同。

## 当时留给上游的（已解决，留作经过）

vendored 的 pllsim 线性模型里，`DcoQuantPhase` 带一个 sinc²，TDC / 参考路径一个都不带，没有一项带完整的保持。
在 fref/2 以内与**采样**的时域引擎比，TDC 路径是自洽的，`dco_quant` 在靠近 fref/2 处差到 3.9 dB。
这是上游的建模口径问题，本仓不改 vendor。

**已提给上游：pll_simulator#94（2026-12-22）**。提之前在上游 main（24b4d64，比 vendored 的 bc64cb2 新）上用它的
stock 预置重跑了一遍，不依赖 polar_tx，结论同样成立，而且多出一条在本仓看不到的后果：

- `adpll_100m_10p05g`（fref 100 MHz）的 `analyze()` 默认网格到 1 GHz、默认 `int_band` 到 100 MHz = fref，
  fref 处的镜像（99.9 MHz 处 −115.7 dBc/Hz，就是带内平台）进了 `jitter_fs`：118.09 fs，只积到 fref/2 是
  105.60 fs，`simulate()`（积到 45 MHz）是 105.87 fs。bang-bang 预置 141.83 → 109.20 fs。
- DCO 自身噪声置零后，引擎连续时间波形与"各项 × 保持因子"相差 0.1–0.9 dB（10–150 MHz）；与 `analyze()`
  原样相比 45 MHz 低 3.8 dB、90 MHz 低 38 dB。
- 采样记录在 30 / 45 MHz 比 `analyze()` 高 0.9 / 2.4 dB，全部来自 `dco_quant`（采样口径下它是平坦的）。

本仓的 LTE-20 不受 jitter 那一条影响（**更正 2026-12-23**：`response` 引擎的 `pn_jitter_fs` 诊断量读的就是它；本仓各环路的积分带都止于 fref/2，所以镜像确实没进来，这半句结论不变）：polartx 不用 vendored 的 `jitter_fs`，`adpll_rxband` 已是连续时间口径。

**re-vendor 时要做的**（pitfall）：上游如果把保持因子加进 `analyze()`，`adpll_rxband` 里那一层就会重复乘。
`tests/test_rxband.py` 会红（它拿引擎的连续时间波形对 `ldbc_hz`），到时把 polartx 侧的因子拿掉，而不是放宽容差。
