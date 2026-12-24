# 变更记录 / Changelog

按开发轮次记录。每轮写**做了什么**和**为什么**——README 的结果表给的是
现状，这里给的是到达现状的路径，包括几次结论被推翻的地方。

版本号尚未起用（`pyproject.toml` 停在 `0.1.0`），所以下面按里程碑而非
release 分组。

---

## 未发布 / Unreleased

### NR 上的 outphasing / RF-DAC：`nr_outphasing` / `nr_rfdac`，时钟在 FFT 网格上（array_tx E2，2026-12-24）

- **为什么**：`wifi_outphasing` / `wifi_rfdac` 的更新时钟按 WiFi 计划定（BW × 4），NR 突发在 FFT 网格上
  （FFT × SCS × 4）。两者之比在 NR 表的 6 种（带宽、SCS）上都是 1.2288，不是整数保持，链拒绝运行——
  array_tx 在 NR 上用这两个预设，自 80a5594 起只能靠 `update_oversampling=None` 绕过（polar_tx#22 里它的回复）。
  极坐标链没有这个问题，因为 `nr_dtc` 把时钟设在 FFT 网格上；另外两个拓扑只是没有对应的 NR 预设。
- **做了什么**：两个新预设建在 `nr_dtc` 上，关键字原样转给它；WiFi 版与 NR 版共用同一个"由极坐标预设包出
  outphasing / RF-DAC 链"的内部函数，WiFi 版行为不变（指纹 172 / 172 逐位相同）。`chain.clock_hold` 的报错
  写明网格、时钟与出路；选型器在 NR 需求下给出 `nr_*` 而不是会报错的 `wifi_*`。界面没有加条目。
- **量到的**：
  - os 4：与"WiFi 预设 + 时钟随网格"在同一 NR 突发上逐位相同（FR1 100 MHz、FR2 400 MHz，噪声开关）。
    array_tx 换过去，os 4 的数不动。
  - 时钟钉在 4×、只细化网格：os 16 对 os 32，ACLR1 ≤ 0.03 dB、ACLR2 ≤ 0.11 dB、per-tone EVM 不动（ex22，FR2 400 MHz）。
    os 4 偏保守 ACLR1 0.4–0.7 dB、ACLR2 1.7–2.4 dB，与 WiFi 上的结论同类。
  - 时钟随网格没有可收敛的东西：FR2 400 MHz 开噪声 os 16，outphasing ACLR1 −47.2 对钉住时钟的 −42.5 dBc，
    RF-DAC −50.9 对 −47.5；FR1 100 MHz 上差 6.8 / 2.9 dB。array_tx 在 os > 4 上跟不跟 4× 时钟，动的是这些数。
- **顺带发现**（ROADMAP B10）：per-tone EVM"os 4 已收敛"的结论只在 8 符号以上的突发上成立；4 符号的 NR 突发
  上 os 4 与 os 16 差到 0.17 dB，随突发变。`nr_dtc` 也一样，不是新预设带来的。
- 测试 411 → 419 条；改坏 15 种 15 红（`cairn/wideband-grid.md`）。

### vendored pllsim 重新 pin 到 59c3adf：ADPLL 的预算分成输出与记录两份（polar_tx#38，2026-12-23）

- **为什么**：本仓提给上游的 pll_simulator#94（`analyze()` 缺调谐字的保持、fref 处有带内噪声的镜像）修了，
  上游来请 re-pin。这次不是逐位不变的一次：`analyze().pn_breakdown` 变成连续时间输出，本仓在
  `adpll_rxband` 里补的保持因子不拿掉就乘两遍（45 / 80 MHz 各低 1.5 dB）。
- **机械部分**：整棵子树 bc64cb2 → 59c3adf（上游 14 个提交）。21 个原样文件直接换；带本仓扩展的
  `arch/adpll.py` 三方合并 0 冲突；`arch/frac.py` 只动头注释；没有新增 vendored 模块。
- **`adpll_rxband` 直接读上游的两份读数**：`ldbc_hz` ← `pn_breakdown`（连续时间输出），
  `ldbc_hz_sampled_model` ← `pn_sampled`（参考时刻上的记录）。本仓原来补的那一层和上游的新模型是独立写的，
  LTE-20 上 1–200 MHz 相差 ≤ 0.04 dB，所以 `ldbc_hz` 的数没动（45 MHz −144.6 → −144.7 是 0.02 dB 跨了一格）。
  `ldbc_hz_sampled_model` 的含义变了：30 / 45 / 60 MHz 从 −141.6 / −143.0 / −144.6 变成 −140.8 / −141.1 / −141.2。
- **`response` 引擎的噪声改读记录那一份**。它返回的是更新时刻上的序列，和 event 引擎一样。旧 pin 上它读的
  预算两种读数都不是，比记录低 0.9 dB（fref/4）到 2.9 dB（0.45 fref）；直接沿用新的 `pn_breakdown` 则会
  少 3.5–5.4 dB。改后它的记录对 `pn_sampled` 在 0.4 dB 以内，与 event 引擎带调制时相差 0.2–0.7 dB。
  `diagnostics["pn_jitter_fs"]` 改为这份记录的抖动（LTE-20 192.85 fs）。
- **数字动了多少**（对 main 逐数组比过）：event 引擎、vendored `simulate()`、关噪声的 response、全部宽带链
  逐位不变。response 开噪声：LTE-20 ex06 的 ACLR1 / ACLR2 −63.3 / −64.5 → −63.2 / −64.0 dBc（EVM −53.3 不变），
  BLE ex01 的 Δf2 最小值 166.2 → 163.6 kHz（LE-1M）、399.8 → 398.3 kHz（LE-2M），ex13 / ex14 各动
  0.2 / 1 kHz；其余 15 个示例的打印逐字相同。`analyze().jitter_fs`：LTE-20 189.13 → 186.92 fs，
  BLE / EDR 1774.59 → 1774.21 fs。
- **一条限度，上游量出来、本仓复现**：预算把 DCO 抖动的量化误差当白噪声。带调制时成立（30–55 MHz 两份读数
  都在 0.7 dB 内）；只发载波时引擎比预算低 1.5–2.9 dB。ROADMAP B3 改写成这一条，原来的两件已收掉。
- **测试**：`tests/test_rxband.py` 6 → 9 条（两份读数各自对引擎、载波与调制的差别、response 引擎读的是
  记录）。13 种改坏里 12 种变红；不变红的是拿掉上游的 DCO 镜像项，它在这个环路上只有 0.1 dB。

### skew 与公共延迟分开估计：`cal.estimate_skew_joint`（ROADMAP B9，2026-12-22）

- **为什么**：`estimate_env_skew` 量的是包络相对命令的延迟。DPA 之后的任何延迟（观测通路、群延迟）同时延迟
  AM 与 PM，没有 skew 却被读成 skew，照它修正就造出真 skew。之前只有事后防线（修完再拟合看残差）。
- **做法**：模型就是链路自己的结构——包络命令延迟 skew，静态复增益，再整体延迟一次。增益用 `PolarDPD.fit`
  的样条闭式解出，只搜两个延迟，取静态残差最小的一对。先在包络延迟给出的"两者之和"这条线上粗扫怎么分，
  再对两个延迟做高斯-牛顿。52k 采样的记录 2–4 秒。
- **量到的**（WiFi 160 MHz、640 MS/s）：
  - 纯 skew、纯公共延迟、两者并存（公共延迟到 40 采样）：两个量各准到 0.01 ps。旧估计器在这些情形把
    公共延迟整个读成 skew（0.3 采样 = 469 ps）。
  - `wifi_dtc` 加噪声 0.05 ps 以内；LTE-20 ADPLL event 引擎、3 % 两点增益误差、噪声开：0.3 ps 以内。
  - 后果：纯输出延迟 0.3 采样，照旧估计器"修正"per-tone EVM 差 18.7 dB，照新估计器修正不变（0.00 dB）。
- **读数自带凭据**：返回 `static_nmse_db`（静态模型没解释掉的部分）。它在量化底时模型就是全部；明显抬高时
  读数有偏。一半以上解释不了（> −3 dB）直接抛异常。
- **限度**（都写进了 docstring 与 ROADMAP B9）：
  - 相位参考必须是调制器**实际给出**的相位。对着命令相位，3 % 两点增益误差读成 +1170 ps（残差 −21 dB）。
    之前被否掉的三种差分估计就栽在这里。
  - 色散的公共通路：单遍差 skew 的一个比例（Lagrange FIR：200 ps 读 184），但零 skew 读零（0.02 ps），
    所以闭环三遍收到 0.1 ps。强色散（5 阶 Butterworth 0.2 fs）停在约 10 ps。
  - 非线性记忆下读数不是 skew：实测 DPA + GMP-510，零 skew 读 +18 ps（旧估计器 −40 ps），残差 −20 dB。
- **没动的**：`estimate_env_skew`、界面与 Monte Carlo 里的 skew 校准（预设链路没有公共延迟，旧估计器在那里
  本来就准到 0.5 ps）。现有输出不变。
- **测试**：`tests/test_skew.py` 4 → 9 条。十一种改坏里十种变红；"高斯-牛顿只走一步"不变红——从粗扫的
  格点出发一步就进了容差，是这个改法本身没有后果，不是测试漏了。

### RX 频段噪声预算与时域对上了；`adpll_rxband` 改为连续时间口径（ROADMAP B3，2026-12-22）

- **为什么**：B3 和 `metrics/rxband.py` 都写着"远端噪底超出可行记录长度的 Welch 分辨能力，是物理限制"，
  所以这些预算一直没有仿真对照。这句话没被量过。
- **量出来不成立**：直接对相位误差做 Welch，没有载波可泄漏，约 100 次平均就到 ±0.6 dB。
  开环 DTC 路径 45–300 MHz 与预算差 ±0.2 dB（0.06 s 仿真）；ADPLL 事件引擎在载波上 1–20 MHz 差
  −0.3…+1.8 dB（0.4 s）。真正的限制是引擎的采样率（ADPLL 每个参考周期一步，采样记录最远到 fref/2，
  且是混叠后的谱），不是记录长度。
- **顺着偏差查到一处口径问题**：vendored 的 ADPLL 线性预算是采样数据模型，不带"调谐字保持一个参考周期"
  这一项。接收机看到的是连续时间输出，凡经调谐字作用的项应再乘 sinc⁴(f/fref)（`dco_quant` 已带一个 sinc²）。
  用事件引擎自己的连续时间波形验证（频率在周期内不变，相位误差在参考时刻之间恰好是直线）：
  - DCO 量化主导的 LTE-20，DCO 自身噪声置零：30–80 MHz 与连续时间预算差 0.4–0.9 dB；80 MHz 处比 vendored
    预算低 6.9 dB；120 MHz 处 vendored 有一个带内噪声的镜像（−137 dBc/Hz），引擎波形比它低 48 dB。
  - 换成 TDC 量化主导的环路：采样记录读 vendored 预算（0.4 dB），连续时间读低 sinc⁴（0.4 dB）。
- **`adpll_rxband` 的数因此变了**（polartx 侧包一层，vendor 没动）：LTE-20 在 30 / 45 / 60 / 80 / 120 MHz 是
  −142.3 / −144.6 / −147.5 / −151.6 / −154.3 dBc/Hz（原 −141.6 / −143.0 / −144.6 / −147.3 / −137.2）。
  新增返回 `ldbc_hz_sampled_model`（vendored 原样）与 `breakdown`；不再对缓存的预算做 log 插值，直接在
  偏移处求值。ex06 两个数并排打印。
- **没被验证的**：fref/2 以外 DCO 自身的噪声是输入规格（自由振荡 Leeson），引擎只在参考时刻有它。
- **调制下"高 1.5–3.6 dB"的初读**拆开是三件事，都不是预算错：上面的口径差；载波上量化器停着
  （读低 1.3–1.7 dB，调制搅白后才到预算假设的电平）；TDC 标称周期归一化误差（∝(Δf/f)²，只在几个环路
  带宽内，1 MHz 处 +8 dB，30 MHz 以外看不见）。
- **文档更正**：预算不在 `analysis/responses.py`（那里只有量化噪底、INL 杂散、ZOH 镜像），在
  `metrics/rxband.py`；README、`docs/architecture.md`、`docs/index.html` 三处指向改对。
- **测试**：`tests/test_rxband.py` 2 → 6 条，约 4 秒。十三种改坏各自变红（保持规律的四种写错、
  fref/2 以外的 DCO 项、L 与 S_φ 的 3 dB、DTC 预算缺抖动/缺 dither 整形，以及引擎内核里 DCO 噪声加倍、
  DCO 量化器去掉 dither）。

### Android 编译集重测，并且不再靠记（ROADMAP C6，2026-12-22）

- **为什么**：`docs/android.md` 的"42 / 101 个模块编译"是 2026-08-25 的实测，之后包涨到 117 个模块，
  分子四个月没重测。编译集是一个断言——"删掉这些 `.py` 后套件仍过"——断言只被证明过那一次。
