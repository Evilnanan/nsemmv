import { test, expect, type Page, type Locator } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { fixture } from "../tests/fixtures";
import { Session } from "../src/core/session";
import { fixedRoll } from "../src/core/rules";

async function load(page: import("@playwright/test").Page, bytes = fixture()) {
  await page.goto("/");
  await page.getByLabel("打开存档文件").setInputFiles({
    name: "NR0000.dbb",
    mimeType: "application/octet-stream",
    buffer: Buffer.from(bytes),
  });
}

async function longPress(page: Page, target: Locator) {
  await target.scrollIntoViewIfNeeded();
  const box = (await target.boundingBox())!;
  const client = await page.context().newCDPSession(page);
  await client.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: [{ x: box.x + box.width / 2, y: box.y + box.height / 2 }],
  });
  try {
    await expect(
      page.getByRole("dialog", { name: "词条详情", exact: true }),
    ).toBeVisible();
  } finally {
    await client.send("Input.dispatchTouchEvent", {
      type: "touchEnd",
      touchPoints: [],
    });
    await client.detach();
  }
}

const decodedMechanics = [
  [7034200, ["雷步闪避时", "追加落雷", "约 1.5 秒冷却", "火圣混合魔法", "10＋最大 HP 的 1%", "魔圣混合魔法", "-35%", "魔雷圣寒风命中时", "+20%", "雷圣混合魔法", "约25秒（原15秒）", "额外延长计时为10秒", "纯圣混合魔法", "-28%", "30 秒", "不会刷新", "黄金树立誓", "混合魔法", "+35%", "魔法、祷告 FP 消耗", "+30%", "不可叠加", "两个同名版本", "按乘法计算"]],
  [6500500, ["被动成功复生敌人时", "最高 +50%（30 层）", "1.596 个百分点", "1.809 个百分点", "重复装备不会让同一次复生增加多层", "未清除的请求约 10 秒后释放名额"]],
  [7006503, ["生成攻击时", "攻击倍率", "-50% 或 +100%（各约 50%）", "承伤倍率", "0.2 秒", "0.09 秒", "不可叠加"]],
  [7220000, ["海伦出战时", "HP恢复", "1 秒", "弗雷德利克出战时", "+10%", "塞巴斯蒂安出战时", "属性承伤倍率", "-20%", "不可叠加", "多名家人同时出战", "回血计时暂停", "持续恢复血量"]],
  [7035700, ["切换武器后", "+20（随机一种）", "魔力 26%", "10 秒", "不可叠加", "仅限可附魔武器", "左右手可分别保留", "火油脂互相覆盖", "刷新持续时间", "双手共持左手武器", "剩余时间仍继续流逝"]],
  [7280100, ["收到击杀奖励时", "自身观察力", "+1／次", "自身成长上限", "+99", "两个同名版本", "待确认"]],
  [7280101, ["自身观察力", "+99", "收到队友击杀的奖励时也累计", "多次击杀奖励分别累计", "待确认"]],
  [7110000, ["全队生效", "获得卢恩", "+3.5%", "可叠加", "本人和队友的多份效果按乘法叠加", "固定卢恩不受此倍率影响"]],
  [7031200, ["绝招发动时", "攻击倍率", "+25%", "30 秒", "不含自身", "半径 30 米", "不可叠加", "多名队友施加时只生效一份", "再次获得刷新持续时间"]],
  [7012200, ["血量 < 40% 时触发", "0.5%", "50 秒", "半径 15 米", "不可叠加", "多名队友提供时只生效一份", "首次约 1 秒后恢复", "不要求一直维持低血量", "重新跌入低血量可再次触发", "约每 50.1 秒再次触发", "保持原有回血节奏"]],
  [7090100, ["打倒敌人时", "HP定值恢复", "20", "半径 15 米", "不可叠加", "重复装备不增加单次恢复量", "连续击杀可分别触发", "多名队友同时触发时，恢复量相加"]],
  [7050000, ["周围队友", "精力恢复速度", "+4", "半径 10 米", "不可叠加", "多名队友提供时，均只生效一份", "可与致命一击后的精力恢复速度提升相加"]],
  [7035500, ["自身发狂后", "FP恢复", "25 秒", "0.5 秒", "可叠加", "同版不叠加", "两个同名版本可同时生效", "2 FP", "首次立即恢复", "保持原有恢复节奏", "跳过发狂受创动作时不触发"]],
  [7035510, ["自身发狂后", "25 秒", "0.5 秒", "同版不叠加", "每次合计恢复 2 FP", "首次立即恢复", "再次触发刷新持续时间"]],
  [7260800, ["自身或附近敌人陷入中毒、腐败后", "+12%", "20 秒", "不可叠加", "中毒与腐败共用同一份增益", "再次触发刷新持续时间", "队友中毒、腐败不触发"]],
  [7260900, ["自身或附近敌人陷入腐败后", "最大值的 0.15%＋15", "15 秒", "1.3 秒", "不可叠加", "未刷新时共 11 次", "保持原有恢复节奏", "队友腐败不触发", "可与“持续恢复血量”叠加"]],
  [6600000, ["自身或附近敌人陷入催眠后", "+12%", "20 秒", "不同等级可叠加", "+36.64%", "再次触发刷新持续时间", "队友催眠不触发"]],
  [6600001, ["+22%", "不同等级可叠加", "催眠与发狂增攻可同时生效"]],
  [6600100, ["自身或附近敌人发狂后", "+12%", "20 秒", "不同等级可叠加", "队友发狂不触发", "在发狂后约 1 秒触发"]],
  [6600101, ["+22%", "不同等级可叠加", "+36.64%", "受损、圣杯瓶及手势引发的自身发狂"]],
  [7240000, ["被弹飞后", "承伤倍率", "强韧度损耗", "-20%", "20 秒", "不可叠加", "再次触发刷新持续时间", "不同受击类型可分别触发", "不受“延长魔法、祷告的有效时间”影响"]],
  [320906, ["投掷武器攻击时", "+10%", "不可叠加", "重复装备不增加攻击倍率", "不强化飞刀、火焰壶等投掷道具"]],
  [7037200, ["近战攻击倍率", "+3%～+34.39%", "技艺冷却时间", "+50%", "不可叠加", "每 10 秒增加 1 层", "增长计时不因受伤重置", "恢复中的技艺沿用本轮冷却时长"]],
  [7037201, ["+3%～+34.39%", "不可叠加", "同名版本混用不增加倍率或增长速度"]],
  [7036500, ["获得样本时", "+1300", "不可叠加", "仅新增样本计奖", "不受增加或减少卢恩的倍率影响"]],
  [7160000, ["突刺反击命中时", "最大值的 2.5%", "不同等级可叠加", "回复比例相加", "合并回复一次"]],
  [6160000, ["突刺反击命中时", "最大值的 3.3%", "不同等级可叠加"]],
  [6160001, ["突刺反击命中时", "最大值的 4%", "不同等级可叠加"]],
  [7170100, ["受伤后·武器附魔", "25 点／命中", "12 秒", "腐败发作后", "0.15%＋15", "40 秒", "1.3 秒", "不可叠加", "双手共持左手武器", "仅限可附魔武器", "火油脂", "不会因继续命中而刷新"]],
  [7032200, ["受伤后", "攻击倍率", "+15%", "10 秒", "不同等级可叠加", "同名版本不重复增加倍率", "每份词条每 1 秒", "连续受伤不一定每次都刷新"]],
  [7032201, ["受伤后", "+22.5%", "10 秒", "不同等级可叠加", "刷新各自持续时间"]],
  [7032202, ["受伤后", "+25%", "10 秒", "不同等级可叠加"]],
  [7037500, ["蓄力魔法／祷告命中后", "承伤倍率", "-35%", "强韧度损耗", "-100%", "10 秒", "不可叠加", "同名版本混用不增强效果", "再次命中刷新持续时间", "不受“延长魔法、祷告的有效时间”影响"]],
  [7037501, ["蓄力魔法／祷告命中后", "-35%", "10 秒", "不可叠加", "再次命中刷新持续时间"]],
  [7034900, ["攻击倍率", "+20%", "不可叠加", "两种同名版本混用均不增加增伤"]],
  [7034901, ["攻击倍率", "+20%", "不可叠加", "两种同名版本混用均不增加增伤"]],
  [6500800, ["法术／战技 FP 消耗", "-15%", "-27.75%", "-38.5875%", "40 秒", "重复装备不增强效果", "再次施放刷新对应档位", "低档位施放不会清除", "减耗倍率相乘"]],
  [7006504, ["攻击倍率", "+30%", "可叠加", "综合投掷强化均可叠加", "合计 +69%", "也适用于蜷曲火焰"]],
  [7040500, ["攻击倍率", "+15%", "可叠加", "综合投掷强化均可叠加", "也适用于蜷曲火焰"]],
  [7006400, ["自身的可延长效果", "有效时间", "+50%", "不同等级可叠加", "同一版本不重复", "延长比例相加", "按队友的延长词条计算", "持续回血的间隔和单次恢复量不变", "30 → 45 秒"]],
  [7036900, ["连击最后一击命中后", "攻击倍率", "+16%", "20 秒", "不可叠加", "再次触发刷新持续时间", "不受“延长魔法、祷告的有效时间”影响"]],
  [8831200, ["从濒死中起身时", "血量上限", "-15%", "30 秒", "可叠加", "倍率相乘", "各层独立计时"]],
  [7100100, ["精力恢复", "+2 点／次", "不同等级可叠加", "合计每次恢复 5 点", "约每 0.4 秒", "期间仍可能再恢复一次"]],
  [7100110, ["精力恢复", "+3 点／次", "不同等级可叠加", "同等级不重复"]],
  [8850051, ["血量上限", "+12%", "可叠加", "上限倍率相乘"]],
  [7012300, ["血量 < 40% 时", "承伤倍率", "-16%", "可叠加", "同等级和不同等级均可叠加，承伤倍率相乘"]],
  [7012301, ["血量 < 40% 时", "承伤倍率", "-20%", "可叠加"]],
  [7012302, ["血量 < 40% 时", "承伤倍率", "-24%", "可叠加"]],
  [7260000, ["目标处于中毒时", "攻击倍率", "+10%", "不同等级可叠加", "同一词条不重复", "多种异常同时存在时", "异常解除后相应加成失效"]],
  [6260300, ["目标处于猩红腐败时", "攻击倍率", "+16%", "不同等级或版本的倍率相乘"]],
  [6260401, ["目标处于冻伤时", "攻击倍率", "+20%", "不同等级可叠加"]],
  [6850700, ["闪避动作期间", "承伤倍率", "+45%", "可叠加", "同类和不同版本的承伤倍率相乘", "守护者举盾时的特殊闪步不触发"]],
  [6850800, ["连续闪避触发后", "承伤倍率", "+35%", "15 秒", "各层独立计时", "重复装备不加快计数", "达到 7 时触发并清空", "不同版本共用计数"]],
  [6851700, ["从濒死中起身时", "血量上限", "-25%", "60 秒", "可叠加", "多次起身均会叠加", "各层独立计时"]],
  [6851701, ["从濒死中起身时", "攻击倍率", "-30%", "60 秒", "倍率相乘", "各层独立计时"]],
  [6851300, ["血量 < 84.99% 时", "中毒累积", "+2 点／次", "触发周期 0.22 秒", "中毒发作后", "最大值的 0.1% + 10／次", "40 秒", "1.3 秒", "累积量相加", "已发作的中毒不会因此解除"]],
  [6851400, ["血量 < 84.99% 时", "猩红腐败累积", "触发周期 0.24 秒", "猩红腐败发作后", "最大值的 0.15% + 15／次", "40 秒", "1.3 秒", "不增加发作后的掉血"]],
  [6850900, ["喝瓶动作期间", "承伤倍率", "+45%", "可叠加", "同类和不同版本的承伤倍率相乘", "空瓶动作"]],
  [6851100, ["发狂累积", "+8 点／次", "触发周期 0.1 秒", "重复装备时累积量相加", "量表满时才会发狂", "最大血量的 15% + 100", "最大专注值的 10% + 30"]],
  [6850600, ["攻击时", "攻击耗精倍率", "+13%", "可叠加", "同类和不同版本的攻击耗精倍率相乘"]],
  [6840000, ["获得卢恩", "-10%", "可叠加", "同类和不同版本的卢恩倍率相乘", "固定卢恩不受此倍率影响"]],
  [7031900, ["+600", "不受增加或减少卢恩的倍率影响"]],
  [7036500, ["+1300", "不受增加或减少卢恩的倍率影响"]],
  [6030902, ["攻击倍率", "+20%", "近战攻击", "30 秒", "不可叠加", "延长至 60 秒", "合计 +44%"]],
  [6030903, ["油脂持续时间", "×2", "30 → 60 秒", "不可叠加", "重复装备不继续延长", "坚盾油脂"]],
  [6030900, ["物理攻击倍率", "+17%", "不同等级可叠加", "合计 +36.89%"]],
  [7220211, ["发动绝招时", "召唤家人", "三名", "不可叠加", "重复装备不增加家人数量"]],
  [7036600, ["冲击波命中时", "承伤倍率", "+50%", "6 秒", "不可叠加", "再次命中刷新时长"]],
  [7036601, ["冲击波命中时", "+50%", "6 秒", "重复装备不增强削弱效果"]],
  [8652020, ["成功防御后", "强韧度损耗", "-24%", "10 秒", "不同等级可叠加", "再次成功防御刷新时长"]],
  [8220001, ["防御耗精倍率", "-15%", "可叠加", "耗精倍率相乘", "额外固定耗精不参与此倍率减免"]],
  [7006000, ["削韧倍率", "+5%", "双手共持", "同等级和不同等级均可叠加", "削韧倍率相乘"]],
  [7006003, ["+17.5%", "双手共持", "削韧倍率相乘"]],
  [7006100, ["+5%", "双手各持", "削韧倍率相乘"]],
  [7006103, ["+17.5%", "双手各持", "削韧倍率相乘"]],
  [7006500, ["FP定值恢复", "1", "触发周期 1 秒", "同等级和不同等级均可叠加", "各自计时"]],
  [7006501, ["触发周期 2 秒", "同等级和不同等级均可叠加"]],
  [7006502, ["触发周期 2.5 秒", "同等级和不同等级均可叠加"]],
  [7040200, ["致命一击时", "+18%", "可叠加", "普通版重复装备时倍率相乘", "两条合计 +39.24%", "合计 +45.14%"]],
  [7040202, ["致命一击时", "+23%", "可叠加", "商店版＋１重复装备时倍率相乘"]],
  [6633700, ["武器倾向", "投掷武器", "替换角色默认倾向"]],
  [7040201, ["致命一击时", "+23%", "不同等级可叠加", "＋１版只生效一条", "可与普通版倍率相乘", "合计 +45.14%"]],
  [7000090, ["生命力", "+5", "不可叠加", "相同词条只生效一次"]],
  [7000190, ["集中力", "+5", "不可叠加"]],
  [7000290, ["耐力", "+5", "不可叠加"]],
  [7006600, ["攻击倍率", "+6%", "近战攻击", "不可叠加", "与战技攻击强化 +15% 同时生效时", "攻击倍率合计 +21.9%"]],
  [7006700, ["攻击倍率", "+15%", "战技", "不可叠加", "与近战攻击强化 +6% 同时生效时", "攻击倍率合计 +21.9%"]],
  [7122700, ["出击时", "辉剑圆阵", "出击武器", "需符合战技的武器类别", "不可叠加", "相同词条重复无效", "同一武器只保留一个出击战技"]],
  [7361200, ["重力球", "出击手杖／圣印记", "不可叠加", "同一武器只保留一种出击魔法或祷告"]],
  [7370901, ["雷电柱", "出击手杖／圣印记", "不可叠加", "相同词条重复无效"]],
  [7030700, ["防御时", "受敌人攻击优先度", "+450", "4 秒", "不可叠加", "再次触发刷新时长", "优先度合计 +1050"]],
  [7011300, ["能力发动时", "受敌人攻击优先度", "+600", "2 秒", "不可叠加", "同类重复装备不增加优先度", "优先度合计 +1050"]],
  [7011301, ["+600", "2 秒", "不可叠加", "再次触发刷新时长"]],
  [7050100, ["共享半径", "15 米", "星光碎片、苔药", "最大值的 30%", "学者强化后 40%", "不可叠加", "也会降低自身收益", "基础观察力 100", "130 变为 121"]],
  [7010700, ["短剑连击最后一击命中时", "重演伤害比例", "40%", "作用半径", "15 米", "不可叠加", "重复装备不增加重演比例或触发次数", "强化技艺的重演伤害词条不提高此效果的重演比例"]],
  [7020000, ["追加攻击时", "火焰基础攻击力", "+20", "20 秒", "对应手持武器", "不可叠加", "再次触发刷新附魔时长", "保留后施加的效果"]],
  [7011600, ["戟蓄力攻击时", "旋风半径", "3 米", "不可叠加", "重复装备不增加旋风数量或范围"]],
  [7220210, ["发动绝招时", "召唤家人", "三名", "不可叠加", "重复装备不增加家人数量"]],
  [7220100, ["召唤家人时", "魔力基础攻击力", "+50", "冻伤基础累积", "40", "双持左手时附魔左手，否则附魔右手", "20 秒", "30 秒", "再次施加刷新附魔时长", "保留后施加的效果", "不可叠加"]],
  [7220101, ["最大血量的 10% + 50", "承伤倍率", "+15%", "冻伤期间再次命中不刷新这次冻伤时长"]],
  [7010500, ["绝招释放后", "火焰持续时间", "10 秒", "不可叠加", "重复装备不增加火焰数量或持续时间"]],
  [7036700, ["异常造成的血量损伤", "+30%", "中毒／腐败／出血／冻伤／发狂", "20 秒", "不增加催眠、发狂造成的专注值损失", "断开连结不提前解除", "不可叠加"]],
  [7036701, ["+30%", "20 秒", "刷新时长，不叠加倍率"]],
  [7010200, ["自身血量恢复", "60% → 50%", "最大值的 30%", "半径 15 米，不含自身", "自身 8 秒／我方 4 秒", "最大值的 15%", "接受治疗者自身的圣杯瓶恢复量", "不可叠加"]],
  [8440200, ["60% → 10%", "每次最大值的 1%", "8 秒", "0.1 秒", "再次喝瓶刷新持续恢复，不叠加速度"]],
  [7037800, ["存在减伤降低效果时", "攻击失效概率", "20%", "不可叠加", "重复装备不提高概率", "其他减伤抵消负面效果后仍可触发", "成功触发仍可能累积异常"]],
  [7005600, ["受损后攻击命中", "可追回血量", "通常 4 秒", "每秒最大血量的 100%", "不同等级可叠加", "普通版无额外加成", "不按造成伤害的比例计算"]],
  [6005600, ["攻击回血量", "+25%", "不同等级可叠加", "+1 与 +2 的恢复量倍率相乘"]],
  [6005601, ["攻击回血量", "+35%", "通常 4 秒", "再次受损可能使先前未追回的血量提前消退"]],
  [7037700, ["异常累积或发作期间", "+3.5% → +7% → +11% → +15.5%", "+45%", "每 20 秒提升一阶", "最多 10 阶", "当前 20 秒计时结束时清空增益", "不可叠加"]],
  [7260700, ["自身或附近敌人冻伤时", "隐身时间", "5 秒", "不可叠加", "重复装备不延长隐身", "再次触发刷新持续时间", "队友冻伤不触发"]],
  [7031800, ["背刺后", "隐匿时间", "10 秒", "不可叠加", "重复装备不增强或延长隐匿", "再次背刺刷新持续时间"]],
  [7036710, ["弹反窗口", "动作第 0.13～0.27 秒", "刺剑／重刺剑", "不可叠加", "重复装备不延长弹反窗口"]],
  [7011200, ["爆炸半径", "4 → 10 米", "冻伤基础累积", "50", "最大血量的 10% + 50", "冻伤期间", "承伤倍率", "+15%", "30 秒", "不刷新这次冻伤时长", "不可叠加"]],
  [7034600, ["中毒基础累积", "300", "最大血量的 0.1% + 10", "40 秒", "1.3 秒", "提前放箭不附加此中毒", "不刷新这次中毒时长", "不可叠加"]],
  [7036400, ["Hotfix1 的连结动作未触发此持续伤害"]],
  [7037600, ["+5% → +11.83% → +21.89%", "停止攻击后逐渐衰退", "不可叠加", "重复装备不增加增伤或累积速度"]],
  [7036000, ["最大值的 5%", "可叠加", "恢复量相加；累积衰减也叠加", "每份词条每 0.8 秒减少 1 点累积", "回血与回蓝共用累积进度，可同时触发"]],
  [6646100, ["随等级调整能力值", "集中力 -13 / 智力 +12 / 信仰 +12", "不可叠加", "同一词条只生效一次；不同词条的增减相加"]],
  [7033400, ["冲击波半径", "2.5 → 3.5 米", "额外 HP 伤害", "目标最大值的 0.12%", "连续防御可再次触发", "不可叠加"]],
  [7033000, ["15 → 25 秒", "仅自身", "+9% → +23.17% → +47.80% → +77.36%", "停止攻击后逐渐衰退", "不可叠加"]],
  [6500900, ["绝招收尾动作开始时", "技艺使用次数", "恢复至上限", "次数已满时不会额外储存", "不可叠加"]],
  [7070000, ["隐藏宝藏标记", "显示范围", "自己的地图", "不增加宝藏数量", "不可叠加"]],
  [6610400, ["血量上限", "+10%", "可叠加", "上限倍率相乘"]],
  [7001000, ["强韧度损耗", "-5%", "可叠加", "损耗倍率相乘"]],
  [6840100, ["圣杯瓶 HP 恢复量", "-15%", "可叠加", "提升与降低也相乘"]],
  [6820000, ["中毒累积", "+52 点／次", "可叠加", "同种异常的累积量相加", "期间受损不会重复累积"]],
  [7043700, ["攻击倍率", "+2.5%", "重力魔法", "可叠加", "攻击倍率相乘"]],
  [7001100, ["HP定值恢复", "2", "可叠加", "恢复量相加，各自计时"]],
  [6850500, ["HP定值消耗", "2", "可叠加", "消耗量相加，各自计时"]],
  [7043100, ["攻击倍率", "+15%", "+5%", "调香类道具", "调香瓶攻击", "可叠加"]],
  [7037300, ["目标最大值的 30% + 100", "仅友方角色，不含自身", "不可叠加"]],
  [7011400, ["-20%", "30 秒", "单次保护（受损后消耗）", "-90%", "保护最长保留", "60 秒", "自身及周围友方", "15 米", "合计减伤 92%", "0.3 秒重新施加"]],
  [7031400, ["强化反击的最后一击时", "每次 ×1.03", "+34.39%", "10 次", "重复装备不加快成长，也不提高上限", "不可叠加"]],
  [7031500, ["普通技艺动作期间", "+50%", "强化反击动作期间", "+100%", "承伤倍率", "+30%", "不可叠加"]],
  [7033100, ["目标承受的削韧", "+30%", "15 米", "6 秒", "再次施加刷新时长"]],
  [6500000, ["出血基础累积", "55", "最大血量的 12.5% + 100", "该出血发作后约 1 秒内不重复触发", "不可叠加"]],
  [6500200, ["中毒基础累积", "70", "最大血量的 0.1% + 10", "最大血量的 0.25% + 250", "40 秒", "不可叠加"]],
  [6500400, ["目标攻击倍率", "-13%", "13 秒", "再次命中刷新时长", "不影响按魔法、祷告或特殊法术处理的攻击"]],
  [6500600, ["对应属性减伤", "20%", "30 秒", "不可叠加", "不同属性可同时生效"]],
  [7290000, ["重演伤害比例", "50% → 60%", "不可叠加", "不提高重演的削韧"]],
  [7280000, ["弱点最长持续时间", "17 → 22 秒", "不可叠加", "不补回弱点耐久"]],
  [7034300, ["鲜血烙印持续时间", "12.5 → 20 秒", "不可叠加", "普通版与延长版不会叠加恢复量"]],
  [7121000, ["道具栏位", "+1", "可叠加", "与小型随身包合计最多 +4 格"]],
  [7121100, ["×2（学者 ×4）", "数量相加，按单格上限分装"]],
  [7126000, ["星光碎片", "×2（学者 ×4）", "可叠加"]],
  [6621100, ["红结晶露滴", "×1（学者 ×2）"]],
  [7120000, ["物理攻击力", "-30／-40／-50／-60", "魔力攻击力", "+33／+44／+55／+66", "出击武器的属性／异常附加只生效一种"]],
  [7120400, ["攻击力", "-15%", "基础冻伤累积", "35", "不可叠加"]],
  [7120500, ["基础中毒累积", "35", "-15%"]],
  [7120600, ["基础出血累积", "25", "-15%"]],
  [7011000, ["旋风持续时间", "正常释放", "1 → 7 秒", "提前松开按键", "1 → 4 秒", "不可叠加"]],
  [6500300, ["无敌时间", "0.4 秒", "不可叠加", "再次触发刷新时长"]],
  [6500700, ["最大值的 0.27% + 3", "60 秒", "触发周期 1 秒", "恢复量相加、分别计时", "不可叠加"]],
  [7034800, ["异常状态抵抗力", "-80", "+20% → +26%", "20 秒", "倍率相乘、分别计时"]],
  [7034801, ["+20% → +26%", "不可叠加"]],
  [6840200, ["绝招量表累积（所有来源）", "-15%", "可叠加"]],
  [6500100, ["承伤倍率", "-18%", "30 秒", "自身及周围友方", "半径 8 米", "同类效果再次施加刷新时长"]],
  [7037000, ["物理攻击倍率", "+19%", "60 秒", "再次触发刷新时长", "恢复类祷告和武器附魔也可触发", "远方之恢复的触发待确认"]],
  [7034400, ["+35%", "+40%", "5 秒", "前段不适用，后段适用", "收刀不会提前解除", "不可叠加"]],
  [7011100, ["最大值的 15%", "半径 8 米", "自身及周围友方", "重复装备不增加单次恢复量", "可能合并或延后恢复"]],
  [7011101, ["最大值的 15%", "不可叠加"]],
  [7035400, ["基础发狂累积", "每 0.1 秒", "最大值的 10% + 100", "FP 损失", "30", "不同版本的累积相加", "同版重复无效"]],
  [7035410, ["实际发狂时", "免疫发狂", "不会因此损失 HP／FP"]],
  [7010900, ["最大值的 50%", "最大值的 100%", "半径 30 米", "不含自身", "获救时", "0.5 秒", "持续恢复"]],
  [16002, ["最大值的 50%", "不可叠加"]],
  [7032900, ["最大值的 20%", "HP 归零", "+16%", "30 秒", "+34.56%", "免疫时也不会获得增攻"]],
  [17002, ["最大值的 20%", "+16%", "不可叠加"]],
  [7340000, ["15", "约 1 秒内只触发一次", "连续命中不会延长间隔", "回血与回蓝可同时生效"]],
  [7352800, ["恢复参数", "实际触发待确认", "待确认"]],
  [7034500, ["最大值的 5% + 100", "维持解放状态不会反复恢复", "不可叠加"]],
  [12002, ["最大值的 10% + 12", "半径 15 米", "约每秒恢复一次", "只刷新有效期", "尚未到期的效果仍可能再恢复一次"]],
  [7012000, ["最大值的 10% + 12", "半径 15 米", "不可叠加"]],
  [7220200, ["+10%", "30 秒", "最大值的 25%", "15 秒", "每 2 秒", "+21%", "未消耗的机会在窗口结束时结算"]],
  [7032700, ["+5% 或 +15%", "30 秒", "12.5 秒", "倍率相乘", "不可叠加"]],
  [7034100, ["血量上限", "+50%", "前约 30 秒不因受损结束", "之后持续至下次受到损伤"]],
  [7033300, ["攻击倍率", "精力上限", "承伤倍率", "+20%", "40 秒", "不可叠加"]],
  [7033500, ["+10%", "10 秒", "重复装备不增加单次触发收益", "+21%"]],
  [7036800, ["+18%", "40 秒", "不可叠加"]],
  [7310000, ["图腾持续时间", "20 → 30 秒", "30 → 45 秒", "不可叠加"]],
  [7030000, ["强韧度损耗", "-90%", "30 秒"]],
  [7090300, ["+20% 或 +50% 最大 HP", "恢复量随敌人类型变化", "覆盖并刷新"]],
  [7032800, ["魔法阵持续时间", "30 秒", "半径 4.2 米", "1.5 秒", "不自动保留较强者"]],
  [7060000, ["封印监牢", "+2%／次", "拟态敌人", "+5%／次", "各来源合并累计", "+40%"]],
  [7036200, ["-62.5%", "不可叠加"]],
  [7036300, ["+15%", "30 秒", "不可叠加"]],
  [7150000, ["当前 HP 的 5%", "物理伤害"]],
  [6632300, ["武器倾向", "弓", "替换角色默认倾向", "具体概率随奖池和候选权重变化", "不可叠加"]],
  [6633600, ["武器倾向", "调香瓶", "替换角色默认倾向"]],
] as const;

