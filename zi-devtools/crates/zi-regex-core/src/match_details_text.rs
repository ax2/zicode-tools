use super::MatchDetails;
use anyhow::{Result, ensure};
use std::fmt::Write;

/// Metadata only: selected values remain separate full text resources, not
/// repeated/clipped inside a report. All match and selected-group ranges remain visible.
pub fn describe_match_details(
    details: &MatchDetails,
    match_index: usize,
    group_index: usize,
) -> Result<String> {
    let mut text = format!(
        "匹配明细预览：共{}条匹配，{}个捕获组（含组0）。\n原文和替换模板未修改。编号从1开始；捕获组0表示整条匹配。\n位置按UTF-8字节从0计数，结束位置不包含在区间内。\n\n全部匹配位置：\n",
        details.matches.len(),
        details.group_names.len()
    );
    for (index, span) in details.matches.iter().enumerate() {
        writeln!(
            text,
            "#{}：{}..{}（{}字节）",
            index + 1,
            span.start,
            span.end,
            span.end - span.start
        )
        .unwrap();
    }
    if details.selected_groups.is_none() {
        writeln!(
            text,
            "\n所选第{match_index}条不存在，请参考匹配总数调整编号。"
        )
        .unwrap();
    } else {
        writeln!(text, "\n第{match_index}条的全部捕获组位置：").unwrap();
    }
    for (index, name) in details.group_names.iter().enumerate() {
        write!(
            text,
            "${index}{}：",
            name.as_deref()
                .map(|name| format!("（{name}）"))
                .unwrap_or_default()
        )
        .unwrap();
        match details.selected_group(index) {
            Some(span) => writeln!(
                text,
                "{}..{}（{}字节）",
                span.start,
                span.end,
                span.end - span.start
            )
            .unwrap(),
            None => text.push_str(if details.selected_groups.is_some() {
                "未参与匹配\n"
            } else {
                "尚无所选匹配\n"
            }),
        }
    }
    if details.selected_match().is_some() {
        text.push_str("\n输出1提供所选匹配的完整原文，可预览并全选，不会截断。\n");
        if details.selected_group_exists(group_index) {
            writeln!(
                text,
                "输出2提供捕获组{group_index}的完整文本；未参与匹配时为空，状态以上方位置记录为准。"
            )
            .unwrap();
        } else {
            writeln!(
                text,
                "捕获组{group_index}不存在，请参考上方编号调整；不会以其他组替代。"
            )
            .unwrap();
        }
    }
    text.push_str("\n复核后选择“Replacement preview”并显式执行，才能生成完整替换结果。\n");
    ensure!(text.len() <= 224 * 1024, "匹配明细元数据超出预算");
    Ok(text)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn maximal_group_and_match_domains_fit_the_report_without_truncation() {
        let details = crate::inspect_matches(&"()".repeat(2048), &"x".repeat(999), 1000).unwrap();
        let report = describe_match_details(&details, 1000, 2048).unwrap();
        assert!(report.contains("共1000条匹配，2049个捕获组"));
        assert!(report.contains("#1000：999..999"));
        assert!(report.contains("$2048：999..999"));
        assert!(report.len() < 224 * 1024);
        assert!(!report.contains("仅展示"));
    }
}