- **重测发现的是机制漏了，不只是数字旧了**：编译集是写在 workflow 里的一张列表，新模块不在列表里
  就默认以字节码出货，没有任何检查会响。`cartesian`、`outphasing`、`rfdac`、`grid`、`gainspline`
  五个**建模模块**就是这么漏的，而文档写的是"建模模块编译成 `.so`"。
- **实测**（Python 3.11，宿主编译器，干净 venv，无 `.py` 可回退；同一环境的解释版作对照）：
  | 集合 | 模块 | 套件 |
  |---|---|---|
  | 解释版（对照） | 0 / 117 | 479 passed / 2 skipped |
  | 旧列表 | 45 / 117 | 479 passed / 2 skipped |
  | **新集合**（+ 上面五个） | **50 / 117** | 479 passed / 2 skipped |
  | 再加 `guispec`、`webhost` | 52 / 117 | 479 passed / 2 skipped |
  宿主 wheel 2776 → 3020 KiB。生成 C 里用到复数幂的模块 13 → 17 个，`-DCYTHON_CCOMPLEX=0` 照旧覆盖
  （50 个 `.so` 全扫，复数 libm 符号 0 个）。
- **CI 上的实测**（be61ab5）：`compiled-wheel`（Python 3.10）50 / 50 模块以 `.so` 导入，456 passed / 28 skipped，
  与同一提交的解释版 3.10 job 相同。*Android APK* workflow（run 50936616118，构建结论，不是真机运行）：
  两个 ABI 各交叉编译 50 个模块并以 `--no-undefined` 链接通过；wheel 2465 → 2683 KiB（arm64-v8a）、
  2605 → 2836 KiB（x86_64）；编译版 APK 里 polartx 是 67 个源码模块 + 100 个原生对象（上一次构建 72 + 90），
  APK 门禁 42 项全过。
- **顺带修**：CI 的 `test` / `test-floor` / `test-rtl` 三个 job 写的是 `pytest … -q`，与 pyproject 的
  `addopts = "-q"` 叠成 `-qq`，pytest 因此不打印 "N passed, M skipped" 那一行——上面那条对照是数进度点数出来的。
  三处 `-q` 已去掉。
- **改成持续验证**：
  - 编译集只在 `packaging/android_compile_set.txt` 一处，两条 workflow 都读它。
  - CI 新增 `compiled-wheel` job：每次 push 把同一集合编给 runner（Python 3.10，与 APK 内嵌的一致），
    装进没有源码的环境跑全量。
  - `packaging/check_compiled_install.py`：跑套件前逐模块确认解析到的是 `.so`。把源码树放上
    `PYTHONPATH` 时套件照样全绿但测的是 `.py`，所以"绿"本身不能证明跑的是编译版；这个脚本对
    三种对照（源码树在路径上 / 旧 45 模块 wheel / `.so` 旁有 `.py`）各自判红。
  - `tests/test_packaging.py`：每个模块必须有决定（在集合里 / `vendor/` / `NOT_COMPILED` 写明理由）；
    README 与 `docs/android.md` 的 "N / M" 对着源码树核对；两条 workflow 和 `docs/android.md` 的构建说明不许再手写列表（后者里还躺着旧列表的第三份副本）。
    十种改坏各自变红。
  - *Android APK* workflow 的 APK 门禁从抽查 4 项改为核对整个集合。
- **不编译的**：`vendor/`、`appbridge.py`（原有理由）；`guispec.py`（前端契约，内容都会显示在页面上）、
  `webhost.py`（手机上不导入）——后两个编译后套件也过，所以是选择不是编不过。

### skew 校准 → polar DPD 拟合这条序列量过了；skew 估计器两处修正（2026-12-21）

- **为什么**：上一条把"在带 skew 的链路上拟合是有偏的，先校 skew 再拟合"写进了 docstring 和 cairn，
  但只量了问题没量解法——现有的 `cal.estimate_env_skew` 够不够准，当时不知道（README 写的精度是"0.05 采样"，
  即 78 ps，而 50 ps 就让 14 bit 的拟合丢 4.5 dB）。
- **量出来的**：够，而且富余很多，没有加新算法。
  - 拟合对残余 skew 的容忍：14 bit 下 10 ps 以内感觉不到（−83.8 对 −83.9），20 ps 丢 0.4 dB，50 ps 丢 4.5 dB，
    78 ps 丢 10.5 dB。残差读数 `fit_info["static_nmse_db"]` 敏感得多：1 ps 就从 −85 抬到 −74 dB。
  - 估计器一遍的误差：160 / 320 MHz 宽带链 ≤ 0.5 ps（压缩 DPA、真调制器、噪声开），LTE-20 ≤ 9.5 ps
    （最差 0.0012 采样）；第二遍都在 0.5 ps 内。
  - 整条序列（200 ps → 估计 → 修正 → 拟合）：残差读数 −28.2 → −80.1 dB，表回到精确逆。
- **修了两处**（`cal/skew.py`）：
  - 网格比更新时钟细的运行上，`estimate_env_skew` 把时钟上的命令和网格上的输出直接相关，**静默**返回垃圾
    （注入 1 ns 读 −213 ns）。现在抛 `ValueError`。默认网格 = 时钟，所以现有输出不受影响（指纹 172/172 不变）。
  - `tests/test_skew.py` 的精度容差 0.05 采样 → 0.005 采样（实测 0.0001）。旧容差会放过一个让后续拟合丢 10 dB 的估计器。
- **没修、记下来的限度**：估计器量的是包络相对其命令的延迟，AM 与 PM **共同**的延迟（DPA 后的记忆、观测通路）
  也会被读成 skew，照它修正反而造出真 skew（纯输出延迟 0.3 采样：读 +469 ps，per-tone EVM −32.4 → −26.9 dB）。
  估计值本身分不出来，后面那次拟合分得出（残差读数真 skew 修完 −79.9，共同延迟"修"完 −20.2）。
  试过三种差分估计都不够稳，没有采用；记为 ROADMAP B9。
- **更正**：README 与 `docs/index.html` 的"估计精度 0.05 采样"是测试容差不是实测，改为实测值。
- **测试**：新增 4 条（校准 → 拟合的序列、拟合对残余 skew 的容忍、共同延迟不是 skew 且拟合看得出、
  网格细于时钟时拒绝），收紧 1 条。三种改坏各自变红（去掉网格检查、校正符号写反、估计量化到 31 ps——
  最后一种在旧容差下是绿的）。

### 链路自校准的极坐标 DPD 拟合换成前向复增益样条（2026-12-16）· numbers-move（只有 `PolarDPD.fit`）

- **为什么**：在一颗纯静态的 DPA 上，从链路测量拟合的表（`PolarDPD.fit`）应该和直接反演码表（`from_dpa`）
  一样好，实测不是：10 / 12 / 14 bit 下精确逆是 −65.8 / −77.1 / −83.9 dB，64 箱拟合是 −62.4 / −65.3 / −65.6，
  位宽加上去它不动。动手前猜的是"箱数太少"，**拆开量之后不是**（14 bit）：真曲线在 64 个箱中心的取值配上
  两个端点，折线本身就到 −83.8。地板来自三件别的事——
  1. 箱均值被当成曲线在**箱中心**的值，而箱里的样本不以箱中心为中心：最低三个箱读高 27.6 % / 2.6 % / 2.0 %
     （改配箱内命令均值 −65.6 → −70.5）；
  2. 两端没有端点：最低有效箱以下逆表钳在常数命令上，原点没锚住（只这一项就封顶在 −76.2）；
  3. 满幅映到最高有效箱的中心（命令 0.898），DPD 后的链路不再把 DPA 推到那以上——输出白丢 0.52 dB，
     EVM 是标量均衡的所以看不见。
- **改了什么**：
  - `PolarDPD.fit` 估前向模型 `y ≈ u · G(env_cmd)`、`u = env_cmd · exp(j·phase_out)`，`G` 为 8 个均匀节点的
    三次 B 样条复增益，最小二乘闭式解，再求逆成 256 点的表。线性化增益取**测量到的最大命令处的实测增益**，
    所以那个峰值映到自己：链路有包络余量（命令到不了 1）时不依赖峰值以上外推出来的曲线。
  - 估计器抽成 `polartx/gainspline.py`，实测采集通路 `measured.extract_polar_characteristics` 用同一份
    （该通路逐位不变：两套 OpenDPD 采集的表、系数、DPA 码表哈希相同）。`vendor/` 未动。
  - 新增 `dpd.fit_info`：`static_nmse_db` 是静态模型没解释掉的部分。静态表解释不了的东西（skew、记忆）
    会让拟合有偏，两张 LUT 上看不出来，这个读数是唯一的迹象（静态 DPA 14 bit −84.9 dB；200 ps skew 下 −28.2）。
  - 三种会被读错的测量现在抛 `ValueError`：经过 DPD 的测量；网格比更新时钟细的运行（以前死于 numpy 广播
    错误）；样本太少或命令全零。
  - **接口变化**：`fit(res, n_bins=64)` → `fit(res, n_knots=8, n=256)`；旧的箱均值路径没有保留。
- **动的数（numbers-move）**：只有用 `PolarDPD.fit` 的结果——ex06 的"DPD measured fit"一行。预设、GUI、RTL 导出
  用的都是 `from_dpa`，不动：指纹 172 项与 main 6ada29f 逐位相同。

  | 量 | 原来 | 现在 |
  |---|---|---|
  | 纯静态 DPA，拟合表的 EVM（10 / 12 / 14 bit） | −62.4 / −65.3 / −65.6 dB | −65.7 / −77.1 / −83.9 dB（精确逆 −65.8 / −77.1 / −83.9） |
  | 同上，输出功率相对精确表 | −0.52 dB | 0.000 dB |
  | ex06 LTE-20（ADPLL，噪声开）拟合表：EVM / ACLR1 / ACLR2 | −52.6 / −58.8 / −59.3 | −53.3 / −63.3 / −64.5（与精确表相同） |
  | 宽带 DTC 预设拟合表的输出功率（WiFi 160 / 320、NR） | −0.23 / −0.10 / −0.09 dB | 0.00 dB（EVM 由相位路径决定，本来就不动） |

- **限度**（都写进了 `cairn/polar-dpd-fit.md`）：在带 skew 的链路上拟合是有偏的（200 ps：在无 skew 链路上打分
  −57.6，精确 −83.9；旧箱法 −53.9），先校 skew 再拟合；单元失配是逐码的细结构，光滑曲线跟不上
  （σ = 1 % 时差 0.6 dB，与节点数无关）；Android 编译版里 `gainspline.py` 不在编译集内，以字节码随包（ROADMAP C6）。
- **更正**：README 的 ex06 一句原写"拟合的 LUT 与精确模型反演只差 0.5 dB"，那只是 EVM；ACLR1 / ACLR2 差的是
  4.5 / 5.2 dB。同一句里的 −37.2 / −44.5 / −62.6 与 ex06 的现状不符（现为 −37.0 / −43.1 / −63.3），一并按实测改了。
  `docs/index.html` 第 9 节还留着上一轮（静态提取换样条）没同步的"分箱提取""−50.0 dB，剩下的就是记忆"和
  旧的 AM-PM 跨度，这次补上；ex06 / ex09 两张图换成现在的输出。
- **测试**：`tests/test_polar_dpd.py` 3 → 10 条。十种改坏各自变红（按外推顶点归一化、相位参考换成命令相位、
  不拒绝经过 DPD 的测量、不查网格与时钟、默认 6 节点、表长 64、丢掉 AM-PM、残差读数算错、去掉保持惩罚、
  换回旧箱法）。求逆网格从 1025 改成 65 **不变红**——量过，这个数不敏感（0.1–0.3 dB），没有为它硬造断言。

### 实测静态提取换成带旋转的复增益样条（ROADMAP B2 的留待后定项，2026-12-16）· numbers-move（实测通路）

- **为什么**：ROADMAP 写的是"64 箱 LUT 在纯静态器件上有 −35 dB 的地板，来源是顶部稀疏箱丢弃后的钳位，换样条"。
  动手前把地板拆开量了一遍，**成因写错了**：在解析的纯静态器件上，64 箱原样 −35.16 dB；把提取时减掉的中位相位
  （0.99°）加回预测 −54.95；再只算最高有效箱以下的样本 −79.82。所以 −35 dB 是**被丢掉的旋转**
  （`phase − nanmedian(phase)` 之后再没放回去；0.99° 单独就是 −35.22 dB），顶箱钳位是第二层（−55 dB），
  箱数无关。只换样条不带旋转，地板不动（实测 −35.22）。