// Keep mobile long-press checks in bounded groups as the research catalog grows.
for (let offset = 0; offset < decodedMechanics.length; offset += 12) {
  const cases = decodedMechanics.slice(offset, offset + 12);
  test(`newly decoded mechanics remain readable: group ${offset / 12 + 1}`, async ({ page, isMobile }, testInfo) => {
    await load(page);
    await page.locator(".effect-cell").first().click();
    const details = page.getByRole("dialog", { name: "词条详情", exact: true });
    for (const [id, expected] of cases) {
      await page.getByLabel("搜索词条").fill(String(id));
      const row = page.locator(".effect-choice-inspect").filter({ hasText: String(id) });
      if (isMobile) await longPress(page, row.locator(".picker-row"));
      else await row.hover();
      for (const text of expected) await expect(details).toContainText(text);
      await expect(details).not.toContainText("部分触发条件尚未确认");
      expect(await details.evaluate((el) => {
        const rect = el.getBoundingClientRect();
        return el.scrollWidth <= el.clientWidth && rect.left >= 0 && rect.right <= innerWidth;
      })).toBe(true);
      if (id === 7000090 || id === 7006600 || id === 7122700 || id === 7361200 || id === 7030700 || id === 7011300 || id === 7050100 || id === 7010700 || id === 7020000 || id === 7011600 || id === 7220210 || id === 7220100 || id === 7010500 || id === 7036700 || id === 7010200 || id === 7032800 || id === 7060000 || id === 6632300)
        await page.screenshot({ path: testInfo.outputPath(`mechanics-${id}.png`) });
      await details.getByRole("button", { name: "关闭词条详情" }).click();
      await expect(details).toHaveCount(0);
    }
    await expect(page.locator(".effect-cell").first()).toContainText("生命力");
  });
}

