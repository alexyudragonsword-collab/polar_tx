# 路线图与待办 / Roadmap

**这份文件只写还没做的事。** 已完成的历史在 [`CHANGELOG.md`](CHANGELOG.md)，
当前能力和结果表在 [`README.md`](README.md)。

原始开发计划（Step 0–3 / M2–M6 / T1–T3 / F1–F4 + 五项评审补强）已全部执行完，
所以下面不是"计划的剩余部分"，而是**做完之后才看清的缺口**。

分四类：**被外部阻塞**（需要你提供东西）、**已知模型缺口**（能做，但要先说清代价）、
**工程维护**（低风险、随时可做）、**明确不做**（写下来免得反复讨论）。

---

## A. 被外部阻塞——需要你提供或解除

这几件不是没想清楚，是**这个环境拿不到必要输入**。别让我猜着做。

### A1. 真实的认证限值表格（SEM / ACLR / EVM）★ 优先级最高

内置的所有谱模板都是**工程化简化**，`MaskSpec.source == "stylized"`、
`is_conformance` 为 `False`。这个环境的出口代理封了 3GPP / ETSI / IEEE /
ARIB / 各厂商站点，我拿不到原文，**也不会编造看起来合理的数字**
（`AGENTS.md`「绝不臆造规范限值」）。

接口已经就绪，缺的只是表格本身：

```python
MaskSpec(points=..., rbw_hz=1e6, basis="dBm_in_rbw",
         source="3GPP TS 36.101 Table 6.6.2.1.1-1")   # is_conformance 自动转 True
```

需要你给的：关心的制式的 SEM 断点表、ACLR 限值、EVM 限值，连同条款号。
给了之后这个库才能做**合规预判**而不只是趋势对比。

### A2. LICENSE 的版权人

现在写的是占位符 `polar_tx contributors`。要换成个人名字还是公司主体，
是你的法律决定，我不替你定。

### A3. 更多实测器件数据

实测通路（`measured.py`）只喂过 OpenDPD 一个器件。多几组不同工艺/频段的
AM-AM/AM-PM 才能说这套建模有普适性，而不是对着一个器件调出来的。

---

## B. 已知模型缺口

### B7. 更新时钟镜像该不该在（polar_tx#22 / E1）★ 等你给口径

时钟与网格已分开（`update_oversampling` / `ChainConfig.f_clock`）。**默认网格 = 时钟（4×）已确认先不动**
（2026-11-16），文档数字是更新时刻的读数，报告挂"采样网格未收敛"免责（`cairn/wideband-grid.md`）。
将来要提默认网格，只差改一个默认值和重跑文档数字，
但会让 WiFi / NR 的模板判定**全部**因更新时钟首镜像（约 −17 dBc）FAIL，超限 22–26 dB；scalar EVM 同时变差 0.05–2.6 dB，
ACLR 变好 0.4–1.0 dB。镜像在不在，取决于预设该不该有重建滤波、真实芯片的 DPA 时钟是多少——
这是硬件建模的选择，需要你给口径（或芯片数据），不替你定。全幅模板上的镜像电平要 os 32 才在 0.3 dB 内收敛。

### B2. 快记忆已从实测反演；慢状态流程已在合成源上走通，等一份真采集

快记忆（GMP 级，几十个采样内）**已经从 OpenDPD 实测反演进链路**：
`measured.fit_residual_memory` 把"静态模型输出 → 实测输出"的残差拟成 GMP-510，
挂在 `PolarTX(memory=...)`。DPA_160MHz 验证集：静态模型 −19.99 dB、加无记忆
5 阶多项式 −19.99（0.00 dB，说明 19 dB 的差距确实全是记忆）、加残差 GMP-510
**−38.7 dB**（PA_DPD 直拟 −38.7，发表 −39.2）；DPA_200MHz −20.57 → −33.8
（发表 −33.7）。入链后极坐标 DPD 只买回 0.2 dB，整链 ILA 买回 21.7 dB。
静态模型 2026-12-16 起是一条复增益样条，上面是换完之后的数字（此前 64 箱均值下是
−19.95 / −19.97 / −37.5、−33.3、ILA 20.6 dB，见 CHANGELOG）。
坑与口径见 `cairn/measured-memory.md`。

**慢状态**（热 / 偏置，µs 级）的流程 2026-10-02 已走通，但只在**合成**完整源上：
`measured.dpa_from_complete_source` 从 `step` 组离线辨识 τ（虚拟 DUT 5.14 / 29.64 µs，
真值 5 / 30），用 `burst` 组训练残差 `StateConditionedSpline`，比无状态的 SplineGMP
残差好 **15.2 dB**（−39.1 vs −23.9）；在预热过的平稳主采集上状态模型只差 0.08 dB
（慢状态不可观，模型没有凭空变好）。见 `examples/ex21_slow_memory.py`、`cairn/measured-memory.md`。