- **改了什么**（`measured.py`）：
  - 静态模型是 `y ≈ x · G(|x|/max|x|)`，`G` 为 6 个均匀节点的三次 B 样条、8 个复系数，最小二乘闭式解
    （vendored `bspline_design_matrix` / `lstsq_fit`，`vendor/` 未动）。`static_prediction` 直接求这条样条。
  - `ch["r_in"] / ["r_out"] / ["ampm_deg"]` 是它在 257 点上的采样（原来是有效箱的中心，≤ 64 点）；
    `ampm_deg` 相对新增的 `ch["rotation_deg"]`（最佳线性增益的相位，在复数域里取出，不绕圈），
    `dpa_from_measured` 把旋转加回 DPA 的相位表——链路对采集输入的静态输出在相位上也等于采集。
  - `chain_gain` 改为满幅处的增益 `|G(1)|`（原来是最高有效箱处的；160 MHz 2.2439 → 2.2647，纯约定）。
  - 采集没到过的幅度保持最近的增益（系数上相对权重 1e-9 的一阶差分惩罚）；样本太少时抛异常。
  - **接口变化**：`extract_polar_characteristics` / `dpa_from_measured` 的 `n_bins` 参数换成 `n_knots`（默认 6）；
    `ch` 的私有键 `_g_bin` / `_p_bin` 换成 `_knots` / `_coeffs`。旧的箱均值路径没有保留。
- **动的数（numbers-move）**：只有走 `polartx.measured` 的结果（ex09、ex21、GUI 的实测页）。其余不动：
  指纹 172 项与 main 80a5594 逐位相同（指纹不含实测通路）。

  | 量 | 原来 | 现在 |
  |---|---|---|
  | 纯静态器件的静态 NMSE（解析 / 12 bit 参考） | −35.2 / −33.4 dB | −88.0 / −73.8 dB |
  | DPA_160MHz 验证集：静态 / +无记忆 / +GMP-510 | −19.95 / −19.97 / −37.52 | −19.99 / −19.99 / −38.68 |
  | DPA_200MHz 验证集：静态 / +GMP-510 | −20.54 / −33.34 | −20.57 / −33.80 |
  | DPA_200MHz 的 AM-PM 跨度 | 22.8° | 8.8°（多出的 14° 全在最低一个箱） |
  | 静态链路 + 极坐标 DPD 的 EVM（10 bit） | −49.9 dB（12 / 14 bit 也是 −50） | −64.6 dB（12 / 14 bit −76.0 / −83.1） |
  | 记忆入链 + 整链 ILA（GMP-510） | −19.75 → −40.4（20.6 dB），ACLR −38.0 → −39.1 | −19.74 → −41.45（21.7 dB），ACLR −38.3 → −38.6 |
  | 合成热源 burst：静态 / +无记忆 / +快记忆 / +慢状态 | −12.12 / −18.85 / −23.68 / −37.00 | −18.23 / −18.97 / −23.94 / −39.12 |
  | 慢状态增益；平稳主采集上状态模型 | 13.3 dB；差 0.44 dB | 15.2 dB；差 0.08 dB |

  - GMP-510 残差现在与 PA_DPD 直拟（−38.7 / −33.8）持平：两段式不再比直拟差。
  - 合成热源的旋转是 14.9°；旧静态模型读的 −12 ~ −14 dB 里有 6 dB 是它，"无记忆多项式买回 6 dB"买的也是它。
  - 平稳快记忆残差 −41.9 → −43.5：`cairn/measured-memory.md` 里"什么限住的没有查"的候选之一（静态提取）占 1.6 dB，
    其余仍没有查。
  - 整链 ILA（GMP-510）不让 ACLR 变差的结论还在，但余量从 1.1 dB 缩到 0.26 dB。
- **复数平均的副作用是好的**：|y/x| 的箱均值会被与输入无关的扰动抬高（−20 dB 白扰动下，0.1 满幅处读高 2.3%，
  0.02 处读成 3.5 倍）；复增益的最小二乘不会（0.2% / 1.7%）。
- **限度**：0.1 满幅以下的相位仍定得弱（按 |x|² 加权；200 MHz 那份 23k 点的采集上 0.02 满幅处前后半段差 10.8%）。
- **新测试**（`tests/test_measured.py`，3 条新增、1 条改写）：旋转与满幅（含 137° 未对相位的采集、链路相位）、
  扰动不抬高增益、没到过的幅度；既有测试的门限按新实测收紧（静态链路 + polar DPD ≥ 25 dB、残差 ≤ −37.5 dB 等）。
  五种故意改坏各自变红（DPA 相位表不带旋转、预测不带旋转、0.87 处钳位、去掉保持惩罚、9 点表）。
- ROADMAP：B2 的"静态提取换样条"删除；顺手删掉早已了结的 C3，A1 里过时的"`CLAUDE.md` 第 5 条"改指 `AGENTS.md`。

### B8：outphasing 与 RF-DAC 的更新时钟和仿真网格分开（2026-12-11）· numbers-move（仅显式 `oversampling`）

- **为什么**：E1（polar_tx#22）只把极坐标链的时钟和网格分开了。这两个拓扑的时钟还随网格：给它们细于时钟的网格
  直接抛 `NotImplementedError`，`oversampling=16` 读到的是一颗 16× 时钟的芯片，三种拓扑在 ex22 里不能按同一口径比。
- **改了什么**：
  - `chain.hold_onto_grid` 是三个拓扑共用的定义：时钟速率的输出零阶保持到网格（按群延迟前移），抖动在保持之前转
    每个更新，LO 相噪转保持之后的输出。
  - **outphasing**：CFR 与分解在时钟上；两路分支各自保持、各抽各的边沿抖动，共用一份网格上的 LO；合路器在网格上
    相加两路保持后的输出。`theta` 与分支的码在时钟上。
  - **RF-DAC**：CFR、满幅与 I/Q 码在时钟上；新增 `RFDAC.noise_phase`（DTC 的同一契约，m = 1 时就是原来的抽样）。
  - `wifi_outphasing` / `wifi_rfdac` 不再传 `update_oversampling=None`：时钟是方案的 4×。`CartesianResult` /
    `OutphasingResult` 有了 `grid_hold`，ACLR 的 FFT 随它放大（同 `PolarResult`）。
  - 报告的网格说明：这两个预设从"时钟随网格（未分开）"变成与极坐标链同一句"采样网格未收敛"。
- **默认数字不动**：os 4 时时钟 = 网格。指纹 172 项里 168 项与 main de28ae4 逐位相同；另 4 项是这两个预设的报告，
  其输出、指标、画图数据逐位相同，变的只有那行网格说明。
- **动的数（numbers-move）**：只有显式传了 `oversampling > 4` 的调用。WiFi 320 MHz、噪声开、os 16 的 ACLR1：
  outphasing −60.13 → −53.96 dBc，RF-DAC −64.73 → −60.86 dBc（以前是更快的芯片，现在是同一颗芯片在更细的网格上）。
  `update_oversampling=None` 回到旧数，逐位。
- **与手工保持对上了**：ex22 原来用噪声关的手工保持估这两个拓扑；库内路径与它 RF-DAC 逐位相同、outphasing 差 1e-15，
  所以 os 4 的 ACLR1 偏保守 0.99 / 0.84 dB 这两个数没动。新量到的是噪声开：ACLR1 偏保守 0.86 / 0.73 dB，
  scalar EVM 少算保持下垂 1.11 / 1.05 dB，per-tone EVM 已收敛（0.04 / 0.03 dB）；全幅模板同样因更新时钟镜像 FAIL。
- **新测试**（`tests/test_grid.py`，5 条，替换掉原来断言 `NotImplementedError` 的那条）；七种故意改坏各自变红（已试），
  清单在 `cairn/wideband-grid.md`。
- **没做的**：双抽头 FIR 预设的时钟仍是它的网格。ROADMAP B8 删除。

### 重新 pin vendored pllsim：3d8611f → bc64cb2（analyze() 读 TDC 增益误差，polar_tx#28，2026-12-11）

- **为什么**：pll_simulator 把每个配置字段拨一格做了审计（pll_simulator#83），修了两批（#84、#85，#86 更正
  #85 只算到 16 次谐波）。被拷文件里变了 5 个，上游来请本仓跟。
- **改了什么**：
  - 23 个 pllsim 文件统一到 bc64cb2（issue 只要求动 5 个的头注释；统一是为了子树只有一个 pin，CI 只检出一个提交）。
    正文变了的 5 个：`arch/adpll.py`、`arch/base.py`、`core/boundaries.py`、`core/engine.py`、`core/tdcspurs.py`。
  - `adpll.py` 按三方合并（base 3d8611f）叠上上游改动，无冲突，本仓扩展部分前后相同；manifest 记新的正文哈希。
    `arch/frac.py` 的来源 `cppll.py` 改了，但没碰 `FracConfig`，只动头注释。
  - CI 按全 SHA 检出 bc64cb2。
- **数字一个不动（指纹逐位不变）**：本仓所有预设的 `tdc.gain_error` 都是 0。172/172 相同：ADPLL `analyze()` 12、
  `simulate()` 36（噪声开 / 关、带调制）、链路报告 58（18 个预设 × 噪声 × DPD × event）、其余 GUI 页 8、
  RTL / dp-cal 导出 58 个文件；`notes` 也相同；22 个示例输出相同。
- **设了增益误差才看得出来**：LTE-20 环路 +0.05，`analyze()` 噪声 189.1 → 207.3 fs，另有锯齿谱线 449.9 fs，
  平方和 495.3 fs 对 `simulate()` 489.7 fs（以前 `analyze()` 完全不读这个字段）。polartx 没有旋钮能设它。
- **本仓扩展补了同类缺口**：上游把"只给 `mod_dp_gain` 不给 `mod_freq`"改成抛 `TypeError`。本仓的
  `mod_freq_dp` 单独给时也会被内核悄悄丢掉，现在同样抛 `TypeError`。
- **新测试**（`tests/test_adpll_tp.py`）：
  - LTE-20 上 ±0.05 的增益误差，`analyze()` 的噪声 ⊕ 谱线与 `simulate()` 相差 5 % 以内（实测约 1 %）。
    旧副本上是 189 对 490 fs，变红（已试）。
  - 只给 `mod_freq_dp` 抛 `TypeError`；去掉那条检查，测试变红（已试）。
- **已知限度**（见 `cairn/adpll-event-engine.md`）：EDGE 预设落在有理信道上，event 引擎的抖动随 TDC 码沿位置
  摆动（20 ps 2074.5 fs、21 ps 1844.0 fs，`analyze()` 都在 2103–2109 fs）。本仓 EDGE 预设走 `response`，
  发布的数不受影响。
- 另：AGENTS.md / CONTRIBUTING.md 的 GitHub 工具说明更正为 `gh api` REST（内置 GitHub MCP 已下线）。

### 重新 pin vendored pllsim：5564c64 → 3d8611f（扣除式 TDC dither，polar_tx#26，2026-11-18）

- **为什么**：fmcw_radar 要用 pll_simulator#80 的扣除式 TDC dither（PR #81 / #82）。它的 pllsim
  是经本仓拿的，所以本仓先跟。
- **改了什么**：
  - 23 个 pllsim 文件统一到 3d8611f。上游在被拷文件里改了 4 个：`arch/adpll.py`、`blocks/tdc.py`、
    `core/boundaries.py`、`core/engine.py`。
  - `adpll.py` 是本仓的扩展件（`mod_freq_dp`、`dp_cal` 步进内核），按三方合并（base 5564c64）
    叠上上游改动，无冲突，manifest 记新的正文哈希。`arch/frac.py` 的抽取来源没变。
  - CI 按全 SHA 检出 3d8611f。
- **数字一个不动（指纹逐位不变）**：ADPLL 38/38（5 个预设 × 两引擎 × 噪声、`analyze()`、浮点校准轨迹、
  定点金向量）、宽带 124/124（含 18 个 GUI 报告）、RTL / dp-cal 导出 43/43 逐字节、22 个示例输出逐字相同。
  dither 默认关（`TDCConfig.dither_lsb = 0`）。
- **提示变了**（`simulate()` 的 `notes`，本仓测试与报告都不读）：
  - event 模式下 BLE 1M/2M 原来的 "loop never reached the configured fout" 消失。那是带调制时锁定检测
    没减 `mod_freq` 的误报，上游修了。
  - 所有 event 模式 ADPLL 预设多一条 "TDC quantization follows the modulation"（TDC 只有 0.17 格 RMS
    抖动）。这条对周期斜坡是实情，对本仓的随机数据调制只是信息。
- **新测试**（`tests/test_adpll_tp.py`）：
  - 扣除式 dither 在本仓扩展的内核里确实被扣掉：BLE 2 LSB，相位误差 5.23 → 5.55 mrad；不扣的话
    dither 本身有 89 mrad。2 LSB 起那条新提示消失。
  - 在线 `dp_cal` 开着 dither 照样收敛：5 % 失配，1.05 → 1.0016。
  - 把内核里扣除那一行去掉，第一条变红（已试）。

### 重新 pin vendored padpd：44cbcb3 / 08b9725 → a9220d6（PA_DPD main，2026-11-17）· numbers-move

