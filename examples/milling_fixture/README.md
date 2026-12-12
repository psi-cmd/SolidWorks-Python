# 第十五届国赛机械类产品信息建模 A 卷

| 题目 | 交付文件 | 可修改源码与记录 |
| --- | --- | --- |
| 一 · 支架铣削夹具 | [JJ.stp](fixture/JJ.stp)、[ZPTZ.dwg](fixture/ZPTZ.dwg)、[装配图 PDF](fixture/ZPTZ.pdf)、[1–29 号单件](fixture/) | [原生装配](fixture/JJ.SLDASM)、[原生图纸](fixture/ZPTZ.SLDDRW)、[零件](jig.py)、[原生特征](fixture.py)、[批量装配](deliver.py)、[制图](sheet.py)、[回读验证](verify.py) |
| 二 · 互补立体 | [12.stp](complement/12.stp)、[A](complement/1.stp)、[B](complement/2.stp) | [构造与约束求解](complement/build.py)、[验证数据](complement/verification.json) |
| 三 · 球形鲁班锁 | [Nu.stp](puzzle/Nu.stp)、[六件单体](puzzle/) | [构造与拼装](puzzle/puzzle.py)、[验证数据](puzzle/validation.json) |
| 四 · 问答与测量 | 本页下方四问 | [夹具回读与拆卸检查](fixture/verification.json)、[运行耗时](STATUS.md) |

## 第四题答案

1. 按题图坐标，定位销沿 Y 轴。主孔与定位销的径向配合间隙会引起 **X、Z 方向**的定位误差。支承板对 A 面定位，A 面到主孔轴线的尺寸偏差还会引起绕 Y 轴的角度偏差。销肩与自位支承承担端面定位，Y 向位置取决于端面位置和支承接触状态。
2. 先卸载并托住辅助支承 7。按 **26 → 25 →（12、10、11 一同退出）→ 9** 拆卸。抽出圆柱销 26，取下把手 25，旋出螺塞 12，连同调节螺杆 10、开槽挡圈 11 一起从把手侧退出。最后从同侧抽出楔形调节圆柱 9。可从堵头 5 的 M4 孔辅助顶出。按当前模型逐步对四段运动包络与留在原位的零件求交，各步交叠体积均为零。
3. **X = 127.53 mm，B 体积 = 880007.29 mm³**。由三视图，X = 72 + (110 − 20 − 40) / tan(42°)。用未舍入的 X 计算长方体体积 1290609.93250 mm³，减去 A 的 410602.64204 mm³ 得 B 的体积。
4. **刚性 A、B 无法从分离状态拼合。** 在目标位置，两体恰好填满长方体，体积交叠、空缺及越界均为零。按 70 条接触顶点的法向约束求解，三个平移与三个转动分量的最大绝对值均为零。两件相互锁止，无法从该位置开始刚性分离，逆向也就无法装入。

## 夹具坐标、装配和验收

脚本以底座底面中心为原点，+Z 向上，+X 沿销轴指向压板。题图的 X、Y、Z 分别对应模型的 −Y、+X、+Z。定位销轴线位于模型 Y = 27.5、Z = 120 mm。支架 B 面高 146 mm。主孔与销按 Ø35 H8/g6 表达，底座与销按 Ø18 H7/r6 表达，实体采用基本尺寸。

- 明细表有 29 种、32 件，含支架 20。件 27、28、29 各装两件。件 12、19 的单件图各写两件，按总明细表各装一件。
- 件 2、3 由 Host SolidWorks Python 创建原生特征，其余 27 种由 CadQuery 建模并导入 SolidWorks 为单实体。原生文件 10–29 使用 `010.SLDPRT` 至 `029.SLDPRT`，防止与其他打开的装配同名。所有单件 STEP 均按题号命名。移动原生装配时请整体保留 `fixture` 目录。
- 整机固定在夹紧位置。SolidWorks 重建时核对全部引用、位姿和固定状态。导出后按质心匹配 32 个实体，496 对中筛出 76 对精算，交叠体积均未超过 0.0001 mm³。定位、支承、夹紧及传动链的 14 处最小间隙均为零。检测值见 [验证记录](fixture/verification.json)。
- 装配图采用 A1 横向图幅。投影视图及 A–A、B–B、C–C 剖视图比例均为 1∶1，轴测图为 1∶2。B–B 剖切面偏离调节螺杆轴线 4.5 mm，以显示挡圈。图中有明细表、29 个序号、7 项尺寸和装配技术要求。详见 [视图与尺寸](fixture/sheet.json)。

## 建模假设和精度范围

- 件 10 的外螺纹标为 M12，件 12 内孔标为 M8。为装入该螺杆，件 12 内孔采用 Ø12 名义包络。螺纹和紧固件细部采用简化画法。
- 底座和支架的部分铸造圆角、支架筋板及局部缺口、自位支承和杠杆轮廓采用近似结构。螺钉轴位置按联动接触反推为模型 (25, −25.5) mm。件 7 的 Ø11 轴段起点取 Z = 115 mm，以配合挡盖。
- 弹簧 16、18 按装入长度 20、10 mm，钢丝直径 1.2 mm，外径取 13.44 mm，为 Ø11 支杆留间隙。端圈简化。已验范围为夹紧位静态几何和上列拆卸包络，整机联动、弹簧受力和加工动态仍待验证。
- 鲁班锁 STEP 含 6 个实体，外形 80 × 80 × 80 mm，中心 18 mm 立方体填满，15 对交集体积全为零。验证范围为终态几何，逐件装入路径待验证。

## 修改与复现

在仓库版 Host SolidWorks Python 环境中，需修改件 2、3 时先运行以下代码。`numbers` 可仅传要修改的件号。

```python
from pathlib import Path
here = Path(r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\milling_fixture")
scope = dict(globals(), HERE=here)
exec(compile((here/'fixture.py').read_text('utf8'), 'fixture.py', 'exec'), scope)
scope['build'](here, numbers=(2, 3))
```

在本目录用安装 CadQuery、NumPy 和 SciPy 的 Python 执行 `python jig.py` 建立整套零件及位姿表。局部修改时可执行 `python jig.py 4 7`，仅重建所列件，并复用未受影响的候选对求交结果。修改共用参数时列出全部受影响的件号。第二、三题可各自执行 `python complement/build.py`、`python puzzle/puzzle.py`。

在 Host 的 SolidWorks Python 环境中运行以下批处理。导入阶段按 STEP 与原生件修改时间跳过已完成件，装配阶段用 `AddComponents3` 一次插入全部实例。只改工程图时可只调用 `drawing()`。

```python
from pathlib import Path
here = Path(r"C:\Users\longbang-cmd\projects\SolidWorks-Python\examples\milling_fixture")
scope = dict(globals(), HERE=here)
for name in ('deliver.py', 'sheet.py'):
    exec(compile((here/name).read_text('utf8'), name, 'exec'), scope)
scope['batch']()
scope['drawing']()
```

整机重新导出后执行 `python verify.py`，回读 `JJ.stp` 并更新 `fixture/verification.json`。若调整了调节机构尺寸，需同步调整 `check_extraction` 中的运动包络。
