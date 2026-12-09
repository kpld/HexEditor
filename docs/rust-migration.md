# HexFileModel 的 C++ → Rust 迁移记录

> 时间：2026-12-09。范围：把 HexEditor 的文件模型层 `HexFileModel` 迁移到 Rust，
> 通过 C ABI 桥接回 C++ 应用，UI 层（SOUI）保持不变。
> 关键提交：`56ea85b`（hexcore 入库 + 接入）、`b176133`（原版两个 bug 的修复）、
> `b935e31` / `9038863` / `2256d38`（Windows CI 开关与两处构建修复）。

---

## 1. 为什么这样切分

HexEditor 的代码分两层：

- **逻辑层**：`HexFileModel`（文件模型）+ `HexSearch`（检索）。纯数据逻辑，不碰 UI。
- **UI 层**：HexView、MainFrame、检查器、查找窗、主题、多语言——全部长在 SOUI 框架上
  （控件树、XML 布局、SMenuEx、IRenderTarget）。

Rust 生态里没有 SOUI，UI 层不存在"翻译"的可能，只能换框架重写——那是另一个项目，
不是迁移。因此本次迁移只动逻辑层，且采用业界大迁移的标准形状：

1. 逻辑核心用 Rust 重写成库；
2. 包一层 C ABI；
3. C++ 侧写一个外观不变的包装类转发调用，上层代码零改动；
4. 用 CMake 开关控制用哪个内核，默认仍用 C++ 原版，随时可切回对比。

`HexSearch` 本次未移植：它通过模型的 `Read`/`At` 读数据，天然就跑在新内核之上。

## 2. 原版 HexFileModel 的结构

模型为"大文件秒开"设计，由五个部件组成：

| 部件 | 作用 |
|---|---|
| 只读 mmap 基流 | 打开任意大文件都是 O(1)，页面由 OS 按需换入；写入永不碰 mmap |
| 4 KB 页覆盖层（overlay） | 对基流的覆盖写落在这里（copy-on-write），`std::map<页号, shared_ptr<页>>` |
| Piece 表 | 逻辑流 = 一串 Piece：基流存活区间 + 插入内容区间；插入/删除只改段表，不搬数据 |
| 插入 store | 所有插入的字节只追加进一个大缓冲，Piece 引用其中的偏移 |
| 撤销组 | Begin/End 分组，组内是 OVR/DEL/INS 三种记录，栈上限 200 组 |

对外语义要点：覆盖写可越过文件尾（空洞补零）；保存有两条路——整文件重写
（临时文件 + 原子替换 + 重新打开），或"快速保存"（纯覆盖编辑且长度不变时，
只把脏的覆盖页写回原文件）。

## 3. 逐组件映射（C++ → Rust）

代码在 `rust/hexcore/`，核心 `src/lib.rs`（约 1080 行），零第三方依赖之外只用了
`memmap2`（提供与原版同构的只读 mmap）：

| C++ | Rust | 说明 |
|---|---|---|
| `MappedFile`（mmap 封装） | `MappedFile { map: Option<Mmap>, size }` | 空文件不建映射，与原版的早退一致 |
| `std::map<u64, PagePtr>` 覆盖层 | `BTreeMap<u64, Box<[u8; 4096]>>` | 页数据独占所有权即可，不需要 shared_ptr：页只被模型持有 |
| `std::vector<Piece>` | `Vec<Piece>`（`logical_start/src_off/length/is_insert`） | 字段一一对应，含 logicalStart 缓存与 Split/Merge/Rebuild 逻辑 |
| `std::vector<u8> m_store` | `Vec<u8>` | 只追加，同原版 |
| `UndoRec`（type 枚举 + 字段） | `UndoRec { kind: UndoKind::{Ovr,Del,Ins}, … }` | 字段逐个对应（含只为 redo 保留的 newData、INS 的 storeOff） |
| `std::wstring` 路径 | 核心内部 `PathBuf`；FFI 边界用 UTF-8 | 宽字符串转换推到包装层（见 §6） |
| 类方法 | `impl HexFileModel` 同名方法 | open/read/at/write/insert/delete/truncate/undo/redo/save… 逐个对应 |