- **为什么**：padpd 的 pin 混在两个提交上（多数 44cbcb3，`pa/thermal.py` 与 `gain_modulation.py` 在 08b9725），
  上游此后改了被拷文件里的 8 个：PA_DPD#4 的按时间定义的 PA 记忆、带抽头间隔的 MP / GMP（02ca433 及
  4eb908a / b9bb6a6 / a9220d6 的说明修正），ILA 保留最好的一轮（d5750c2、70d6cc3 的 1 dB 容差、995e315），
  `deploy/fixed_point.py` 给整数 RTL 用的指数（9d9c4b6，PA_DPD#2），`thermal.py` 的 `fir_fs` 透传。
  现在 50 个 vendored 文件里 padpd 的 27 个统一在 a9220d6；`pa/presets.py` 按新版重新抽取（上游唯一的
  改动在被丢弃的 `ddr_volterra_default` 里，抽取件正文不变）；`CascadePA`（新的 `pa/cascade.py`）没有被任何
  vendored 文件引用，不拷，理由写在 `vendor/padpd/pa/__init__.py`。CI 的 vendor-drift 按全 SHA 取 a9220d6。
- **没动的（指纹逐位不变）**：宽带 124/124（18 个预设 × DPD × 噪声、18 个 GUI 报告、FIR 预设）；
  RTL / dp-cal 导出 43/43 逐字节相同——`fixed_point.py` 只加了方法，本库导出不用它，dsp_ip 的向量不动；
  参考 / 漂移 / 热 PA、B2 慢状态流程（`synthetic_thermal_source` → `dpa_from_complete_source`，含
  τ 辨识与残差 NMSE）、MP / GMP 拟合、定点模型全部逐位相同（PA_DPD#4 的 `fs` / `fir_fs` / `tap_spacing`
  默认值即旧行为）；22 个示例里 21 个输出逐字相同（ex08、ex12、ex21 在内：它们的 ILA 第二轮没有发散）。
- **动了的**，全部归因到 ILA 保留最好一轮（PA_DPD d5750c2 + 70d6cc3）：整链 ILA 在第二轮发散的链上
  现在停在第一轮。`keep_best=False`（旧的固定两轮）逐位复现旧数。

  | 量 | 改前 | 改后 | 被保留的轮 |
  |---|---|---|---|
  | ex09 实测 DPA_160MHz + 残差记忆，整链 ILA（GMP-510）EVM | −36.50 dB | **−40.37 dB** | 1（第二轮校验 −34.0 → −30.0） |
  | 同上 ACLR | −33.8 dBc（比无 DPD 的 −38.0 差） | **−39.1 dBc** | 1 |
  | 同上 ILA 买回 | 16.7 dB | **20.6 dB** | 1 |
  | 同链默认 GMP 结构的 ILA（`cairn/measured-memory.md`） | 13.0 dB，ACLR → −32.0 | **15.6 dB**，ACLR → −34.7 | 1（第二轮差 1.4 dB） |
  | 逐次归一化的非静态链，ILA 收益（`test_fixed_full_scale_is_required`） | ~4.0 dB | **14.7 dB**（固定满量程 48.5 dB） | 1 |

  **更正**：README / ROADMAP / `cairn/measured-memory.md` 原写"ILA 在这里拿频谱换 EVM（ACLR −38 → −34）"
  ——那是发散的第二轮。GMP-510 结构下保留第一轮，EVM 与 ACLR 一起变好；默认结构仍是拿 ACLR 换 EVM。
  `test_ila_linearizes_the_measured_dpa_with_its_residual_memory` 原来断言 ACLR 变差，现在断言变好、
  断言保留的是第一轮，并断言旧的固定两轮仍给出旧的交换（变化在留哪一轮，不在模型或链）。
  `test_fixed_full_scale_is_required` 改为与固定满量程的同一条链比（14.7 vs 48.5 dB），不再按 15 dB 的
  阈值——那个阈值离新读数只有 0.3 dB。

### E1（polar_tx#22）：仿真网格与 DTC/DPA 更新时钟分开（2026-11-16）

- **为什么**：array_tx 报 FR2 400 MHz 在 os 4 上 ACLR2 读高 4.7 dB。查下来，本库的 `oversampling` 同时是仿真网格和
  DTC / DPA 的更新时钟（`f_update`、`f_dpa` 默认等于 `fs_bb`），所以 os 4 → 16 量的是"4× 时钟的芯片"对"16× 时钟的芯片"，
  不是网格收敛——这种读法到 os 32 也不收敛（理想 DPA ACLR1 os 32 − os 16 仍差 3.4 dB）。
- **做了什么**：预设的硬件时钟定为 4×（架构选择器的 `osr = 4` 本来就是这个立场）；`ChainConfig.f_clock` 与预设的
  `update_oversampling`（默认 4）把时钟和网格分开——网格细于时钟时整条数字链在时钟上跑，输出零阶保持到网格，
  抖动按次更新、LO 相噪在网格上且时钟 Nyquist 以下与时钟速率那份逐 bin 相同（`DTCPhaseModulator.noise_phase`）。
  报告的 conventions 新增 grid 条（`polartx.grid`，口径同 array_tx `disclaimer_for`）。`PolarResult.aclr()` 与报告的
  PSD 按保持倍数放大 FFT（固定 4096 点时细网格把信道边缘抹进邻道，WiFi 80 MHz 读差 4 dB）。
  `nr_dtc().make_waveform` 现在把 `oversampling` 传给 `nr_waveform`。新增 ex22、`tests/test_grid.py`。
- **默认数字一个不动**：默认网格 = 时钟，走原路径。宽带指纹 124/124（18 个预设 × DPD × 噪声、18 个 GUI 报告、FIR 预设）
  与 b007e60 相同，RTL / dp_cal 导出 43 个文件逐字节相同。
- **会动的是显式传了 `oversampling` 的调用**（array_tx 的扫描），因为同一个参数现在只换网格。issue 的复现
  （`nr_dtc(bw=400e6)`，无 DPD，噪声关），改前 → 改后：

  | DPA | 量 | os 4 | os 8 | os 16 |
  |---|---|---|---|---|
  | 理想 | ACLR1 [dBc] | −64.54 → −64.54 | −70.19 → −65.03 | −74.37 → −65.14 |
  | 理想 | ACLR2 [dBc] | −61.81 → −61.81 | −67.61 → −63.79 | −73.24 → −64.18 |
  | Rapp p2，AM-PM 8° | ACLR1 [dBc] | −37.29 → −37.29 | −37.60 → −37.54 | −37.55 → −37.56 |
  | Rapp p2，AM-PM 8° | ACLR2 [dBc] | −60.14 → −60.14 | −63.30 → −61.89 | −64.66 → −62.19 |

  原因全部归到网格：改前的 os 8/16 是更快的芯片，改后是同一颗芯片在更细的网格上；`update_oversampling=None`
  逐位复现改前的数。outphasing / RF-DAC 预设与 FIR 预设的时钟仍随网格。
- **没做的**：默认网格没提（见 ROADMAP B7——提到 16 会让 WiFi / NR 模板全部因更新时钟镜像 FAIL，待定）。
  盘点表与收敛表在 `cairn/wideband-grid.md`。

### C5 了结：vendored `adpll.py` 进上游内核，pllsim 子树单一 pin 到 `5564c64`（2026-11-12）

- **为什么拖了三个月**：上游把逐周期循环搬进了 numba `@kernel`，本仓的在线两点增益校准
  （`dp_cal`）每周期回调一个 Python 对象，装不进去，`adpll.py` / `frac.py` 只好停在 `d7be4712`。
  代价是实测出来的：上游 v0.9.1 起 `analyze()` 能报出 B1 那个 TDC 量程错误，我们拿不到。
- **怎么装进去**：照上游 TDC 周期 / Kdco 校准器的样子，`dp_cal` 变成"步进内核 + 状态向量"，
  步进函数作为参数传进 TDC 内核。浮点 `SignSignLMS` 由 `lms_dp_step` 适配；定点
  `FixedSignSignLMS` 提供 `kernel_view` / `kernel_done`，对象接口、内核、`golden_trace`
  共用同一对标量内核（`_quantize`、`_update`），仍可单独被 vendor 走（没有 jit 时退回纯 Python）。
  只有 `.step/.value` 的旧式校准器会被按名拒绝。
- **跟进的上游内容**：TDC 量程不足的 `analyze()` 提示、TDC 抖动项与整数 N 死区提示（#77）、
  TDC 抖动跨边沿回绕（#78）、新增 `core/tdcspurs.py`；`frac.py` 只剩 FracConfig。本仓预设
  不设 TDC 抖动、FCW 都是小数，这些不动任何数字。量程检查改用上游 `code_span`。
- **验证**：5 个 ADPLL 预设 × 两种引擎 × 开关噪声、`analyze()` 噪声预算、浮点校准轨迹、
  定点金向量码流——38/38 与改前逐位相同（README 的 0.9984 / 3.18 % 不动，dsp_ip 手上那份
  向量仍对得上）。装 numba 后编译与解释 38/38 逐位相同；新增 CI `test-jit`。
- **速度**（BLE event，104k 周期，`simulate()` 含后处理）：旧循环 0.41 s，新内核解释 0.36 s，
  numba 0.07 s。文档里"Python 循环 ~1–2 Mcycles/s"与实测不符（解释约 0.3），一并更正；
  ROADMAP C4（"numba 化值得重新评估"）随之了结。
- 测试 360 → 363 个函数（定点对象/内核同一规则、回调式校准器被拒、编译与解释一致）。

### B1 了结：event 引擎没有"相位推进"限制，坏的是 LTE-20 预设的 TDC（2026-11-12）

- **真因**：LTE-20 预设的 TDC 是 1 ps × 默认 7 bit = 127 ps，只覆盖 1.95 GHz DCO 周期
  （513 ps）的 1/4，小数相位过了 0.25 UI 就饱和——连不调制的锁定都是坏的（0.109 rad）。
  2026-08-10 据此写下的"event 引擎只在每周期推进 ≪1 UI 时有效"是从这一个失败配置
  归纳错的。触发重查的是 fmcw_radar 的反例（polar_tx#19：1 GHz 扫频推进 495 % 照样跟得住）。
- **修正**：预设按 `fout` 算 TDC 位数（LTE-20 → 10 bit）；`ADPLLTwoPoint` 构造时检查 TDC 量程
  ≥ 一个 DCO 周期，否则抛 `ValueError`；删掉按推进量发的 `RuntimeWarning`，
  `ui_per_ref_cycle_p99` 留作描述，新增 `dco_dev_frac_p99`。
- **数字**：LTE-20 event 引擎 EVM −14.7 → −44.5 dB，ACLR −24.0 → −60.1 dBc，mask FAIL → PASS；
  response 引擎（默认）逐项不变（−53.3 dB）。剩下约 9 dB 是 TDC 按标称周期归一化在 ±2 %
  调频下的读数误差——真实芯片也有、线性模型没有的一项，保留并写明。BLE/EDR 两引擎一致到 0.1 dB。
- `dp_cal` 的说明补上：在线校准要求零均值调制，频率斜坡不适用（fmcw_radar 报告）。
- 三个 GUI 测试原拿 LTE event 告警当"运行时告警到达页面"的样本，改用 outphasing 忽略 skew
  的告警；页面渲染告警交给 jsdom harness。ROADMAP B1 删除，C5 补上代价与等待方。
- 测试 359 → 360 个函数。

### 整条数字极坐标链的金向量（2026-11-06）

- **`export/rtl_vectors.py`** 加四组：`cfr_clip`（`emit_cfr_clip_rtl` 的随机流 + WiFi-20 包络，9728）、`phase_acc`（`emit_phase_acc_rtl` 的流，2048）、`thermo`（10 位 / 7 温度计段 DPA 的全部 1024 码）、`datapath`。
- **`datapath_golden`**：`emit_datapath` 的各块第一次按样本串成一条，级间位宽在此写死，请审阅：
  - 幅度路：CFR 削顶 → 取高 8 位做 LUT 地址 → 幅度码取高 10 位做 DPA 码 → 温度计 + 二进制。
  - 相位路：相位累加（19 位）→ 减去 AM-PM 校正（`chain.py` 同号，14 位 π 缩放左移 5 位）→ EFM1 抖动（11.8）。
  - WiFi-20 突发：8704 样本，削顶 0.84 %，LUT 用到 192 个地址，DTC 平均误差 < 0.01 LSB。
- 为什么：dsp_ip 要把这五个块和整条链做 RTL lockstep，向量来自本库导出。算法与已有数字不变。
- 测试 357 → 359 个函数。

### 外部 RTL 对照用的金向量：DTC 抖动、DPD LUT、dp_cal 覆盖变体（2026-11-05）

- **`export/rtl_vectors.py`**（新）：`python -m polartx.export.rtl_vectors {dtc_random,dtc_ramp,dpd_lut} OUTDIR`。
  - 把 `export/rtl.py` 已用自带 testbench 校验的两个块写成逐行整数流 + `*_dims.svh` + `*_meta.json`，供 dsp_ip 按哈希 pin、逐样本对照。
  - `dtc_random` 是 `emit_dtc_dither_rtl` 的同一串（种子 7，2048 字）。
  - `dtc_ramp` 是常数频率字（0.0123456789 周/样本）驱动的相位累加器输出（4096 样本，含回绕）。
  - `dpd_lut` 是 `run_rtl_export` 那个 DPA 的双 LUT ROM 镜像（与 `emit_dpd_rtl` 逐字节相同）、全地址扫一遍再接 WiFi-20 突发的 8 位包络地址流（共 8960）、查表结果，meta 带浮点 LUT。
