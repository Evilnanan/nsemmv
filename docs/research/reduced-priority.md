# 降低受敌人攻击的优先度

| 词条 ID | 优先度变化 |
| --- | --- |
| `8520000` | −300 |
| `8520001` | −450 |
| `8520002` | −600 |

三个同名条目的数值各异。重复装备和混装均相加。装备期间持续生效。防御与守护者能力的吸引效果进入同一评分项，可以抵消减值。

## 原生评分

`505B40` 将每个有效 SpEffect 行的 `+0xF8` 浮点值相加。`2EFB50` 通过角色目标访问器 `2DE580 → 4249F0 → 42C120` 取到合计，再与其余分项相加。夹具将其余分项设为可控基值，原生计算保留负分。三档的分类均为 10，插入后分别保留每份效果。

180 组检查覆盖六种基值、27 种装备组合、移除效果，以及和两种防御吸引效果同时存在的情况。敌人何时重选目标、候选目标条件以及实机行为继续核对。

```sh
python tools/probe_guard_aggro.py <EXE> <extracted.json> <animations.json> <c0000.hks> <behavior.json> data/effect-reduced-priority-evidence.json --reduced-priority
```

[机器证据](../../data/effect-reduced-priority-evidence.json)
