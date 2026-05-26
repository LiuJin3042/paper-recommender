# 📚 文献推送器 (Paper Recommender)

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/GUI-Streamlit-FF4B4B)](https://streamlit.io/)
[![License](https://img.shields.io/badge/license-GPLv3-blue)](LICENSE)

> 从 Nature、Science、PRL 等顶级期刊自动抓取最新论文，使用 DeepSeek AI 判断与你研究领域的相关性，生成推荐报告。
>
> Automatically fetch the latest papers from top journals, filter by your research interests using DeepSeek AI, and generate personalized reading recommendations.

---

## ✨ 功能 (Features)

- **多期刊抓取** — 通过 CrossRef API（免费，无需 API Key）覆盖 12+ 个主流期刊，按 ISSN + 日期范围获取最新论文标题和摘要
- **AI 相关性判定** — 调用 DeepSeek API，根据你自定义的研究兴趣，批量判断论文是否值得阅读，附带中文理由
- **Markdown 报告** — 自动生成按期刊分组的推荐报告，支持 `~下标~`、`*斜体*` 等格式化
- **SQLite 数据库** — 按 DOI 去重，记录抓取日志，避免重复查询
- **Streamlit GUI** — 可视化界面：抓取控制、论文浏览、期刊管理、研究兴趣编辑
- **易于扩展** — 在 YAML 配置中加一行 ISSN 即可添加新期刊；`BaseFetcher` 抽象类支持接入其他数据源（RSS、ArXiv API 等）

---

## 📸 界面预览 (Screenshot)

```
┌────────────────────────────────────────────────────────────┐
│  📚 文献推送器                        [侧边栏]              │
│  ┌─ 📄 推荐报告 ── 📚 论文数据库 ── 📰 期刊管理 ─┐        │
│  │                                                    │    │
│  │  ### [Tunable symmetry breaking in ...]            │    │
│  │  **作者**: Sun Zeliang, Ye Gaihua ...              │    │
│  │  > 🏷 研究莫尔磁体中的对称性破缺...               │    │
│  │                                                    │    │
│  │  ### [Cavity quantum electrodynamics ...]          │    │
│  │  **摘要**: Controlling quantum phases ...          │    │
│  │  > 🏷 研究量子霍尔条纹的腔QED调控...               │    │
│  └────────────────────────────────────────────────────┘    │
└────────────────────────────────────────────────────────────┘
```

---

## 🚀 快速开始 (Quick Start)

### 1. 克隆并安装

```bash
git clone https://github.com/your-username/paper-recommender.git
cd paper-recommender
pip install -r requirements.txt
```

### 2. 配置

```bash
cp config.example.yaml config.yaml
```

编辑 `config.yaml`，填入你的 [DeepSeek API Key](https://platform.deepseek.com/api_keys)：

```yaml
deepseek:
  api_key: "sk-xxxxxxxxxxxxxxxx"
```

也可以通过环境变量设置：`export DEEPSEEK_API_KEY="sk-xxx"`

### 3. 运行

**命令行模式：**

```bash
# 抓取所有期刊近 14 天的论文，AI 过滤，生成报告
python main.py

# 仅抓取指定期刊，最近 30 天
python main.py --journals "Nature Physics,PRL" --days 30

# 列出已配置的期刊
python main.py --list-journals

# 交互式添加新期刊
python main.py --add-journal
```

**GUI 模式：**

```bash
streamlit run app.py
# 浏览器打开 http://localhost:8501
```

---

## ⚙️ 配置说明 (Configuration)

`config.yaml` 包含三个核心配置块：

### 研究兴趣 (`research_interests`)

这是传给 DeepSeek 的提示词来源，直接影响论文筛选结果：

```yaml
research_interests:
  field: "表面物理与凝聚态物理"
  techniques:
    - "脉冲激光沉积 (PLD)"
    - "单晶薄膜生长"
    - "氧离子/氢离子调控"
  phenomena:
    - "磁性/自旋电子学"
    - "超导"
    - "金属-绝缘体相变"
  inclusions:   # 额外包含条件（可选）
    - "涉及钙钛矿氧化物 DFT 计算也标记为相关"
  exclusions:   # 排除条件（可选）
    - "纯粹有机材料、光伏器件通常不相关"
```

### 期刊列表 (`journals`)

```yaml
journals:
  - name: "Nature Physics"
    issn: "1745-2473"
    enabled: true              # false 则跳过该期刊
```

预配置了 12 个期刊：Nature (主刊+4子刊)、Science、Advanced Materials、PRL/PRB、Nano Letters、ACS Nano 等。

### 抓取参数 (`fetch`)

```yaml
fetch:
  lookback_days: 14            # 默认回溯天数
  max_papers_per_journal: 50   # 每个期刊最多抓取篇数
```

---

## 📖 使用指南 (Usage)

### CLI 命令参考

| 命令 | 说明 |
|------|------|
| `python main.py` | 抓取所有启用期刊 → AI 过滤 → 生成报告 |
| `python main.py -j "Nature,Science"` | 仅抓取指定期刊 |
| `python main.py -d 7` | 回溯 7 天 |
| `python main.py --no-filter` | 仅抓取，不调用 AI |
| `python main.py --list-journals` | 列出配置的期刊 |
| `python main.py --add-journal` | 交互添加新期刊 |

### GUI 功能

```
streamlit run app.py
```

- **推荐报告** — 按期刊筛选，Markdown 渲染，摘要展开/折叠
- **论文数据库** — 标题/DOI 搜索，相关性/期刊过滤，分页浏览，点击看详情
- **期刊管理** — 一键启用/禁用，删除期刊，添加新期刊（ISSN 格式校验）
- **侧边栏** — API Key 管理，抓取参数设置，研究兴趣实时编辑

---

## 🏗 架构 (Architecture)

```
get_paper/
├── config.example.yaml       # 配置模板
├── requirements.txt
├── main.py                   # CLI 入口
├── app.py                    # Streamlit GUI (550 行)
├── filter.py                 # DeepSeek 批量判定 + 提示词生成
├── report.py                 # Markdown 报告生成
├── utils.py                  # 日志配置
├── db/
│   ├── models.py             # SQLAlchemy ORM (Journal / FetchLog / Paper)
│   └── operations.py         # CRUD 操作
├── fetchers/
│   ├── base.py               # 抽象基类（可扩展 RSS、ArXiv 等）
│   └── crossref.py           # CrossRef API 实现
└── reports/                  # 生成的报告 (.md)
```

### 数据流

```
config.yaml ──→ Journals ──→ CrossRef API ──→ Papers (SQLite)
                                                   │
                     ┌─────────────────────────────┘
                     ▼
              DeepSeek API ──→ 判定结果 ──→ 推荐报告
```

### 数据库表

| 表 | 用途 |
|----|------|
| `journals` | 期刊名称、ISSN、启用状态 |
| `fetch_logs` | 每次抓取的时间范围和论文数 |
| `papers` | 论文元数据 + DOI 去重 + 相关性判定结果 |

---

## ➕ 添加新期刊 (Adding Journals)

### 方式 1：编辑配置文件

在 `config.yaml` 的 `journals` 列表中添加：

```yaml
  - name: "Nature Electronics"
    issn: "2520-1131"
    enabled: true
```

ISSN 可从期刊官网或 [CrossRef](https://search.crossref.org/) 查找。

### 方式 2：GUI 添加

打开 GUI → 「📰 期刊管理」标签页 → 填写名称和 ISSN → 点击添加。

### 方式 3：CLI 交互添加

```bash
python main.py --add-journal
```

### 添加自定义数据源

继承 `fetchers/base.py` 中的 `BaseFetcher`，实现 `fetch()` 方法即可接入其他来源（ArXiv API、Semantic Scholar、RSS feed 等）。

---

## 🔧 依赖 (Requirements)

```
Python >= 3.10
sqlalchemy >= 2.0      # ORM
openai >= 1.0           # DeepSeek API (兼容 OpenAI SDK)
pyyaml >= 6.0           # 配置文件
requests >= 2.31        # CrossRef HTTP 请求
rich >= 13.0            # CLI 美化输出
streamlit >= 1.28       # GUI
pandas >= 2.0           # GUI 数据表格
```

---

## 📄 许可 (License)

GNU General Public License v3.0 — 详见 [LICENSE](LICENSE)

---

## ⚠️ 注意事项

- **API Key 安全**: `config.yaml` 包含 DeepSeek API Key，已被 `.gitignore` 排除。发布前请确认未提交真实密钥。
- **CrossRef 速率限制**: 每次请求间隔 0.3 秒，请合理使用公共 API。
- **摘要覆盖**: CrossRef 并不总是包含摘要（取决于期刊政策），此时仅根据标题判定。
- **DeepSeek 费用**: 每篇论文约消耗 50–100 tokens（判定 + 理由），580 篇论文约消耗 30k–60k tokens。