- **`export/dp_cal_vectors.py --variant`**：
  - `ble_m5pct`（从 0.95 起）：尾段 0.99836 / EVM 3.28 %。
  - `sat_top`（16 位值寄存器，上限 0.99998）：39 % 的周期顶在上限，尾段 0.99778 / 2.67 %。
  - `narrow`（相位误差 4 位、回归量 5 位 / 32 kHz、ema 2⁻⁸）：尾段 0.99857 / 3.81 %。
  - 默认集输出逐字节不变。
- 为什么：dsp_ip 要把这两个块与 dp_cal 的更多角落做成 RTL lockstep，规矩是向量来自本库的导出。算法与已有数字不变。
- 测试 351 → 357 个函数。

### 在线两点增益校准的定点版 + 金向量（2026-11-05）

- **`cal/dp_cal_fixed.py`**：`FixedSignSignLMS`——与 vendored `SignSignLMS` 同一更新律、同一引擎接口
  （`.step(err, reg)`、可写 `.value`，直接挂 `ADPLLTwoPoint.dp_cal`），状态全是整数：相位误差 10 bit
  （LSB 2⁻¹² UI）、回归量 12 bit（LSB 500 Hz）、两个去均值 EMA 为 `A += x − (A >>> 10)`（ema = 2⁻¹⁰，
  浮点是 1e-3）、值寄存器 18 bit 无符号、LSB = 步长 2⁻¹⁶（浮点 mu = 2e-5），饱和不回绕，`sgn` 保留精确 0。
  位宽都是 `DpCalFixedConfig` 配置；`golden_trace` 是整数码上的同一更新。只依赖 numpy，便于外部 vendor。
- **为什么**：dsp_ip（bit-true DSP IP 库）要给这个校准环做 RTL，规矩是定点参考在消费方（本库）里、
  RTL 逐位等于它；浮点版没有可对照的整数真值。vendor 文件、浮点算法与已有数字都没动。
- **`export/dp_cal_vectors.py`**：跑 `test_dp_cal_online` 的同一 BLE 场景（event、5 % 增益误差、2000 bit、
  种子 5/3），写逐参考周期的输入码 / 值码（104 004 行）、`dp_cal_dims.svh`、`dp_cal_meta.json`；两次导出逐字节相同。
- 实测（同一场景）：定点尾段均值 0.99842、EVM 3.178 %；浮点 0.99887、3.076 %。调制开启后 14 919 个周期越过 1.0
  （每周期至多 1 LSB 的下界是 3 277）。位宽扫描：e 4 bit 仍收敛（尾段 0.99675、EVM 3.69 %），回归量 5 bit、
  ema 2⁻⁸、步长 2⁻¹⁵ 都过 `|tail−1| < 0.01`、EVM < 3.8 %。
- 测试 342 → 351 个函数（新增 `tests/test_dp_cal_fixed.py`）。

### GUI 改版 P4b：Streamlit 与 Qt 前端退役，桌面改用应用窗口（2026-10-29）

- **删除** `gui/`（Streamlit）、`polartx.guiqt`、两份 GUI 测试、两个打包入口、`gui` / `guiqt`
  extra，以及只为旧前端存在的 `guiutil.honoured_knobs` / `chain_overrides`。三份手写前端
  曾经漂移并算错过（P0）；现在界面只有 `webui/www/` 一份，"前端同步"成了结构性保证。
- **`polartx-gui` = 新宿主**：本地服务 + Edge/Chrome 的 `--app` 窗口（独立持久 profile），
  关窗即停服务；`--tab` 用普通标签页；二次启动只开窗口指向已在运行的宿主。Windows 上关掉
  `SO_REUSEADDR`，否则第二个实例能悄悄绑上同一端口。
- **Windows exe**：两条 workflow 各打一个 `polartx-gui[-nuitka].exe`（无 Qt、无 Streamlit），
  冒烟由 `packaging/smoke_webhost.py` 做：页面及资源、bridge、一次工作台运行、RTL 导出——
  不再只是"HTTP 200"。CI test-gui 去掉 Qt/Streamlit，改跑同一冒烟脚本。
- 测试 353 → 342 个函数（删 19，新增 `test_webhost.py` 8 个）。

### GUI 改版 P4a：其余页面迁入新页面（2026-10-29）

- **页面分三组九页**：设计（工作台、拓扑对比、选型）、验证（校准、实测数据、合路与陷波）、
  量产与交付（良率、RTL 导出）。校准与实测数据第一次上手机。
- **效率进工作台**：每次运行都报调制平均效率与平均回退（BLE 恒包络 85 %，WiFi 160 约 43 %，
  RF-DAC 约 28 %），连同口径说明（模型律，非实测）；CFR 的效率–EVM 取舍用扫描即可看到。
- **实测数据页**（`guiutil.run_measured_report`，桥方法 `measured`）：完整源的慢状态记忆反演，
  没有文件时用合成自加热虚拟 DUT——τ 5.14 / 29.64 µs，残差阶梯 −12.1 / −18.9 / −23.7 / −37.0 dB；
  桌面可填 npz 路径。
- **校准页**（桥方法 `calibrate`）：skew 估计（波形对齐 / ACP 盲估计）、两点增益、DTC 查表。
- **选型 → 工作台**：报告带 `workbench_preset`，页面一键打开到工作台确认。
- **旧标签改画图数据**：FIR、选型、合路、良率报告返回 plots，页面在 canvas 上画（对数轴、
  反向回退轴、分类刻度、柱状图），PNG 由同一份数据画出。
- **RTL 导出只在桌面**：`webhost.DESKTOP_METHODS`，页面仅在桌面宿主显示该标签。
- 测试 345 → 353 个函数。

### GUI 改版 P3：基线、扫描、历史、拓扑对比（2026-10-29）

- **钉基线**：任一次运行可钉为基线，指标卡显示与它的差值（按指标自身"越低越好 / 越高越好"
  着色），图在同一面板下叠画基线迹线。
- **一键扫描**：每个数值控件旁的"扫描"把它扫过自己的范围（其余保持当前值），作为额外的
  图标签显示，点按 mask 判决着绿 / 红，虚线标当前值，可切换要看的指标。
  `guiutil.run_sweep` / `sweep_points`，桥方法 `sweep`。
- **运行历史**：最近 8 次（预设、改过的控件、首个指标与 mask），点一下恢复；存在本机。
- **拓扑对比页**：极坐标 / outphasing / RF-DAC 同一 burst、同一 seed、同一组共享控件（DTC
  位数、skew、CFR；每个拓扑只接受它提供的），一张表加叠加频谱。`guiutil.run_compare`，桥方法
  `compare`。
- 扫描与对比都只是编排：测试要求每个点与手工单跑逐项相等。浏览器测试覆盖基线 Δ、扫描、
  历史恢复与对比，并断言全页 id 唯一（对比页曾与工作台撞 id）。
- 新交互只在新页面；Streamlit / Qt 将在 P4 退役。测试 339 → 345 个函数。

### GUI 改版 P2：一个页面，三个宿主；新工作台（2026-10-29）

- **页面进 Python 包**：`src/polartx/webui/www/`（wheel / sdist 都带，CI build 任务检查）。
  APK 经 Gradle `assets.setSrcDirs` 打包同一份文件（路径与 `MainActivity` 不变，Android
  workflow 检查两个 APK 都带）；桌面与浏览器用新入口 **`polartx-web`**（`polartx.webhost`：
  标准库本地服务，`POST /call` 即 `appbridge.call`，只绑 127.0.0.1）。
- **新工作台**：控件全部由 `guispec` 规格生成（默认值来自预设签名），改参数 250 ms 后重算，
  请求合并不积压；指标卡带中英标签与单位，口径与运行告警常驻；图由 `charts.js` 在 canvas
  上画报告的 plot 数据（明暗主题、指针读数取真实采样点）。桌面三栏，手机为指标、图、
  底部参数抽屉，页面列表在桌面是侧栏、手机是抽屉。FIR / 合路 / 选型 / 良率四个标签暂留原表单。
- **真浏览器测试**：`tests/test_webui.py` 用 Chromium 对真 bridge 驱动——skew 0→0.3 ns 时
  EVM 恶化 >10 dB 且 mask 由通过变失败、RF-DAC 只给 DAC 位数（12）、LTE event 引擎的越界告警
  上页面、语言切换不丢控件、390 px 无横向滚动。CI test-gui 装 Chromium，跳过即失败。
- 编译版 APK 风险已排除：本机按同样参数 Cython 编译 `presets` 后，62 个旋钮默认值与纯
  Python 版一致。
- 测试 331 → 339 个函数。

### GUI 改版 P1：界面规格层 `guispec`（2026-10-28）

前端从此渲染描述，而不是各自手写表单（计划见 `cairn/gui-redesign.md`）。

- **旋钮规格**：每个非对标预设提供哪些旋钮（id、中英标签、单位、范围、分组、到预设关键字的
  换算），默认值**从预设函数签名读出**，不手填。新增 DTC dither / 抖动、包络下限、CFR 关闭、
  WiFi/NR 的极坐标 DPD、ADPLL 引擎（response / event）、RF-DAC 自己的 DAC 位数（默认 12）。
- **两条把规格钉在库上的测试**（`tests/test_guispec.py`）：表单全取默认 → 输出与不加覆盖的
  预设逐位相同；每个旋钮拨一次 → 输出样本必须变（抖动与两点匹配下的环路带宽只在开噪声时
  起作用，按物理在开噪声下比），"设置被忽略"告警即红。两处都做了 break-check。
- **报告带出告警与口径**：`run_chain_report` 返回运行时告警（LTE-20 用 event 引擎越出适用域，
  此前在报告层就消失了）和计算口径（均衡方式、mask 来源、ADPLL 引擎）；三端都显示。
- **图数据**：报告返回 `plots`，PNG 由同一份数据画出（测试逐线比对）；频谱 max-hold 抽到
  ≤2048 点，过桥时取 5 位有效数字（WiFi 160 一次约 130 KB，不含 PNG）；`figure=False` 跳过出图。
- **桥**：`list_presets` 带全部旋钮规格与分组；`chain` 接受按旋钮 id 的显示单位取值（`values`）、
  可不出 PNG（`png=False`），并返回 plots / conventions / warnings / metric_info。
- 每个报告指标都有标签、单位与好坏方向（`metric_info`），新指标键没描述即测试红。
- 测试 319 → 331 个函数。

### GUI 改版 P0：六处不依赖改版的修正（2026-10-28）

审视三个前端时实测到的问题，先在现有三端修掉；改版本身（界面规格层、一套界面三个宿主、
实时工作台）按 `cairn/gui-redesign.md` 分阶段做。

- **旋钮去哪个预设由 `guiutil` 一处决定**（`_HONOURS` / `honoured_knobs` /
  `chain_overrides`）。此前三端各按预设名子串猜，两处已经算错：DTC 位数旋钮（11）
  被当作 RF-DAC 的 DAC 位数发过去（它自己的默认是 12）；AM/PM skew 出现在 outphasing、
  RF-DAC 和 BLE 上——前两者没有包络通路，BLE 上 0→10 ns 输出逐位相同。现在三端只显示
  该预设接受的旋钮（Qt 置灰、网页不显示、手机隐藏），手机桥也按同一张表丢弃。
- **outphasing 中和 skew 时告警**，与 `CartesianTX` 一致（architecture §6 的规矩）；
  标准预设的结构性差异（打孔、headroom）不告警。
- **Bluetooth 报带内发射而不是通用 ACLR**：通用 ACLR 在一个波形带宽处取邻道，GFSK
  自身频谱还在那里（BLE LE-1M 读 −22.2 dBc，同一次运行在 ±2 / ±3 MHz 是 −56.0 / −60.5 dBc）。
  LE 2M 用 ±4 / ±6 MHz（与 `ble_mask` 同一缩放）；GFSK 另报频偏均值与漂移（本 burst
  自身载荷，不是认证码型）；右图从单位圆换成频偏轨迹。EDGE 不是 Bluetooth，保留 ACLR。
- **校准计算移进 `guiutil`**（`run_skew_cal` / `run_twopoint_cal` / `run_dtc_cal`），
  两个页面不再各写一份物理；有测试挡页面重新 import `cal`。
- 默认预设按名字（`DEFAULT_PRESET`），不再 `index=6`；网页首页与选型页文案更新到
  四种拓扑，并有测试要求首页提到每一页。
- 测试 307 → 319 个函数。

### array_tx 带回来的四处修正（2026-10-13）

姊妹库 array_tx（多单元阵列发射机，每单元一条 vendored polar_tx 链）在里程碑 1 里踩到的问题，修在这里再换 pin：