## 4. 语义对齐清单

迁移的原则是**行为逐条对齐原版，包括怪癖；发现疑似 bug 只标记、不擅自改**
（两个真 bug 后来经单独批准才修，见 §8）。对齐的边界行为包括：

- 撤销栈在 `EndUndo` 时裁剪到 200 组；`Redo` 回推时**不**裁剪（原版的不对称，保留）；
- 在 Begin/End 组之外做的操作先进 `pending`，会被下一次 `BeginUndo` 静默丢弃（保留）；
- 覆盖写越尾时空洞补零（`GrowTo`），且补零本身不产生撤销记录；
- `Undo` 只在撤销栈清空时才动"已修改"标记；
- `CreateNew`/`Close` 不重置只读标记，只有 `Open` 重置；
- 基流逻辑大小（base_size）可以超过 mmap 实际大小（覆盖写扩尾时），读越界部分返回 0；
- 快速保存的资格判定与原版一致：纯覆盖、无插入/删除、长度不变、且文件 ≥ 8 MB、
  基流 Piece 只有一段；
- 保存成功后经 `Open()` 重置编辑历史；`LastSaveWasFast` 只由快速路径成功置位。

**唯一的原始偏离**：快速保存在原版 POSIX 分支是空壳（恒返回 false），Rust 版按
Windows 分支的文档语义在全平台实现。此偏离随后已在 C++ 原版补齐（§8），两边重新一致。

## 5. FFI 桥设计（`src/ffi.rs` + `hexcore.h`）

- 不透明句柄：`hex_model_new()` 返回 `*mut HexFileModel`，C 侧只持有指针，
  `hex_model_free()` 释放；所有函数对 NULL 句柄安全（返回失败/默认值）；
- 共 31 个函数，与类公开方法一一对应（生命周期、读写编辑、撤销组、保存、
  路径查询、各类标记的 get/set）；
- 字符串出参用"两次调用"约定：先以空缓冲问长度，再带够大缓冲取内容
  （`hex_model_path`、`hex_model_save_path`、`hex_model_dump_segs` 都如此）；
- 路径一律 UTF-8，与平台原生编码的转换由 C++ 包装层负责，Rust 核心不感知 wchar。

## 6. C++ 包装层（`src/HexFileModelRust.cpp`）

包装类实现的是**未改动的** `HexFileModel.h`。头文件带来两个约束，包装层分别绕过：

1. **类布局里没有空位放句柄**。成员全是原版的 mmap、Piece 表等字段。
   解法：句柄放在一个互斥保护的 `this → HexModel*` 注册表里（模型对象都是指针持有、
   从不拷贝）；加锁是因为 HexSearch 的后台线程会与 UI 线程并发调用 Read/At。
2. **多个访问器是头文件里的内联函数，直接读 C++ 成员**（`Size()`、`IsOpen()`、
   `IsModified()`、`Path()`、`CanUndo()` 看栈是否为空、`OriginalSize()` 看 mmap 成员等），
   绕不过去。解法：包装层在每次转发操作后把这些成员从 Rust 核心**影子同步**回来
   （撤销/重做只同步"栈空与否"所依赖的影子状态）；反过来，`SetReadOnly` /
   `SetFastSaveEnabled` 是只改 C++ 成员的内联 setter，包装层在每次写/保存操作前
   把这两个标记**下推**进 Rust 核心。

其他细节：

- 头文件里的 `MappedFile` 类也由包装 TU 提供垫片实现：`Open` 只 stat 文件大小
  （数据实际来自 Rust 核心），`Data()` 返回 NULL——已 grep 确认模型之外无人调用它；
- 路径转换：Windows 用 `WideCharToMultiByte`/`MultiByteToWideChar`（CP_UTF8）；
  POSIX 手写 UTF-32↔UTF-8（与原版 `Narrow` 相同的与 locale 无关的规则）；
- NULL 路径语义与原版对齐：`Open(NULL)` / `CreateNew(NULL)` 关闭模型并返回 false
  （裸 FFI 本身不做这层，包装层补齐）；
- `DumpSegs` 通过新增的 `hex_model_dump_segs` 取回 Rust 核心格式化的段表文本，
  输出与原版 printf 格式逐字节一致（已比对验证）。