test("effect details support hover, touch and keyboard without selecting or editing", async ({
  page,
  isMobile,
}, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const original = fixture();
  await load(page, original);
  const first = page.locator(".effect-cell-inspect").first();
  if (isMobile) await longPress(page, first.locator(".effect-cell"));
  else await first.hover();
  const details = page.getByRole("dialog", { name: "词条详情", exact: true });
  await expect(details).toContainText("+1");
  await expect(details).toContainText("可叠加");
  await expect(details).toContainText("能力值相加");
  await details.getByRole("button", { name: "关闭词条详情" }).click();
  await expect(details).toHaveCount(0);
  await page.locator(".effect-cell").first().click();
  await page.getByLabel("搜索词条").fill("6611202");
  const row = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "6611202" });
  if (isMobile) await longPress(page, row.locator(".picker-row"));
  else await row.hover();
  await expect(details).toContainText("+12%");
  await expect(details).toContainText("可叠加");
  await expect(details).toContainText("攻击倍率相乘");
  await expect(details).not.toContainText("抽取池");
  await expect(details).not.toContainText("同件遗物");
  await expect(details).not.toContainText("互斥");
  await expect(details).not.toContainText("DPS");
  await expect(details).not.toContainText("最终伤害");
  await expect(details).not.toContainText("法术适用");
  await expect(details).not.toContainText("反馈");
  await expect(page.getByLabel("搜索词条")).toBeVisible();
  // The card really sits above the native modal, within either viewport.
  expect(
    await details.evaluate((el) => {
      const r = el.getBoundingClientRect();
      return (
        r.left >= 0 &&
        r.right <= innerWidth &&
        r.top >= 0 &&
        r.bottom <= innerHeight &&
        el.contains(document.elementFromPoint(r.left + 15, r.top + 15))
      );
    }),
  ).toBe(true);
  await page.screenshot({ path: testInfo.outputPath("effect-details.png") });
  await page.keyboard.press("Escape");
  await expect(details).toHaveCount(0);
  await expect(page.getByLabel("搜索词条")).toBeVisible();
  // Keyboard focus and Enter open details; Escape dismisses only the detail card.
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(details).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("6646100");
  const growth = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "6646100" });
  if (isMobile) await longPress(page, growth.locator(".picker-row"));
  else await growth.hover();
  await expect(details).toContainText("随等级调整能力值");
  await expect(details).toContainText("集中力 -2 / 智力 +2 / 信仰 +2");
  await expect(details).toContainText("集中力 -13 / 智力 +12 / 信仰 +12");
  expect(await details.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(
    true,
  );
  await page.screenshot({
    path: testInfo.outputPath("hero-growth-details.png"),
  });
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("7090000");
  const kill = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "7090000" });
  if (isMobile) await longPress(page, kill.locator(".picker-row"));
  else await kill.hover();
  await expect(details).toContainText("不同等级可叠加");
  await expect(details).toContainText("+1.65% 或 +5%");
  await expect(details).not.toContainText("反馈");
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("7036000");
  const restore = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "7036000" });
  if (isMobile) await longPress(page, restore.locator(".picker-row"));
  else await restore.hover();
  await expect(details).toContainText("最大值的 5%");
  await expect(details).toContainText("重置连续攻击累计进度");
  await expect(details).not.toContainText("此效果持续");
  await expect(details).not.toContainText("触发周期");
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("7350000");
  const hit = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "7350000" });
  if (isMobile) await longPress(page, hit.locator(".picker-row"));
  else await hit.hover();
  await expect(details).toContainText("约 1 秒内只触发一次");
  await expect(details).toContainText("连续命中不会延长间隔");
  await expect(details).not.toContainText("1.1 秒");
  await expect(details).not.toContainText("此效果持续");
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("6820000");
  const poison = page
    .locator(".effect-choice-inspect")
    .filter({ hasText: "6820000" });
  if (isMobile) await longPress(page, poison.locator(".picker-row"));
  else await poison.hover();
  await expect(details).toContainText("中毒累积");
  await expect(details).toContainText("+52 点／次");
  await expect(details).not.toContainText("HP 损失");
  await expect(details).not.toContainText("此效果持续");
  await expect(details).not.toContainText("触发周期");
  await page.keyboard.press("Escape");
  await page.getByLabel("搜索词条").fill("999999998");
  await page.locator(".effect-choice-inspect").focus();
  await expect(details).toContainText("具体数值尚未解明");
  await page.getByLabel("搜索词条").click();
  await expect(details).toHaveCount(0);
  await page.getByRole("button", { name: "关闭", exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出存档", exact: true }).click();
  const bytes = await readFile((await (await download).path())!);
  expect(bytes.equals(Buffer.from(original))).toBe(true);
  expect(errors).toEqual([]);
});