- **NR 数字表补 120 kHz 的 50 / 400 MHz 行**（TS 38.101-2 Table 5.3.2-1：32 / 264 RB）。`nr_dtc(bw=400e6)` 之前只能建链不能造波形，
  array_tx 只好自己拼 `GenOFDMConfig`。
- **`nr_dtc` 的 `fs_bb` 报错了**：它沿用 WiFi 计划的 `bw * oversampling`（100 MHz → 400 MS/s），而 NR 波形跑在 FFT 网格上
  （4096 × 30 kHz × 4 = 491.52 MS/s）。现在报波形真正的速率，表里没有的 (bw, scs) 在建预设时就报错，不等到 `make_waveform`。
- **`CartesianTX` 读 `fs_scale_fixed`**：此前 RF-DAC 每个突发按峰值重标定满刻度，DPD 把峰值扩展后会被重新归一化、工作点漂移
  （array_tx 的 ILA-GMP 在这条链上静默失效）。现在与 `PolarTX` 同样可钉；`IGNORED_CHAIN_FIELDS` 少一项。
- **一个开关只改它管的量**：DTC 与 RF-DAC 的抖动正态抽取在 `jitter_rms_s = 0` 时照抽（零尺度），LO 相噪样本接在同一流上时不再因为
  关掉抖动而换实例（Halo 的教训："抽了再置零"）。抖动 > 0 的既有结果逐位不变；只影响"抖动为 0 且 LO 相噪开且 `lo_pn_seed=None`"的组合。
- 测试 +4（307）。
- **CI：`guiqt` 额外依赖钉 `PySide6<6.12`**。10-13 的 `test-gui` 任务两次都在 Streamlit AppTest 里 Bus error（退出码 135），
  与 10-03 成功运行的唯一依赖差异是 PySide6 6.11.2 → 6.12.0（pandas / pyarrow / streamlit 同版本）；本地用 6.12.0 在未动的 main 上同样崩（SIGSEGV），
  换回 6.11.2 两边都过。与本轮四处修正无关。

### 虚拟 DUT 的 −35 dB 地板被上游修掉，阶段 2 数字重测（2026-10-03）

PA_DPD 修了 `ThermalReferencePA` 每 128 采样重启 FIR 的 bug（bd55928，pin 08b9725）：
FIR 对整段连续跑，只有 Saleh 级按块换热参数。按 vendor 规矩只重拷 `pa/thermal.py` 和
`gain_modulation.py`（后者只改了 docstring——它此前把 0.47 / 0.51 的滞回读数归为估计器
偏差，其实是同一个 DUT bug；不拷 `--strict` 会报 stale），其余 padpd 文件两个 SHA 间逐字节
相同、pin 留在 44cbcb3；CI 的 PA_DPD checkout 钉到 08b9725。

测试 `test_the_virtual_dut_floors_every_model...` 改为
`test_the_virtual_dut_is_one_continuous_device_when_the_heat_is_frozen`：断言地板**消失**
（`heat_gain=0` 时分块与连续调用逐采样一致到 1e-12 满量程，实测 8.9e-16，块首三个采样
包含在内；平稳快记忆残差 < −38 dB），不是放宽阈值。换回旧 `thermal.py` 变红（已验）。

| 量 | 修前 | 修后 |
|---|---|---|
| 离线 τ（真值 5 / 30 µs） | 5.13 / 29.59 µs | 5.14 / 29.64 µs |
| burst：状态残差 vs SplineGMP 残差 | −31.91 vs −23.33 dB（+8.6） | −37.00 vs −23.68 dB（+13.3） |
| 预热平稳主采集：状态 vs 快记忆 | −33.92 vs −34.04 | −41.46 vs −41.90 |
| 入链对实测 burst | −32.0 dB | −37.2 dB |
| 冷启动 54 µs 主采集上的假性增益 | 5.4 dB | 7.6 dB |

ex21 去掉了 panel (a) 对块首采样的掩蔽和"DUT 地板"那行，改打印冻结状态下的逐采样误差。
README ex21 行、ROADMAP B2、`cairn/measured-memory.md` 同步；下面 10-02 条目里的数字是修前的。

### 慢状态记忆从"完整源"反演（记忆反演阶段 2）（2026-10-02）

`fit_residual_memory(ch, source=...)` 接 PA_DPD"完整源"npz（`load_complete_npz`）：
`step` 组离线辨识增益调制 τ，`burst` 组过静态模型后训练残差 `StateConditionedSpline`，
状态 α 取辨识值；缺组时报错并点名缺哪组，step 无显著调制时拒绝拟合。一键形式
`dpa_from_complete_source(path)`；无硬件时用 `synthetic_thermal_source`——vendored
自加热虚拟 DUT（新 vendor `pa/thermal.py`、`drift.py`、`reference_pa.py`，逐字节）
录出主 / burst / step 三组并写盘读回。报告新增 `taus_heat_s`、`state_alphas`、
`fast_only_nmse_db`（同一对数据上无状态的 SplineGMP）、`state_gain_db`，以及
`rank_deficiency` / `dead_columns`。

验收全部是测试（`tests/test_slow_memory.py`，不需要数据、不 skip）：

| 项 | 实测 | 门槛 |
|---|---|---|
| 离线 τ（真值 5 / 30 µs） | 5.13 / 29.59 µs | 误差 ≤ 10% |
| burst：状态残差 vs SplineGMP 残差 | −31.91 vs −23.33 dB（+8.6） | ≥ 6 dB |
| 预热平稳主采集：两者之差 | 0.12 dB | ≤ 1 dB |
| 缺 burst / step | 报错并点名 | — |
| 入链（DPA + 状态记忆，冷启动）对实测 burst | −32.0 dB（模型自身 −31.9） | 差 < 1 dB |

三个过程中被实测改掉的认识，详见 `cairn/measured-memory.md`：**平稳对照要求主采集预热
且够长**（冷启动 54 µs 的主采集是加热暂态，状态模型假性好 5.4 dB；PA_DPD 示例文件就是
这样录的，已在 PA_DPD 数据接口文档里写明）；**虚拟 DUT 自带 −34.9 dB 地板**（分块推进时
FIR 每 128 采样重启，块首三个采样出错；平稳残差 −34.0 正落在上面，所以阶段 2 的 NMSE
受 DUT 限制、8.6 dB 是下界——上游问题，vendored 副本未改）；**状态样条按结构秩亏**（单位
分解 + 共用 `q_scale`，180 系数秩亏 49），条件数改报张成空间上的值（1.6e4），满秩模型
上与旧值完全相同。τ 用错的代价也量了：×0.3～×3 增益不变，×10 太慢时反而差 12 dB。

另：更正阶段 0 的记录——padpd pin 44cbcb3 在 vendor 时是 PA_DPD
`claude/digital-polar-tx-dev-r0c338` 的头，该分支后来被删过；现在可从
`claude/lucid-einstein-58n326` 到达，仍不在 `main`。`vendor/__init__.py`、architecture §5、
CI 注释改为"分支名会变、SHA 不会"的写法。

### 快记忆从实测反演：残差模型进 `chain.memory`（记忆反演阶段 1）（2026-10-01）

`measured.py` 三个新函数：`static_prediction(ch, x)`（静态 LUT 模型的输出，
与 `static_nmse_db` 同一份代码）、`fit_residual_memory(ch, model_factory)`
（在"静态输出 → 实测输出"的残差对上拟 padpd `PAModel`，默认 GMP-510；时间顺序
前 80% 训后 20% 验，不打散；报告分开给静态 / 无记忆残差 / 完整残差三个验证集
NMSE、系数数、条件数）、`load_measured_dpa(name, with_memory=True)`（`ch["memory"]`
直接作 `PolarTX(memory=...)`，`ch["fs_scale"]` 是调用方必须填进
`fs_scale_fixed` 的实测满量程）。`chain.py` 只改了 `memory` 参数的 docstring。

两个口径决定，都在 `cairn/measured-memory.md`：**残差模型在链路 y 的尺度上拟**
（训练对除以 `chain_gain`，链路名义增益为 1，非线性项不是尺度不变的）；
**对齐只做整数延迟**（小数群延迟是线性记忆，重采样掉它会塞进一个 sinc 让模型去
抵消：合成 DUT 复合 −46.6 vs −52 dB）。后者让 160 MHz 静态 NMSE 从 −19.93 变成
−19.95，现有断言不动。

实测（OpenDPD，验证集，chain 尺度）：

| 器件 | 静态 LUT | +无记忆 5 阶 | +GMP-510 残差 | +SplineGMP 残差 | PA_DPD 直拟 / 发表 |
|---|---|---|---|---|---|
| DPA_160MHz | −19.95 | −19.97 | **−37.5** | −37.7 | −38.7 / −39.2 |
| DPA_200MHz | −20.54 | −20.56 | **−33.3** | — | −33.8 / −33.7 |

无记忆残差只买 0.02 dB：**"19 dB 就是器件记忆"这句话成立**，静态模型没漏掉任何
静态形状。入链（WiFi-160、峰值放到实测满量程、同采样率）：极坐标 DPD 在静态器件上
−32.0 → −49.9，记忆进链后 −19.75 → −19.94（0.2 dB）；整链 ILA（GMP-510 结构）
−19.75 → −36.5（16.7 dB；默认 ILA 结构只有 13 dB；ACLR 反而 −38 → −34，ILA
在这里拿频谱换 EVM，如实记）。模型 npz 往返后入链输出逐位相同。

与方案的两处出入：SplineGMP 条件数只比 GMP 低 1.4 个量级（2.1e5 vs 8.8e3），
不是 2–3 个——残差输入已是压缩包络，多项式基没那么共线，测试按实测卡 ≥ 1 个量级；
合成 DUT 的复合 −52 dB 要靠整数对齐，静态提取本身在纯静态器件上的地板是 −35 dB
（顶部稀疏箱钳位，与箱数无关），阶段 1 没动它。ROADMAP B2 改写为"快记忆已反演，
慢状态待完整源容器"。

### padpd 子树重新 vendor 到 44cbcb3（记忆反演阶段 0）（2026-10-01）

`vendor/padpd/` 整体从 `44f9ee99` 推进到上游主干 `44cbcb3`。推进前先把三个
`pa/*.py` 与钉定 blob 逐字节对照：**零差异**，所谓 42/15/20 行差异全是上游前进，
本地没改过，所以直接重拷，不走 manifest 也不需要回游。上游带来的能力：
`lstsq_fit` 的加权与结构惩罚（keyword-only，默认不变）、`basis_cond`、MP 的
`gain_curve`、ILA 持久化恢复工厂、PSD 有限地板。新 vendor 四个文件——
`pa/spline.py`、`pa/spline_state.py`（B 样条 MP/GMP 与慢状态调度）、
`gain_modulation.py`（阶跃探针 τ 辨识）、`data/complete.py`（完整源容器）——
以及抽取版 `pa/presets.py`（只取 `gmp_opendpd_510` / `mp_opendpd_500`）；
`pa/__init__.py` 的 `load_model` 注册表扩到全部 vendored 模型类。

验证按 dump-比对协议：ILA 链、OpenDPD 静态提取、PSD/CFR/对齐输出的数字与哈希
在重拷前后**逐字节相同**。`tools/vendor_check.py` 新增 `pin_frozen`：pllsim 两条
故意停留的 pin 报 *frozen* 而非 *stale*，`--strict` 从"永远红"变成可用的门。
加跨库往返测试：PA_DPD 侧写的 GMP npz 由 vendored `load_model` 读回逐位同输出。

### Outphasing 两路分支共用一个 LO（ROADMAP B7 收口）（2026-09-30）

阶段 3 记下的缺口：`OutphasingTX` 每路分支各抽一份 LO 相噪，真机两路 DTC 挂在
同一个 PLL 上。修法没碰 `chain.py`：`DTCPMConfig` 加 `lo_pn_seed`（None = LO 相噪
跟随运行 seed、逐位不变；整数 = LO 样本走自己的流 `default_rng([seed, 1])`，
与抖动流分离），`OutphasingTX.run` 每次运行浅拷贝分支链，把 `lo_pn_seed` 钉成
本次 seed——两路分支 LO 样本相同、DTC 抖动与 dither 仍各自独立；无 LO 模型的
调制器（Ideal / ADPLL）不受影响，`shared_lo` 字段与 `info["shared_lo"]` 报告是否生效。

**更正阶段 1 和阶段 3 的判断**：阶段 1 把 outphasing 比极坐标差 3 dB 归因于
"两分支满功率、相噪不随包络回退且两路独立不相消"；阶段 3 估计其中约 3 dB 来自
独立 LO。实测是**整个差距都来自独立 LO**：共用 LO 后 8 符号 burst 上 outphasing
−39.84 dB vs 极坐标 −40.00 dB（地板口径差 0.4 dB），4 符号上 −0.3 dB，与选型器
共模 LO 预算 0.44 dB 一致；独立 LO 时地板差 5.1 / 4.0 dB。物理上说得通：这条链
的 EVM 地板由 LO 相噪主导（−49 dB 项），DTC 量化/抖动地板（−67 / −55）即使各
多付 5.5 dB 也不露头。ACLR 随之 −49 → −53 dBc，分支相位 1 dB 容忍度 0.74° → 0.51°
（自身地板更低，同一失配更显眼）。ex19 / ex20 / README 表同步。