缺的是**一份真的完整源采集**：OpenDPD 只有平稳采集，慢状态在其中不可观。要的是
PA_DPD `data/complete.py` 格式的 npz，至少含 `step` 与 `burst` 两组，主采集预热后
录、长度为最慢 τ 的数倍，`x` 在极坐标 DPA 的输入幅度域。有了它，
`dpa_from_complete_source("file.npz")` 直接能跑。合成源原先被虚拟 DUT 的分块 FIR
重启伪影钉在约 −35 dB，2026-10-03 PA_DPD 已修（pin 08b9725），上面是修后的数字（修前
8.6 dB 只是下界）。

另一条留待后定：供电推压（`SupplyConfig`）仍是解析构造，
而且它的 τ 是 AM→PM 的供电网络时间常数，不能拿 AM→AM 的热 τ 去填。

### B3. RX 频段噪声：`dco_quant` 的"白"假设在不带调制的载波上不成立

**更正 2026-12-23**：这一条原来列的两件事都收掉了，不是本仓做的。上游修了 pll_simulator#94（本仓提的），
vendored pllsim 重新 pin 到 59c3adf（polar_tx#38）：`analyze()` 报连续时间输出，参考时刻上的读数另给
`pn_sampled`；fref/2 以外 DCO 自身的噪声现在是模型的结果（直接通过，减去保持的修正拿回去的，再加采样
折叠后被环路送回来的镜像），上游对一个周期内细分 32 步的环路验证到 0.14 dB。`adpll_rxband` 里本仓补的
保持因子已经拿掉，两份独立写的预算在 LTE-20 上 1–200 MHz 相差不到 0.04 dB（`cairn/rxband-noise.md`）。

剩下的一件，上游量出来、本仓复现了，两边都还没修：

- **预算把 DCO 抖动（EFM1）的量化误差当白噪声**。带调制时成立：LTE-20 在 30–55 MHz，event 引擎的记录
  对 `pn_sampled`、连续时间波形对 `pn_breakdown` 都在 0.7 dB 以内。只发载波时调谐字每周期动得远小于
  1 LSB，误差序列前后相关，引擎在 30–55 MHz 比两种读数都**低** 1.5–2.9 dB（10 MHz 处高 1.5 dB）。
  发射机总是带调制的，所以 `adpll_rxband` 的数可用；要拿它估一个 CW 本振的远端噪底就会高估。修在上游
  （把实测的谱形代进去，上游量到 0.07–0.17 dB），本仓不动 vendor。
  **2026-12-24**：斜坡下是哪种情况，fmcw_radar 在它的环路上量过，分辨不出（这一项在 fref/10 以上只占记录的
  0.27 %，fmcw_radar#68）。所以仍只有 LTE-20 上"带调制成立、只发载波不成立"这两个数据点。

### B4. Doherty / 多核合路没有实测对照

`dpa/combiner.py` 的效率是从负载调制物理**导出**的（不是拟合的），这一点比
拟合模型强；但整个模型没有和任何实测 Doherty DPA 比对过。

### B5. Android 版真机验证只做了一轮

第一次侧载就抓到一个 CI 完全看不见的 bug（运行按钮全无反应，见
`cairn/android-app.md`）。修完加了 jsdom 真 DOM harness，但**修完之后还没有
再侧载确认过**——尤其是编译版的 `import` 在真机上是否成功，至今没有直接证据。

还没量过的：手势手感、刘海与安全区；双抽头 FIR（osr=50）在 x86 runner 上
2.1 s，手机上是否需要更小的默认值。

### B9. skew 与公共延迟已能分开；剩下的是只看得到命令相位的芯片、强色散、非线性记忆

**更正 2026-12-22**：这一条原写"skew 估计器分不出 AM/PM skew 和两条路径共同的延迟……试过三种都不够稳"。
`cal.estimate_skew_joint` 现在能分开：公共延迟与 skew 一起对静态拟合的残差求最小，纯延迟下两者各自准到
0.01 ps，真调制器加噪声 0.3 ps 以内（`cairn/polar-dpd-fit.md`，`tests/test_skew.py`）。之前三种栽在相位参考上，
见下面第一条。`estimate_env_skew` 保留——它只要包络检波，新的要复数观测。

剩下三件，都有读数告警（返回的 `static_nmse_db` 离开量化底）：

- **相位参考必须是调制器实际给出的相位**。对着命令相位，ADPLL 3 % 的两点增益误差被读成 1.2 ns 的 skew
  （残差 −21 dB）。真芯片拿不到实际相位，所以硬件上的次序是先校两点增益、再校 skew；仿真里用 `phase_out`。
- **强色散的公共通路**（切进信号带内的滤波器）：模型里只有一个延迟。单遍读数差 skew 的一个比例，
  估计 → 修正 → 再估计能收敛，但停在离零几个 ps 的地方（3 阶 Butterworth 0.3 fs：约 3 ps；5 阶 0.2 fs：约 10 ps，
  且收敛慢）。那已经是记忆，不是延迟。
