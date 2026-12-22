---
type: project_topic
status: active
summary: "RX 频段（远端）相位噪声预算的时域交叉验证：代价是几秒不是'极长记录'；真正的限制是引擎的采样率。ADPLL 的 vendored 线性预算是采样数据模型，缺调谐字保持这一项——LTE-20 上 45 MHz 差 1.6 dB、80 MHz 差 4.3 dB、120 MHz 处有一个 17 dB 的假镜像。adpll_rxband 改为连续时间口径。"
tags: [polartx, 相位噪声, RX频段, ADPLL, 采样数据, 保持]
contains: [decision, lesson, pitfall, experience]
created: "2026-12-22"
updated: "2026-12-22"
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
3. **TDC 按标称周期归一化的误差**（`cairn/adpll-event-engine.md`）：与 (Δf/f)² 成正比（调制幅度减半，降 6 dB），
   被环路低通，只在几个环路带宽内：LTE-20 在 1 MHz 处 +8 dB，20 MHz 处约 −143.6 dBc/Hz，30 MHz 以外看不见。
   它不在任何预算里。

"噪声开 − 噪声关"两次运行相减**不能**用来分离随机项：环里有量化器，两次运行的量化序列不同，差值把量化噪声
算了两遍（读数比预算高 3–6 dB）。

## 留给上游的（open）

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

本仓的 LTE-20 不受 jitter 那一条影响：polartx 不用 vendored 的 `jitter_fs`，`adpll_rxband` 已是连续时间口径。

**re-vendor 时要做的**（pitfall）：上游如果把保持因子加进 `analyze()`，`adpll_rxband` 里那一层就会重复乘。
`tests/test_rxband.py` 会红（它拿引擎的连续时间波形对 `ldbc_hz`），到时把 polartx 侧的因子拿掉，而不是放宽容差。