### 选型器四候选 + 三架构同台表（阶段 3：同台对比）（2026-09-30）

`selector.py` 从两候选（ADPLL / DTC）扩到四候选：`_score_outphasing`——DTC 地板
逐项加 10log10(PAPR/2) dB（两路分支恒满幅，独立噪声按功率比放大；共模 LO 不加，
`outphasing_shared_lo=False` 时也加），再加分支相位失配闭式项
`20log10 δ + 10log10((PAPR−1)/4) + quad_inband_db`（带内占比 −7.5 dB 是在
WiFi 160 MHz 波形上按 `phase_mismatch_evm_budget_db` 实测的常数，测试对照 1°/2°
差 < 0.1 dB）；`_score_rfdac`——两轴量化 2Δ²/12 摊到过采样率上（6 bit 链路实测
−41.5 vs 闭式 −41.1）、LO 抖动、镜像 −IRR。每个候选新增 `eta_avg`：各自效率律
（SCPA / Chireix / iq_cells 相位平均 4a/π）在截断瑞利包络分布上积分，与链路
实测差 < 0.01（0.428/0.402/0.270 vs 0.428/0.400/0.280）。

**排序规则（本阶段决定）**：不可行垫底 → 达标者优先 → 达标者中效率最高 →
EVM 最低；`Requirement.eta_avg_min` 把效率变硬门槛。理由：达标之后的 EVM
裕度不值钱，效率值钱。验收：BLE 仍选 ADPLL；320 MHz 4096-QAM 不选 outphasing
（比 DTC 差 7.3 dB 且效率更低）；`run_selector_report` 三个前端同步拿到四行
和效率、交叉图四条曲线，`appbridge.py` 未动。

阶段 3 的对照测试揪出两个建模缺口：**RF-DAC 链没有 LO 相噪**——阶段 2 的
`RFDAC` 只有 50 fs 抖动，同台表里 −42.4 dB 比选型器乐观 15 dB。已补
`RFDACConfig.lo_pn / lo_loop_bw`（与 `DTCPMConfig` 同字段同生成器），
`wifi_rfdac` 带上同一计划的 LO；同台表 RF-DAC 改为 **−40.0 dB**，与极坐标
相同——两者都被同一个 LO 限住。**outphasing 链两路 LO 相噪独立抽**（真机共模），
链路里 ~3 dB 是它造成的；修它要碰主链，记入 ROADMAP B7，选型器默认按共模打分。

`ex20` 表新增"最敏感旋钮的 1 dB 容忍度"列（4 符号 burst 二分）：极坐标 skew
0.03 ns、outphasing 分支相位 0.74°、RF-DAC I/Q 相位 0.62°。`ex16` 决策表与
交叉图同步四候选。

### 笛卡尔（RF-DAC）发射机拓扑（阶段 2：第三种架构）（2026-09-30）

第三种发射机拓扑：数字 I/Q 发射机。`rfdac.py` 的 `RFDAC` 是 I/Q 两组电流单元
阵列（符号-幅度码，I 阵列用 `seed`、Q 阵列用 `seed+1`，单元失配**复用**
`dpa/mismatch.py` 的 `code_amplitude_table`），带笛卡尔架构特有的损伤：I/Q
增益/相位失衡（镜像，`iq_image_rejection_db` 给精确 IRR）、LO 泄漏（DC 项）、
时钟抖动（DTC 口径 2π·fout·σ_τ，受 `noise` 门控）；效率律 `("iq_cells", η_peak)`：
负载拿 I²+Q²，阵列付 |I|+|Q|。`cartesian.py` 的 `CartesianTX(cfg, rfdac)` 吃同一个
`ChainConfig`，但只读 `cfr_papr_db`；其余十个包络/相位路径字段被设成非默认值时
**告警**（`UserWarning` 点名字段）而不是静默无效——这是本仓反复踩的"旋钮看着接了
其实没接"的反面。`CartesianResult` 自带同名指标方法（没有极坐标运行可借），
`wifi_rfdac` 预设带 `.tx` 别名进注册表 "WiFi 160 MHz (RF-DAC)"。
`chain.py`、`ChainConfig`、`PolarResult` 仍一行未改。

五条验收全部是测试（`tests/test_rfdac.py`、`tests/test_cartesian_chain.py`）：
无失配 14 bit 下 EVM 与极坐标理想链**相差 0.001 dB**（6 bit 差 3 dB、16 bit 无变化，
证明地板是 CFR 的）；0.1 dB/1° 失衡的单音镜像与解析 IRR **精确一致**（39.61 dB，
与教科书 4/(g²+φ²) 差 0.01 dB），调制链上 EVM 退化贴着 −IRR；同 `(n_bits, n_thermo,
sigma_cell, gradient, seed)` 下 I 阵列的 INL/DNL 向量与 `DPA.inl_dnl()` **逐元素相等**，
失配误差功率随 σ_cell **20 dB/十倍**（6+4 分段 10 bit 在 1% 时低于 CFR 地板 30 dB，
所以不动 EVM——断言的是误差本身）；6 dB 回退 RF-DAC 轴上 42.5% < SCPA 50.9%，
同一 burst 平均 28.3% < 42.8%；`env_skew_s ≠ 0` 触发告警且输出**逐位相同**。

`ex20_three_topologies.py` 三架构同台（真实预设，加噪）：极坐标 −40.0 dB / −58 dBc /
42.8%；outphasing −37.1 / −49 / 40.0%；RF-DAC **−42.4 / −60 / 28.0%**。RF-DAC 线性
最好、效率最差，正是这三种拓扑的教科书取舍。已知取舍：效率律不含单元充放电项
（乐观的 RF-DAC 律）；`backoff_db` 以轴上满码为基准，对角峰可高出 √2。

### Outphasing 发射机拓扑（阶段 1：验证抽象）（2026-09-30）

第二种发射机拓扑，与极坐标链**同波形、同 CFR、同相位调制器、同 DPA 模型、
同指标**对比。不加第二个架构开关：照 `fir.py` 的先例，`outphasing.py` 的
`OutphasingTX` 是包住 `PolarTX` 的兄弟类，把信号分解成两路恒包络分支
（φ±θ，θ = arccos(A/A_max)），各跑一次同一条链（DPA 满码），在
`dpa/combiner.py` 新增的 `OutphasingCombiner`（isolated / Chireix）里合路；
`OutphasingResult` 借 `_as_polar()` 复用 `PolarResult` 全部指标；
`wifi_outphasing` 预设带 `.tx` 别名进注册表 "WiFi 160 MHz (outphasing)"。
`chain.py`、`ChainConfig`、`PolarResult` 一行未改。

五条验收全部是测试（`tests/test_outphasing.py`，实测值写在断言旁）：
理想链下 EVM 与极坐标理想链**相差 0.000 dB**（分解恒等式 s1+s2=x 逐位成立）；
分支相位失配 1° 的 EVM 退化与闭式预算差 **0.35 dB**、随角度单调；
isolated 平均效率 = η_pa·E[cos²θ]（相对误差 1e-9 内）、Chireix 高于 isolated
（43.9% vs 10.9%）；报告 θ 分布，θ>80° 占比 **21%**（去掉 CFR 更高）；
`env_skew_s` 对 outphasing 输出**逐位无影响**，而同一旋钮让极坐标退化 20 dB。

`ex19_outphasing_vs_polar.py` 的同台表（真实 DTC 11 bit + Rapp DPA，加噪）：
极坐标 EVM −40.0 / ACLR −58 / 效率 42.8%；outphasing −37.1 / −49 / Chireix 40.0%、
isolated 10.0%。EVM 差 3 dB 的物理原因：两路分支始终满功率，相位噪声不随包络
回退，且两路独立不相消。已知取舍：Chireix 的负载调制只进效率律，信号路径与
isolated 相同（有限 PA 输出阻抗带来的幅相失真留待后定）。

### 静态检查闸门 + 文档锚定 + 拆报告层（2026-09-12）

一次工程体检之后的三批整改。体检本身的结论是**主干是健康的**——277 项测试
0 失败、自身代码语句覆盖率 92.8%（vendor 57.3%）、vendor 0 漂移、bandit 无
中高危——短板全在工程外围，所以这一轮动的也全是外围。

**加了两个闸门，它们立刻抓到东西。** 仓库此前没有任何静态检查配置。ruff
（CI `lint` job，版本钉死）抓出 3 处真的引用丢失：一处 `paths = emit_dpd_rtl(...)`
的返回值从来没被读过、一处重写后遗留的 `prev = -np.inf`、两个导入了却没用的
preset。mypy 抓出的 9 个非 vendor 错里 6 个是同一个根因——`Waveform.ofdm_ref`
和 `FIRTxPreset.fir_tx` 用 `object` 当"其实是某个具体类"的占位，于是**穿过这两个
字段的一切**也不可检查。改成 `if TYPE_CHECKING:` 导入真实类型后，顺出两个潜在
真问题：vendored config 允许 `seed=None`，而 `cfg.seed + 777` 会让带 pilot 或
preamble 的波形死在算术里；蒙卡穿过抽象 `PhaseModulator` 取 `.cfg`，而
`ADPLLTwoPoint` 根本没有这个属性（在 `.pll.cfg`）。两处都改成明确窄化 + 抛带话
的异常。范围取舍（vendor 在两个工具里待遇相反、哪些风格码不管）见
`CONTRIBUTING.md` §8.1。

**`docs/architecture.md` 补到文件级并被测试卡死。** `cal/`、`metrics/`、`guiqt/`
之前只有目录级的一行概括，14 个模块的文件名在这份"模块地图"里一个都查不到。
新增 `tests/test_docs_consistency.py` 卡两个方向（模块没进地图 / 地图写了不存在
的文件），顺带把 README 的 "230+ 项测试" 换成可核对的测试函数数——它按 AST 数
函数而不数 pytest 实收，因为实收数取决于装了哪些可选依赖，那是机器的属性。
四个检查都做了变异验证。

**拆了 `run_chain_report`**：168 行、圈复杂度 D(29) → A(3)，计算与绘图分离，
星座图的点由指标阶段算出，图阶段只负责画——图上画的和旁边印的 EVM 不可能来自
不同的均衡口径。验证不靠"套件还绿"（套件里没有任何测试会因为图变了而失败）：
16 个 preset ＋ 3 个带损伤配置的指标全量键值、每个 axes 的范围、每个 artist 的
数据哈希，拆前拆后逐值比对**完全一致**。协议记在
`cairn/static-gates-and-refactor.md`。

### vendored pllsim 推进到上游 `931cfaf`，C3 了结（2026-09-13）

起因是 ROADMAP C3："`np.trapezoid` 的兼容别名应当推回上游 `pll_simulator`"。
**去查证时发现前提已不成立**——上游早在 `1b0f308` 自己修了，而且修得更稳：
两侧都走 `vars(np)`，不像本仓当时的 `getattr(...) or np.trapz` 会让
`np.trapz` 成为一次静态属性读取（numpy 2 里该属性不存在）。上游还配了真的
numpy 下限 job。扫过上游 `src/` 无同类残留。所以**没有开 issue，也没有改上游
任何一行**。

C3 的后半句"这里恢复 verbatim"则顺势做掉了：`pllsim` 子树 39 个文件推进到
`931cfaf`（八个月演进，+2684/−516，19 个文件有实质变化），并补入上游新依赖的
`core/jit.py` 与 `core/boundaries.py`。`jitter.py` 的本地补丁随之删除，
manifest 从 3 条降到 2 条。

**行为完全没变，这是量出来的**：16 个 preset ＋ 3 个带损伤配置的全部指标、
每个 axes 范围、每个 artist 的数据哈希，升级前后逐值比对 19/19 一致；
272 passed / 11 skipped 不变；18 个 example 全过。

`arch/adpll.py` 与 `arch/frac.py` **没有**跟进，原因是结构性的：上游把逐周期
循环搬进了 jit kernel（numba 与纯 Python 两条路径要求逐位一致，per-cycle 路径
禁用 numpy 数组操作），而本仓的扩展每周期回调一个 Python 对象做在线两点增益
校准，装不进去。见 ROADMAP C5。

由此 pin 变成混合的，带出一个真陷阱并已堵上：sibling checkout 若是浅的，
校验器解析不到另一个 commit，会把这两个文件**跳过**——恰好是唯一两个有本地
改动的文件，而跳过原本不算失败。现在 CI 用 `fetch-depth: 0`，并给
`tools/vendor_check.py` 加了 `--fail-on-skip`（跳过即红，但仍容忍 stale pin）。
开关做了变异验证：sibling 不可达时加开关退出 1、不加仍退出 0。

### 打包元数据：classifiers / urls / py.typed（2026-09-12）

