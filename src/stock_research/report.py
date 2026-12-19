import csv
import json
import platform
from statistics import mean, median

import duckdb

from .backtest import INITIAL_CASH, STRATEGIES, performance
from .data import TAIPEI, code_version, publish
from .market import ALERT_LOSS, LOOKAHEAD, TARGETS, raw_pressures


def percent(value):
    return "資料不足" if value is None else f"{value:+.2%}"


def card_context(row, states):
    local, external, google = states
    raw_local, raw_external, _ = raw_pressures(row)
    target = TARGETS.get(external)
    if target is None:
        decision = "資料不足，暫不給新部位建議"
    else:
        decision = f"股票目標部位 **{target:.0%}**"
        if target == 0:
            decision += "（可建議暫時清倉，實際成交另計）"
    contribution = "資料不足"
    if raw_external is not None:
        contribution = "當日壓力上調一級" if raw_external > raw_local else "未抬高當日壓力"
    return {
        "local": local,
        "external": external,
        "google": google,
        "raw_local": raw_local,
        "raw_external": raw_external,
        "target": target,
        "decision": decision,
        "contribution": contribution,
    }


def risk_card(row, states, snapshot_id, *, companies=None, company_id=None, evidence_id=None, stress_entry=None):
    context = card_context(row, states)
    local, external, google = context["local"], context["external"], context["google"]
    target = context["target"]
    decision = context["decision"]
    contribution = context["contribution"]
    sox_date = str(row.sox_day) if row.fresh_sox else "無近期資料"
    lines = [
        f"# 台股市場風險卡｜{row.day}",
        "",
        f"- 決策時點：{row.decision_at.astimezone(TAIPEI):%Y-%m-%d %H:%M %Z}",
        f"- 研究狀態：**{external or '資料不足'}**；{decision}",
        f"- 對照：只看台股「{local or '資料不足'}」，費半深跌規則「{google or '資料不足'}」。",
        f"- 台股：前收距近 60 日高點 {percent(row.market_drawdown)}"
        f"；在 60 日均線下：{_answer(row.market_below_ma)}。",
        f"- 費半：最近可用收盤 {sox_date}；近五日 {percent(row.sox_five_day if row.fresh_sox else None)}"
        f"；較前一台股決策新增的美股報酬 {percent(row.new_sox_return) if row.new_sox_return is not None else '無新觀察或資料不足'}。",
        f"- 費半對原始訊號：{contribution}。修復及復倉另須符合連續觀察條件。",
        f"- 下次覆核：下一個台股交易日 08:30。資料快照：`{snapshot_id[:16]}`。",
        "",
        "市場狀態由台股及費半的固定規則重播。法人與信用因子尚未納入市場模型。",
    ]
    if companies is not None:
        lines.extend(company_risk_section(companies, company_id, evidence_id))
        if stress_entry:
            lines.extend(company_recovery_section(companies, stress_entry))
    return "\n".join(lines) + "\n"


def company_risk_section(companies, company_id, evidence_id):
    lines = [
        "",
        "## 個股風險因子卡｜觀察名單",
        "",
        f"- 個股行情快照：`{company_id[:16]}`；程式：`{code_version()[:16]}`；覆核證據："
        + (f"`{evidence_id[:16]}`。" if evidence_id else "未提供。"),
        "- 股價情境：台股 −3%、費半 −5%，用盤前已知的近 60 個台股交易日估計兩項敏感度。"
        "分項是控制另一指數後的歷史關聯。這是固定情境的敏感度試算，不是當日跌幅或崩盤機率預測。",
        "- 營運衝擊與財務承受力使用附來源的人工覆核；財務承受力「高」代表緩衝較強。",
        "- 個股評估供觀察，市場持股上限仍適用；跌後買價與復倉排序須另行重估。",
    ]
    for card in companies:
        price = card.price
        ratio = "資料不足" if price.liquidity_ratio is None else f"{price.liquidity_ratio:.2f} 倍"
        turnover = "資料不足" if price.turnover_5d is None else f"NT${price.turnover_5d:,.0f}"
        lines.extend([
            "",
            f"### {card.code}",
            "",
            f"- **股價／流動性壓力：{price.rating}**。情境變動 {percent(price.shock_return)}"
            f"（台股 {percent(price.market_impact)}、費半 {percent(price.sox_impact)}；"
            f"{price.pairs} 筆有效配對）。",
            f"- 近 5 日成交額中位數：{turnover}，為再前 20 日的 {ratio}；近 20 日相對台股表現："
            f"{percent(price.relative_return)}。",
        ])
        for axis in ("營運衝擊", "財務承受力"):
            matching = [(item, stale) for item, stale in card.evidence if item.axis == axis]
            if not matching:
                lines.append(f"- **{axis}：未知**。沒有在決策前可用的覆核紀錄。")
            for item, stale in matching:
                rating = "未知（證據逾期）" if stale else item.rating
                lines.append(f"- **{axis}／{item.factor}：{rating}**。{item.note}"
                             f"（[來源]({item.source})，{item.published_on}）")
    return lines