test("read-only shop effects expose details without unlocking edits", async ({
  page,
  isMobile,
}) => {
  const session = Session.open(fixture(), "test");
  const shop = 11015;
  session.apply(0, { type: "add", id: shop, roll: fixedRoll(shop)! });
  await load(page, session.export());
  await page.locator(".relic-card").filter({ hasText: "11015" }).click();
  await expect(page.locator(".effect-cell").first()).toBeDisabled();
  if (isMobile) await longPress(page, page.locator(".effect-cell").first());
  else {
    await page.locator(".effect-cell-inspect").first().focus();
    await page.keyboard.press("Enter");
  }
  await expect(
    page.getByRole("dialog", { name: "词条详情", exact: true }),
  ).toBeVisible();
  await expect(page.locator(".effect-cell").first()).toBeDisabled();
});

test("mobile long press cancels on movement and never consumes the next short tap", async ({
  page,
  isMobile,
}) => {
  test.skip(!isMobile, "Touch gesture coverage");
  await load(page);
  await expect(page.locator(".effect-info")).toHaveCount(0);
  await page.locator(".effect-cell").first().tap();
  await page.getByLabel("搜索词条").fill("7000100");
  const row = page.locator(".picker-row").filter({ hasText: "7000100" });
  const details = page.getByRole("dialog", { name: "词条详情", exact: true });
  const box = (await row.boundingBox())!;
  const client = await page.context().newCDPSession(page);
  const point = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  await client.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: [point],
  });
  await page.waitForTimeout(100);
  await client.send("Input.dispatchTouchEvent", {
    type: "touchMove",
    touchPoints: [{ ...point, y: point.y - 35 }],
  });
  await page.waitForTimeout(550);
  await expect(details).toHaveCount(0);
  await client.send("Input.dispatchTouchEvent", {
    type: "touchEnd",
    touchPoints: [],
  });
  await client.detach();
  await expect(page.getByLabel("搜索词条")).toBeVisible();
  await longPress(page, row);
  await expect(details).toBeVisible();
  await expect(page.getByLabel("搜索词条")).toBeVisible();
  await expect(page.locator(".effect-cell").first()).toContainText("生命力");
  await details.getByRole("button", { name: "关闭词条详情" }).tap();
  await row.tap();
  await expect(page.getByLabel("搜索词条")).toHaveCount(0);
  await expect(page.locator(".effect-cell").first()).toContainText("集中力");
});