分发层此前只有名字、版本和依赖：**0 个 classifier、没有 urls、没有 `py.typed`**。
补上 11 个 classifier（逐个对着官方 trove 列表核过）、仓库/CHANGELOG/架构文档三个
`[project.urls]`、keywords，以及 PEP 561 的 `py.typed`——实测 wheel 里确实带上了
`polartx/py.typed`。

**没加 `License :: OSI Approved :: MIT License` 分类器**是有意的：PEP 639 已经
弃用 license 分类器，改用 SPDX 字符串，而字符串写法要 setuptools ≥ 77，本仓
build-system 的下限是 68（Android wheel 构建那边就是这个量级）。license 表里
已经写着 MIT，wheel 的 `License: MIT` 也正常出来了。

两处会互相说谎的地方由 `tests/test_packaging.py` 卡住：`pyproject.toml` 的版本
与 `polartx.__version__` 必须一致；`py.typed` 的标记文件和 `package-data` 条目
必须同时在——**少任何一半都是静默空操作**，装到别人机器上注解就消失了。
三个检查都做了变异验证。

版本号仍是 `0.1.0`，发布流程（tag / release / PyPI）仍未接，见 ROADMAP C1。

### Android APK：Chaquopy + WebView（2026-08-25）

第四个前端。`android/` 用 Chaquopy 把真的 CPython + numpy/scipy/matplotlib
装进 APK，UI 是 WebView，计算全在本地，**零权限**；所有逻辑经
`src/polartx/appbridge.py` 的**单函数** JSON 桥落到既有的 `guiutil`，所以手机
是同一批数字的第三个渲染器，不是第四份实现。

- 可行性闸门定在 **Python 3.10**（Chaquopy 仓库里有 scipy wheel 的最新版本），
  依据是姊妹库 `pll_simulator` 同样三个二进制依赖的 14 次实测构建。本仓代理封了
  `chaquo.com`，Gradle 构建只能在 CI 上跑。
- **编译版**：42/101 模块 Cython 编译成 `.so`。编译集不是选的是**证明**的——
  干净 venv 装 wheel、确认磁盘上没有 `.py` 可回退、跑全量：242 passed。
  顺带测掉一个真风险：`presets` 靠 `inspect.signature` 分派，Cython 化后仍可用。
- **保护边界带对照组实测**，而且第一次对照就失败（搜索串写错，当时那批阴性
  结果毫无意义）；改对后：编译模块的散文全无，**字面常量全在**（`2e6`/`50e-9`/
  `0.15` 各精确命中一次）。所以只说"把读算法的成本从解压即读抬到反汇编"。
- CI 一次出两个 APK，并用 `inspect_apk.py` 证明它们**确实不同**——两次构建共用
  工作区，真实失败模式是第二次复用第一次的 pip 输出而日志只字不提。这个门禁
  被弄坏过一次确认会红（五个方向）。
- 过程中工作区被容器回收静默退回旧提交，从 origin 恢复；重装环境后 Qt 的 GL 库
  缺失让 `test_gui_qt` 从 skip 变 ERROR，补库后**真的跑起来**：264 passed /
  10 skipped（此前 238）。
- **未做**：真机侧载。CI 绿不等于真机 import 成功。

### 文档补全（2026-08-15）

- 新增 `CONTRIBUTING.md`：把测试套件**已经在强制执行**的约定写下来——
  断言物理量而非快照、对标断言两侧、vendor 改编副本政策、"每个
  `bench_*` 必须能从 GUI 到达"、两个前端同步、EVM/mask 口径声明。每条
  都指名对应的测试或 CI job。
- 新增 `docs/architecture.md`：模块地图、三个数据流对象、两个会咬人的
  实现点（ADPLL 双引擎适用域、EVM 均衡口径）、"加东西改哪里"表。
- 新增 `LICENSE`（MIT，与 `pyproject.toml` 早已声明的一致）并说明
  vendored 代码沿用上游条款。
- 新增 `CLAUDE.md`：仓库级 agent 指引。
- docstring 缺失 87 → 24；剩下的是 GUI 内部件与父函数已解释的闭包。
- README 加文档索引；包结构树刷新（此前仍是 M1 版本）；测试数改成下界。

### 评审补强（2026-08-10）

四项此前挂起的审计项一次做完：

- **event 引擎适用域**：发现并固化——逐参考周期相位推进必须 ≪1 UI
  （BLE 0.8%、EDR 4.2% 可用，LTE 29% 不可用）。越界发 `RuntimeWarning`
  并在诊断给 `ui_per_ref_cycle_p99`。
  过程中提出并**自行证伪**了一个假说：LTE event 模式的偏差不是两点通路
  差一拍造成的（两个方向移位都更糟）。
- **SEM 框架重建**（`metrics/sem.py`）：限值按 mask 声明的 **RBW 积分**
  而非逐 FFT bin 比较，裁决不再随 `nfft` 漂移；**分开报告带内/带外裕量**
  ——带内相切把总裕量恒钉在 0.00 dB，`oob_margin_db` 才是随设计变化的
  数。`MaskSpec.source` 使"工程模板 vs 认证条款"机器可读。
- **vendored 行为测试**（`test_vendor_behaviour.py`，26 项）。写的过程中
  我自己的三个假设被证明是错的（不是 vendor 的 bug）：
  `quantize_symmetric` 用 2 的幂步长、顶码是钳位的、CCDF 范围受实际
  PAPR 约束——按真实契约改的是测试。
- **指标不再静默返回 NaN**：`metrics/dpsk.py` 在 burst 短于两端裁剪时抛
  异常。静默 NaN 会一路传到报告和 GUI 里显示成 "nan%"，没有任何线索。

### 全工程审计（2026-08-10）

六处修复：弱断言加强、硬编码计数改成自维护不变量
（`len(PRESETS) == 14` 和 GUI `== 3` 页曾各挡住过一次合法改动）、
Streamlit 指标表 pyarrow 混类型 traceback、examples 纳入 CI 全量运行。

### 管理层汇报材料（2026-08-04）

`slides/`：8 页中文 PPTX（`build_deck.js` 可重建）。沙箱里
LibreOffice 不可用，改用几何审计脚本 `qa_geometry.py` 检查溢出——并先用
一个故意溢出的盒子验证了检测器本身。

### EVM 口径与 AM/PM skew（2026-08-03）

一串互相咬合的问题，按提问顺序：

- **CPE 被处理掉了吗**——两种口径都不去除，但实测这些预设 CPE 仅
  0.01–0.6°（LO 锁相后相噪被高通整形到符号率以上）。报告直接给出
  `CPE rms [deg]`。
- **skew 恶化得那么快，和 CPE 有关吗**——无关。skew 是
  `y = x·[a(t−τ)/a(t)]`，数据相关、宽带，产生的是 ICI 不是 CPE。
  报告在 scalar/per-tone 差值 >1 dB 时自动补一行 per-tone EVM。
- **频谱仪会不会补偿掉**——不会。功率域测量没有均衡器，skew 的频谱再生
  **完全暴露**且比 EVM 更早报警：WiFi 160 MHz 0.2 ns 时 per-tone EVM
  还有 −34.4 dB，mask 已经 FAIL、ACLR 从 −58 掉到 −37.3 dB。
- **窄带里是不是完全没考虑**——是漏了。skew 是**包络路径**效应，随包络
  变化而非架构而定，所以给 `ble_adpll` / `lte20_adpll` 也补上了
  `env_skew_s`：LTE 1 ns 即失配（比 160 MHz 的 0.2 ns 宽容约 8 倍，与带宽
  成比例），恒包络 BLE 免疫。

### 星座图审计（2026-07-25）

- RFIC'26 对标星座散掉：两个原因叠加——均衡口径不匹配（双抽头链要
  per-tone）+ CFR 过猛（8 dB 把 4096-QAM 削成 EVM 地板，改 9 dB 落到
  −40.6 dB vs 论文 −40.7 dB）。
- 逐个预设审计后发现一个真 bug：**SC-FDMA 画图错误**——DFT 预编码后的
  频域符号根本不存在 QAM 星座，必须先反 DFT。另加 ≥1024-QAM 中心放大与
  星座判据。

### GUI 追平（2026-07-25）

库先行、GUI 落后：三页新功能（FIR+Doherty / 架构选择器 / RTL 导出）在两个
前端都补齐，RFIC'26 对标进注册表。加了"每个 `bench_*` 都能从 GUI 到达"的
不变量测试防止再犯。web GUI 用 `AppTest` 做了真实验证（此前只是"看起来
接上了"），顺手修掉 Arrow 序列化的坑。

---

## 里程碑 / Milestones

### 图标与打包（2026-07-24 ~ 07-25）

项目图标 → docs favicon + README 角标 + 四个 Windows onefile exe 的图标。

### 五项评审建议（2026-07-24）

- **CI 首次真跑**（此前只是文件存在）
- **vendor 漂移检查**（`tools/vendor_check.py` + `vendor-drift` job）：
  逐文件分类 verbatim/adapted/extended/extracted，只对被批准的本地改动钉
  哈希。首次上 CI 39 个文件报 "pinned commit not found"——把姊妹仓 checkout
  钉到确切 SHA，并让检查器在 pin 不可达时 **skip** 而不是误报 DRIFT。
- **架构选择器**（`selector.py`）：第一版模型给 BLE/LTE 推荐 DTC（反了），
  在"共用综合器"基础上重建 + 补 DTC 特有噪底才对。
- **更全 RTL/AMS 导出**：温度计译码器（127 段的金向量温度计字需
  2^127−1，溢出 int64，改用 Python 大整数 + 十六进制金向量）、CFR 削波级、
  DTC 相位累加器、DPA Verilog-AMS `wreal` RNM 模型。
- **多核 / Doherty 合路**（`dpa/combiner.py`）：效率由负载调制物理导出而非
  拟合；WiFi 80 MHz 1024-QAM 平均效率 43%→58% @ 同 EVM。

### F1–F4 波形保真（2026-07-24）

SC-FDMA/DFT-s-OFDM（LTE 上行默认，PAPR 低 1.7 dB → 平均效率 35.9→41.4%）、
BLE 认证口径（Δf2max 符号内最大值、调制指数容差、漂移）、EDGE 数值提取的
线性化 GMSK C0 脉冲、导频 + CPE 跟踪 + 前导信道估计的接收机式 EVM。
**信道编码刻意排除**。

### 文献对标（2026-07-24）

Staszewski JSSC'05 EDGE → Madoglio ISSCC'14 LTE-20 → Ben Bassat JSSC'20
WiFi 6 → Degani RFIC'24 WiFi 7 → Borokhovich RFIC'26 FIR+Doherty MLO。
每个都断言两侧，落在发表的量级区间内。

### T1–T3 评审补强轮（2026-07-24）

CI workflow + Windows exe 打包；DPA 效率模型（polar 的核心卖点定量化）；
供电推压 AM→PM（静态 LUT 与 GMP-ILA **均无法**修复，测试固化）；
response↔event PSD 级回归；DTC dither RTL 三方逐位一致；并行 Monte Carlo；
配置 JSON 序列化；EDR 整包；功率 ramp（max-hold 瞬态 ACP——Welch 平均看不见
keying 瞬态，这本身是个教训）。

### M4–M6（2026-07-24）

- **M4**：ACP 搜索 skew 校准（只用带外功率观测）、整链 ILA-GMP 记忆 DPD
  （EVM −19.8→−68.8 dB；**关键发现**：满量程必须固定，逐次归一化会让"PA"
  非静态、收益封顶在 ~4 dB）、Monte Carlo 良率、Streamlit GUI、RTL 导出。
  另一条诚实结论入测试：固定斜率上限下 smoothstep 因窗口加宽 1.5× 反而
  **输给**线性插值。
- **M5**：OpenDPD 实测数据通路 → 测量定标 DPA；`docs/index.html` 图文设计
  指南（13 节，中英双语）。
- **M6**：PySide6 原生桌面 GUI（`polartx-gui`）。

### M2–M3（2026-07-24）

- **M2**：LTE 20 MHz 全链路、polar DPD（EVM −37.2→−53.3 dB）、离线两点增益
  估计、直通 DAC 范围模型 + 矢量 hole punching、RX 频段噪声预算。
  π 跳变实验的结论：粗 mask 仍 PASS 而 ACP 恶化 ~20 dB——**能骗人的是
  EVM，说实话的是 ACP**。
- **M3**：5G NR FR1/FR2、DTC 增益/INL LUT 校准（INL 杂散 −47→−92 dBc）、
  两点增益在线 sign-sign LMS、DPA 交织镜像、post-DPA 记忆效应。

### Step 0–3：首期（2026-07-24）

脚手架 + vendor 移植（`pll_simulator@d7be4712`、`PA_DPD@44f9ee99`）→
窄带 BLE GFSK + ADPLL 两点链路 → 宽带 WiFi OFDM + 开环 DTC 链路 → README。

`bt_edr_adpll` 的 `mode` 参数在此期间改名为 `dpsk`：它与 response/event
引擎选择的 `mode=` 撞了。