## 7. 构建集成（CMake）

`CMakeLists.txt` 新增 `option(HEXEDITOR_USE_RUST_CORE ... OFF)`：

- **OFF**：模型源文件仍是 `src/HexFileModel.cpp`，生成的构建文件里零 Rust 引用
  （已核对），与迁移前完全一致；
- **ON**：自定义命令在构建期跑 `cargo build --release`（产物变动才重跑），
  以 IMPORTED 目标 `hexcore` 链入；模型源文件换成 `src/HexFileModelRust.cpp`；
  POSIX 链 `Threads/dl/m`，Windows 链 Rust std 的系统库清单（见 §9 第二个坑）。

## 8. 副产品：迁移照出的两个原版 bug

差分测试（§10）要求两边行为可逐字节对照，由此查出 C++ 原版两个真问题，
经批准后在提交 `b176133` 一并修复，Rust 侧同步为修复后语义：

### 8.1 删除超过 1 MB 无法撤销（数据丢失）

原版 `Delete` 只在 `len <= 1024*1024` 时把被删数据快照进撤销记录；更大的删除
记录里没有数据，`Undo` 恢复为空——却照常弹栈、返回 true，栈空时还会清掉
"已修改"标记。

**修法（Piece 引用，而非字节快照）**：DEL 记录改为保存被摘除的 Piece 描述符。
生命周期安全性来自模型自身的结构：

- 被删的基流区间在摘除后不可达，后续写操作只能经存活 Piece 到达数据；
  且撤销是 LIFO，后压的操作先 unwind；
- 覆盖页只被 `ApplyOverwrite` 插入、只被 `Open`/`ClearEdits` 整体清空，
  而这两处同时清撤销栈——记录活着时页不会被释放；
- 插入 store 只追加，同样只随撤销栈一起清；
- `Save` 的两条路最后都走 `Open()` 清栈，没有记录能活过一次保存。

附带收益：`Truncate` 内部走 `Delete`，于是截掉几个 GB 的尾巴现在也能撤销，
且不需要把尾巴拷进内存——若当初用全量快照修，反而会把大文件场景修退步。
撤销恢复由新增的 `RestorePieces` 完成（在 pos 处拆分 + 拼回保存的 Piece +
Rebuild/Merge，复用 Insert 的机制）；Redo 无需改动（抑制撤销地重跑 Delete 即可）。

顺带核查：OVR（覆盖写）路径对新旧数据都是无条件快照，没有类似上限；
INS 同理。1 MB 上限只存在于 Delete 一处。

### 8.2 快速保存在 Linux/macOS 上是空壳

`SaveOverwriteInPlace` 的非 Windows 分支无条件返回 false，POSIX 上从来走不了
快速路径（原版测试里 `LastSaveWasFast()` 的断言实际上只有 Windows 能过）。

**修法**：POSIX 分支按 Windows 分支的同一契约实现——`open(O_RDWR)` 后把每个
脏覆盖页 `pwrite` 到其页偏移处（最后一页按 base 大小钳制，只写文件范围内字节），
`fsync` 后关闭，再关 mmap 并经 `Open()` 重置历史；任何一步失败返回 false，
`Save()` 自动退回整文件重写。macOS 与 Linux 共用这一 POSIX 分支，一并修复。

`tools/test_model.cpp` 同步新增回归用例：>1 MB 删除的撤销/重做逐字节比对，
以及 512 MB 快速保存用例里补上 `LastSaveWasFast()` 断言。

## 9. Windows CI 的两个构建坑

给 1 号 workflow（win-VS2022-x86_64）加了 `use_rust_core` 手动触发开关
（`b935e31`）后，Windows 构建分三轮才通，两个坑都已修进仓库：

1. **链接器同名撞车**（run 48305589521，修于 `9038863`）：rustc 按 PATH 找
   `link.exe`，抓到的是 Git Bash 自带的 GNU link（`/usr/bin/link`，做硬链接的
   工具），它拒绝 `/DEF:`、`/NOLOGO` 等 MSVC 参数，cargo 链接 hexcore.lib 失败。
   修法：CMake 把自己探明的 MSVC 链接器（`CMAKE_LINKER`）经
   `CARGO_TARGET_X86_64_PC_WINDOWS_MSVC_LINKER` 环境变量显式喂给 cargo——
   修在 CMake 层，本地 Windows + Git Bash 构建同样受益。
