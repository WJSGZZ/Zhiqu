# 学生档案：结构、修改与历史

## 文件

| 位置 | 内容 | 谁写 |
|---|---|---|
| `<档案文件夹>/档案/当前.json` | 当前生效的档案 | 只由 `archive.py` 写 |
| `档案/历史/v0000.json …` | 每次写入后的完整快照 | 只由 `archive.py` 写 |
| `档案/修改记录.jsonl` | 建档、建议、确认、拒绝、恢复，一行一条，只追加 | 只由 `archive.py` 写 |
| `档案/问卷/` | 问卷导出的原样 JSON | 学生或助手放入 |
| `档案/原件/` | 简历、成绩单等原文件 | 学生或助手放入 |
| `<档案文件夹>/.zhiqu/archive.json` | 档案格式版本、建档时间、人设版本 | `init` 写 |

## 一条信息的写法

```json
"city_first": {
  "value": "南京",
  "kind": "preference",
  "source": {"type": "chat", "quote": "最好还是留在南京", "date": "2026-12-20"},
  "since_version": 12,
  "proposal": "P0031"
}
```

- 字段名尽量沿用问卷的稳定题号（`grade`、`major`、`city_first` 等，见问卷导出 JSON 的 `id`）；问卷之外的新信息用 `x_` 开头，例如 `x_family_support_years`。
- `kind`：`fact` 事实、`preference` 偏好、`constraint` 约束、`self_judgment` 本人判断。“我觉得我只适合考编”是本人判断，不是事实。
- `source.type`：`chat` 对话、`questionnaire` 问卷、`resume` 简历、`document` 其他原件。`quote` 必须是本人原话或原文件里的原句。
- 未知、拒答就不写这个字段，或写本人原话（如“还没想好”），不填猜测值。

## 修改流程

```bash
python3 scripts/archive.py propose --field city_first --value "南京" --kind preference \
  --quote "最好还是留在南京" --reason "城市偏好变了"
# 念给学生听，他同意后：
python3 scripts/archive.py accept P0031 --confirm "对，就这样改"
```

一句话牵动几处时，写一个列表文件一次提：

```json
[{"field": "x_family_support_years", "value": "1 年", "kind": "constraint", "quote": "家里只能再支持我一年"},
 {"field": "earning_year", "value": "2027 年", "kind": "constraint", "quote": "家里只能再支持我一年"}]
```

```bash
python3 scripts/archive.py propose --changes changes.json --reason "家里支持年限"
```

删除一项用 `--unset`，同样要附原话。

**脚本会拒绝**：没有原话；没标信息类型；新值和旧值一样；提建议之后档案已被别的确认改过（要按现在的档案重提）；没有记下本人同意的原话就写入。

## 恢复与检查

- `history [--field F]` 看某项怎么变过来的；`show` 看当前档案。
- `restore v0010 --confirm "本人原话"`：把档案恢复成第 10 版，作为新的一版写入，历史全部保留。
- `audit`：核对当前档案与最新快照、快照与记录里的指纹、每版是否有本人同意的原话、每项是否有出处，并提示待确认的建议和人设新版本。档案被绕过脚本直接改过，这里会报错。

## “确认”靠什么保证

脚本证明不了“本人真的点了头”。所以：人设要求先问再写并记原话；`audit` 能查出绕过脚本的改动；在 Claude Code 里，`init` 写的 `<档案文件夹>/.claude/settings.json` 让写入档案的命令每次都弹出批准框，由学生亲手点。其他 AI 助手只有前两层。