def company_recovery_section(companies, stress_entry):
    lines = [
        "",
        f"## 修復觀察｜最近一次最高風險起日 {stress_entry}",
        "",
        "以該次最高風險起日前一日收盤為基準，按已公布的日資料累算，截止決策日前收。"
        "股價反彈只代表價格修復；是否復倉仍須複核營運及壓力估值。",
        "",
        "| 代號 | 至前收累計 | 最低點相對起點 | 從低點反彈 | 同期相對台股 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for card in companies:
        r = card.recovery
        if r is None:
            lines.append(f"| {card.code} | 資料不足 | — | — | — |")
        else:
            lines.append(f"| {card.code} | {percent(r.stress_return)} | {percent(r.worst_from_start)} | "
                         f"{percent(r.rebound)} | {percent(r.relative_return)} |")
    return lines


def _answer(value):
    if value is None:
        return "資料不足"
    return "是" if value else "否"


def alert_statistics(days, states, labels, start, stop):
    positions = {row.day: index for index, row in enumerate(days)}
    results = {}
    for index, name in enumerate(("local", "sox", "google")):
        eligible = [day for day in labels
                    if start <= day <= stop and all(state is not None for state in states[day][:2])
                    and states[day][index] is not None]
        alerted = [day for day in eligible if states[day][index] in ("升溫", "最高風險")]
        hit = [day for day in alerted if labels[day] is not None]
        leads = [positions[labels[day]] - positions[day] for day in hit]
        results[name] = {
            "days": len(eligible), "stress_days": sum(labels[day] is not None for day in eligible),
            "alerts": len(alerted), "hits": len(hit), "median_lead": median(leads) if leads else None,
        }
    return results


def gap_statistics(days):
    # 以台股開盤前新增的費半報酬作描述性分組；不用當日開盤價建訊號。
    available = [row for row in days if row.previous_close and row.new_sox_return is not None]
    downside = [row for row in available if row.new_sox_return <= -0.03]
    others = [row for row in available if row.new_sox_return > -0.03]
    return [
        (label, len(rows), mean(row.market_open / row.previous_close - 1 for row in rows),
         mean(row.market_close / row.market_open - 1 for row in rows))
        for label, rows in (("費半新增報酬 ≤ −3%", downside), ("其餘有新美股資料", others))
        if rows
    ]


def make_summary(days, states, labels, results, start, stop, delay, snapshot_id):
    lines = [
        f"# 台股市場風險實驗｜{start} 至 {stop}",
        "",
        f"執行延遲：{delay} 個台股交易日。快照：`{snapshot_id[:16]}`。"
        "下表是固定規則的驗證結果；尚未進行最後封存期測試。",
        "",
        "| 策略 | 成本後報酬 | 最大回撤 | 平均持股 | 換手合計 | 成交日 | 空倉日 | 總交易成本 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, rows in results.items():
        m = performance(rows)
        lines.append(
            f"| {STRATEGIES[name]} | {m['return']:+.2%} | {m['max_drawdown']:.2%} | "
            f"{m['average_exposure']:.2%} | {m['turnover']:.2%} | {m['trades']} | "
            f"{m['cash_days']} | NT${m['cost']:,.0f} |"
        )
    lines.extend([
        "",
        "## 每年成本後報酬",
        "",
        "| 年 | " + " | ".join(STRATEGIES.values()) + " |",
        "| --- |" + " ---: |" * len(STRATEGIES),
    ])
    yearly_returns = {}
    for name, rows in results.items():
        last_equity = INITIAL_CASH
        for year in sorted({row.day.year for row in rows}):
            equity = next(row.equity for row in reversed(rows) if row.day.year == year)
            yearly_returns.setdefault(year, []).append(percent(equity / last_equity - 1))
            last_equity = equity
    for year, values in yearly_returns.items():
        lines.append(f"| {year} | " + " | ".join(values) + " |")
    lines.extend([
        "",
        "## 預警標籤診斷",
        "",
        f"用未來 {LOOKAHEAD} 個交易日（含當日）比前收下跌至少 {ALERT_LOSS:.0%} 的加權報酬指數標籤。"
        "預警指升溫或最高風險。此處以每天計數，重疊觀察窗並非獨立危機；0 日提前代表只在當日觸及前給出訊號，未必趕得上開盤。",
        "",
        "| 策略 | 可比較日 | 有壓力標籤日 | 預警日 | 命中 | 誤報 | 漏報 | 命中至首次觸及中位數 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for name, m in alert_statistics(days, states, labels, start, stop).items():
        lead = m["median_lead"]
        lines.append(
            f"| {STRATEGIES[name]} | {m['days']} | {m['stress_days']} | {m['alerts']} | {m['hits']} | "
            f"{m['alerts'] - m['hits']} | {m['stress_days'] - m['hits']} | {lead if lead is not None else '—'} |"
        )
    lines.extend([
        "",
        "## 外部衝擊在開盤前後",
        "",
        "| 分組 | 交易日 | 前收至開盤平均 | 開盤至收盤平均 |",
        "| --- | ---: | ---: | ---: |",
    ])
    for label, n, gap, after in gap_statistics([row for row in days if start <= row.day <= stop]):
        lines.append(f"| {label} | {n} | {percent(gap)} | {percent(after)} |")
    lines.extend([
        "",
        "這是描述性比較，且不含美股沒有新收盤的決策日。「費半新增報酬」為相鄰兩次台股決策時"
        "最新可知的費半收盤差，可能累計多個美股交易日。成交獲益仍以 0050 策略與基準比較為準。",
        "",
        "資料與成交假設見 `README.md` 的實驗規格。此實驗只用 0050 當可交易的大盤代理。",
    ])
    return "\n".join(lines) + "\n"


def write_reports(output, days, states, labels, results, start, stop, delay, snapshot_id):
    if not results["passive"]:
        raise ValueError("回測期間沒有台股交易日")
    by_day = {row.day: row for row in days if start <= row.day <= stop}
    positions = {row.day: index for index, row in enumerate(days)}

    def write(directory):
        summary = make_summary(days, states, labels, results, start, stop, delay, snapshot_id)
        (directory / "summary.md").write_text(summary)
        run = {
            "snapshot_manifest_sha256": snapshot_id, "build_sha256": code_version(),
            "start": str(start), "end": str(stop), "execution_delay": delay,
            "initial_cash_twd": INITIAL_CASH, "python": platform.python_version(),
            "duckdb": duckdb.__version__,
        }
        (directory / "run.json").write_text(json.dumps(run, indent=2) + "\n")
        with (directory / "daily.csv").open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([
                "day", "strategy", "decision_day_used", "decision_state_used", "execution_target",
                "current_sox_observation_day", "current_sox_return_since_previous_decision",
                "market_open_gap", "market_post_open_return", "stress_label_first_hit",
                "shares", "cash_twd", "dividend_receivable_twd", "equity_twd",
                "actual_exposure", "turnover", "trade_shares", "trade_gross_twd", "transaction_cost_twd",
                "execution_status",
            ])
            for name, rows in results.items():
                for row in rows:
                    observed = by_day[row.day]
                    hit = labels.get(row.day)
                    decision_index = positions[row.day] - (0 if name == "passive" else delay)
                    writer.writerow([
                        row.day, name, days[decision_index].day if decision_index >= 0 else None,
                        row.state, row.target, observed.sox_day,
                        observed.new_sox_return,
                        observed.market_open / observed.previous_close - 1 if observed.previous_close else None,
                        observed.market_close / observed.market_open - 1,
                        hit if hit else ("none" if row.day in labels else "unobserved"),
                        row.shares, round(row.cash, 4), round(row.receivable, 4), round(row.equity, 4),
                        row.exposure, row.turnover, row.trade.shares, round(row.trade.gross, 4),
                        round(row.trade.cost, 4), row.trade.status,
                    ])

    publish(output, write)