2. **缺 synchronization.lib**（run 48306771060，修于 `2256d38`）：hexcore 与
   包装层都编过后，App 最终链接缺 `__imp_WaitOnAddress` /
   `__imp_WakeByAddressAll` / `__imp_WakeByAddressSingle`——这是 Rust std 在
   Windows 上实现 Mutex/Condvar 的 futex API，其导入库 `synchronization.lib`
   漏在最初凭经验列的系统库清单里。补入清单即通。

第三轮（run 48307951389）success。排障路径备注：GitHub 的 logs 接口需要登录，
但公开仓库的 check-run annotations 可经 API 直接读到 workflow 里置顶的失败摘要，
两次定位都靠它。

## 10. 验证体系（三层，全部实际执行）

| 层 | 内容 | 结果 |
|---|---|---|
| Rust 差分测试（`rust/hexcore/tests/differential.rs`） | 移植 `tools/test_model.cpp` 的方法：与原版测试共用 LCG 种子 12345；400 轮随机覆盖/插入/删除/截断，**每组后全流逐字节比对** `Vec<u8>` 参照；120 组撤销/重做逐歩验证；保存后磁盘字节复核 + 重开比对 | 8/8 全过 |
| 性能/规模点 | 512 MB 稀疏文件打开 0.07 ms（mmap 秒开特性保留）；3 处脏页快速保存 20 ms vs 整文件重写 1747 ms；撤销栈 200 组上限精确验证（250 组 → 只能撤 200） | 全过 |
| C++ 修复 harness | 只链 `HexFileModel.cpp` 的独立程序（仓库自带 test 二进制在本机 VM 卡 swinx 初始化跑不了）：2 MB 删除撤销/重做、跨覆盖页+插入段+基流的复合 LIFO 撤销、3 MB 截断撤销、9 MB 快速保存断言 + 磁盘比对 | 36/36 全过 |
| 类接口 harness（接入后） | 只链包装层 + libhexcore，**通过 C++ 类 API** 跑 160 轮随机差分（逐轮全量比对）+ 撤销到底/重做到底 + 大删除 + 快速保存 + 512 MB 打开 0.06 ms + CreateNew/SaveAs 的路径语义 + 只读拒绝（经头文件内联 setter 驱动，证明标记下推有效）+ DumpSegs 输出 | 1160 项检查，0 失败 |
| 构建 | Linux：OFF 构建与迁移前一致、ON 构建全绿（1540 步）；Windows：VS2022 x86_64 CI 勾选开关后 success | 全过 |

## 11. 提交时间线（2026-12-09）

| 提交 | 内容 |
|---|---|
| `b176133` | C++ 原版两修复（删除撤销 Piece 引用方案 + POSIX 快速保存）+ test_model 回归用例 |
| `56ea85b` | rust/hexcore 入库（核心 + FFI + 差分测试）、包装层、CMake 开关、双语 README 小节 |
| `b935e31` | 1 号 Windows workflow 加 use_rust_core 触发开关 |
| `9038863` | 修 Windows cargo 链接：为 rustc 钉住 MSVC 链接器 |
| `2256d38` | 补 synchronization.lib，Windows ON 构建转绿 |

## 12. 现状与边界

- 默认内核仍是 C++ 原版（开关 OFF）；Rust 内核为可选项，已在 Linux（本地）
  与 Windows（CI）双平台构建 + 行为验证；
- macOS 的 ON 构建尚未跑过（macOS 的两个 workflow 还没有这个开关）；
- UI 层与 HexSearch 未动；HexSearch 经模型 Read/At 工作在任一内核之上；
- 已知保留的原版怪癖（两边一致，不算待修）：组外操作被下一次 BeginUndo 丢弃、
  Redo 回推不裁剪 200 上限、`HexFileModel.h` 里声明了从未实现的 `LogicalToBase`（死声明）。
