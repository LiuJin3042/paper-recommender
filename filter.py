import json
import logging
import os
import re

from openai import OpenAI

logger = logging.getLogger(__name__)

def _build_system_prompt(research_config: dict) -> str:
    """根据研究兴趣配置动态生成系统提示词。"""
    field = research_config.get("field", "凝聚态物理")
    techniques = research_config.get("techniques", [])
    phenomena = research_config.get("phenomena", [])
    exclusions = research_config.get("exclusions", [
        "纯粹的有机材料、生物材料、高分子、催化、电池、光伏器件等通常不相关"
    ])
    inclusions = research_config.get("inclusions", [
        "涉及氧化物薄膜、钙钛矿、异质结、界面效应、离子调控等，即使不是直接用 PLD 方法，也标记为相关",
        "第一性原理计算/理论论文若研究的是相关材料体系(如钙钛矿氧化物、过渡金属氧化物等)，也标记为相关",
    ])

    lines = [
        f"你是一位{field}领域的专家。你的任务是判断一篇科学论文是否与以下研究方向相关：",
        "",
        f"**核心领域**：{field}",
    ]

    if techniques:
        lines.append("")
        lines.append("**技术方法**：")
        for t in techniques:
            lines.append(f"- {t}")

    if phenomena:
        lines.append("")
        lines.append("**感兴趣的物理现象**：")
        for p in phenomena:
            lines.append(f"- {p}")

    lines.append("")
    lines.append("请对以下论文逐一判断是否与上述方向相关。返回严格的 JSON 数组格式，每个元素包含:")
    lines.append('- "index": 论文序号 (整数)')
    lines.append('- "relevant": true 或 false')
    lines.append('- "reason": 一句中文简要说明相关或不相关的原因')

    if inclusions or exclusions:
        lines.append("")
        lines.append("注意：")
        for i, inc in enumerate(inclusions, 1):
            lines.append(f"{i}. {inc}")
        for j, exc in enumerate(exclusions, len(inclusions) + 1):
            lines.append(f"{j}. {exc}")

    return "\n".join(lines)


def build_paper_batch(papers: list, start_index: int = 0) -> str:
    """将一批论文格式化为发送给 DeepSeek 的文本。"""
    lines = []
    for i, p in enumerate(papers):
        idx = start_index + i
        abstract = p.abstract or "(摘要不可用)"
        # 截断过长的摘要
        if len(abstract) > 800:
            abstract = abstract[:800] + "..."
        lines.append(f"--- 论文 {idx} ---")
        lines.append(f"标题: {p.title}")
        lines.append(f"期刊: {p.journal_name}")
        lines.append(f"摘要: {abstract}")
        lines.append("")
    return "\n".join(lines)


def filter_papers(papers: list, deepseek_config: dict, research_config: dict | None = None) -> dict[int, tuple[bool, str]]:
    """
    使用 DeepSeek API 批量判断论文相关性。

    参数:
        papers: Paper ORM 对象列表
        deepseek_config: DeepSeek 配置 (api_key, model, base_url)
        research_config: 研究兴趣配置 (field, techniques, phenomena 等)

    返回: {paper_id: (is_relevant, reason)}
    """
    api_key = deepseek_config.get("api_key", "") or os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key or api_key == "sk-your-api-key-here":
        raise ValueError("请先在 config.yaml 或环境变量 DEEPSEEK_API_KEY 中设置 DeepSeek API Key")

    system_prompt = _build_system_prompt(research_config or {})

    client = OpenAI(api_key=api_key, base_url=deepseek_config.get("base_url", "https://api.deepseek.com/v1"))
    model = deepseek_config.get("model", "deepseek-chat")

    results: dict[int, tuple[bool, str]] = {}
    batch_size = 8

    for batch_start in range(0, len(papers), batch_size):
        batch = papers[batch_start:batch_start + batch_size]
        paper_text = build_paper_batch(batch, batch_start)

        logger.info("DeepSeek 判定第 %d~%d 篇 / 共 %d 篇", batch_start + 1, batch_start + len(batch), len(papers))

        try:
            response = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"请判断以下论文是否与我的研究方向相关，返回 JSON 数组：\n\n{paper_text}"},
                ],
                temperature=0.1,
                max_tokens=2048,
            )

            content = response.choices[0].message.content.strip()
            logger.debug("DeepSeek 原始回复: %s", content[:500])

            parsed = _parse_response(content, len(batch))
            for item in parsed:
                idx = item.get("index", -1)
                paper_idx = idx
                if 0 <= paper_idx < len(papers):
                    paper = papers[paper_idx]
                    results[paper.id] = (item.get("relevant", False), item.get("reason", ""))

        except Exception as e:
            logger.error("DeepSeek API 调用失败 (batch %d): %s", batch_start, e)
            # 失败时标记整批为未判定，保持 None 状态
            continue

    return results


def _parse_response(content: str, expected_count: int) -> list[dict]:
    """解析 DeepSeek 返回的 JSON，处理各种格式异常。"""
    # 尝试直接解析
    try:
        result = json.loads(content)
        if isinstance(result, list):
            return result
    except json.JSONDecodeError:
        pass

    # 尝试从 markdown 代码块中提取
    match = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 尝试找到最外层 JSON 数组
    match = re.search(r"\[.*\]", content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    logger.warning("无法解析 DeepSeek 回复为 JSON，原文前 500 字符: %s", content[:500])
    return []