- **非线性记忆下读数不是 skew**。实测 DPA_160MHz + GMP-510 记忆、零 skew：新估计器读 +18 ps，旧的读 −40 ps，
  残差都在 −20 dB。照新读数修正 per-tone EVM 不变（−31.90 对 −31.88），照旧读数修正差 0.14 dB——但这是
  这一条链上的数，不是保证。要真正解决得把 skew 做成记忆模型里的一个参数，研究性质，未排期。

### B10. 短突发上 per-tone EVM 的网格收敛不成立

ex22 的结论"per-tone EVM 在 os 4 已收敛（与 os 16 差 < 0.1 dB）"是在 8 符号突发上得到的。符号数少时不成立，
而且随突发变（噪声关，时钟钉在 4×，os 4 − os 16）：

| 突发 | 2 符号 | 4 符号 | 6 符号 | 8 符号 | 12 符号 |
|---|---|---|---|---|---|
| NR FR1 100 MHz | −0.17 | −0.17 | −0.05 | −0.005 | −0.004 |
| NR FR2 400 MHz | −0.15 | −0.08 | −0.04 | +0.001 | −0.005 |
| WiFi 80 MHz | −0.39 | +0.006 | −0.13 | −0.03 | −0.04 |

NR FR1 4 符号换 5 个突发种子：−0.17 … +0.06；8 符号：±0.02 以内。逐音均衡器是从突发本身估的，符号少时它把
保持的下垂和数据一起拟合，猜测是这个，**未核实**。`tests/test_grid.py` 里 WiFi 80 MHz 4 符号的那几条断言落在
+0.006 以内通过，是那个突发碰巧；NR 的新断言按 ex22 用 8 符号。要做的：弄清机理，给 per-tone EVM 的收敛结论写上
适用的最少符号数，或让 `grid_verdict` 的使用方拒绝太短的突发。复现：`nr_dtc(bw=100e6, oversampling=k)`，
`make_waveform(n_symbols=4, seed=1)`，`evm_of_signal(..., equalize="per_tone")`，k = 4 对 16。

### B6. 剩 24 处 docstring

都是 GUI 内部件和父函数已解释的嵌套闭包。低价值，列出来只是为了闭环。
（2026-10-29：Qt 前端已删除，其中属于 `guiqt/` 的那部分随之消失；剩余个数待重测。）

---

## C. 工程维护

### C1. 版本与发布流程

**打包元数据已经补齐**（2026-09-12）：classifiers、`[project.urls]`、keywords，
以及 PEP 561 的 `py.typed`（实测在 wheel 里）；版本号在 `pyproject.toml` 与
`polartx.__version__` 两处的一致性由 `tests/test_packaging.py` 卡死。

**剩下的才是这一条的本体**：`pyproject.toml` 仍停在 `0.1.0`，没有 git tag、
没有 release、没上 PyPI。CI 的 `build` job 已经在产 sdist + wheel，缺的是
发布这一步和版本策略——姊妹库 `pll_simulator` 用的是"release notes 触发
auto-release"，可以照搬，但要先决定这个库要不要给外部用。

另：`LICENSE` 的版权人还是 "polar_tx contributors"（见 A2），对外发布前要定。

### C2. Windows exe 与 Android APK 未接入发布流程

两条 workflow 都在真 CI 上成功跑过（`windows-exe` ×2、`windows-exe-nuitka` ×3，
均为手动 `workflow_dispatch`），产物正常。（2026-10-29 GUI 改版 P4b 把两条都改成只打
一个 exe——`polartx-gui`，本地宿主 + Edge 应用窗口——冒烟改为 `packaging/smoke_webhost.py`；
改后两条各在真 CI 上跑通一次，见 `cairn/gui-redesign.md` P4b。）
但它们和 release 没有联动——
打 tag 不会自动出 exe，也不会出 APK（`android.yml` 同样是手动触发）。

---

## D. 明确不做

写下来是为了**不要每隔几轮就重新讨论一次**。要改主意可以，但请明确说。

- **信道编码 / 接收机链路**。这是 TX 损伤库；没有任何指标在比特映射之后测量。
  加了编码，EVM 和 BER 的因果关系就糊了。
- **替代认证测试仪**。就算 A1 给了真表格，这个库也只做预判，不出合规报告。
- **把 vendor 变成 fork**。`src/polartx/vendor/` 是可校验的改编副本，
  漂移检查是它的价值所在。要长期分叉，正确做法是把改动推回上游。
- **GUI 里再加架构**。架构开关是 `PhaseModulator`（`docs/architecture.md` §1）；
  新架构走那个接口，GUI 自动继承。

---

## 怎么用这份文件

改动落地后，把对应条目从这里删掉、在 `CHANGELOG.md` 里记一笔。
两边同时留着同一件事，是这份文件开始烂掉的第一个征兆。
