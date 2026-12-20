import argparse
import json
from datetime import date, datetime, time
from pathlib import Path

import duckdb

from .account_replay import read_orders, replay_orders
from .backtest import simulate
from .company_data import (
    read_companies, read_company_actions, read_liquidity_observations, stock_code, sync_companies,
)
from .company_risk import company_cards, last_stress_entry, read_evidence
from .corporate_actions import apply_actions, parse_actions, parse_positions
from .costs import COST_MODELS, LEGACY, cost_model
from .daily import DEFAULT_LOOKBACK_DAYS, DEFAULT_STOCKS, daily_run
from .data import TAIPEI, digest, read_snapshot, sync
from .display import build_display, write_display
from .market import decisions, market_days, stress_labels
from .observatory import (
    build_observatory, load_market_series, load_series, read_watchlist, write_observatory,
)
from .pit_cases import case_as_of, sync_cases
from .pit_screen import read_listings, screen_cases, summarize_screen
from .report import risk_card, write_reports
from .panel import eligibility, group_exposure, read_panel
from .selection_replay import calendar_performance, etf_baseline, performance, replay_baseline
from .panel_build import build_panel, write_panel


def arguments():
    parser = argparse.ArgumentParser(description="可重播的台股風險研究")
    commands = parser.add_subparsers(dest="command", required=True)
    fetch = commands.add_parser("sync", help="下載行情、公司行動和可選的證交所比對樣本")
    fetch.add_argument("--start", type=date.fromisoformat, required=True)
    fetch.add_argument("--end", type=date.fromisoformat, required=True)
    fetch.add_argument("--audit-month", action="append", default=[], metavar="YYYY-MM")
    fetch.add_argument("--output", type=Path, required=True)
    company = commands.add_parser("sync-companies", help="建立歷史觀察股行情與公司行動快照")
    company.add_argument("--snapshot", type=Path, required=True)
    company.add_argument("--stock", action="append", required=True)
    company.add_argument("--start", type=date.fromisoformat, required=True)
    company.add_argument("--end", type=date.fromisoformat, required=True)
    company.add_argument("--output", type=Path, required=True)
    panel = commands.add_parser("build-panel", help="依證交所成交額建立分層面板")
    panel.add_argument("--snapshot", type=Path, required=True)
    panel.add_argument("--date", type=date.fromisoformat, required=True)
    panel.add_argument("--lookback", type=int, default=20)
    panel.add_argument("--per-industry", type=int, default=3)
    panel.add_argument("--min-turnover", type=float, default=50_000_000)
    panel.add_argument("--output", type=Path, required=True)
    backtest = commands.add_parser("backtest", help="比較台股基準與加入費半的策略")
    backtest.add_argument("--snapshot", type=Path, required=True)
    backtest.add_argument("--start", type=date.fromisoformat, required=True)
    backtest.add_argument("--end", type=date.fromisoformat, required=True)
    backtest.add_argument("--output", type=Path, required=True)
    backtest.add_argument("--delay", type=int, choices=(0, 1), default=0)
    card = commands.add_parser("card", help="重播指定台股交易日盤前的風險卡")
    card.add_argument("--snapshot", type=Path, required=True)
    card.add_argument("--date", type=date.fromisoformat, required=True)
    card.add_argument("--companies", type=Path)
    card.add_argument("--stock", action="append", default=[])
    card.add_argument("--evidence", type=Path)
    display = commands.add_parser("display", help="用既有快照產生展示版單一頁面")
    display.add_argument("--snapshot", type=Path, required=True)
    display.add_argument("--date", type=date.fromisoformat, action="append", required=True)
    display.add_argument("--companies", type=Path)
    display.add_argument("--stock", action="append", default=[])
    display.add_argument("--evidence", type=Path)
    display.add_argument("--output", type=Path, required=True)
    observe = commands.add_parser(
        "observe", help="產生台股觀察室唯讀互動頁（點股詳情、收盤走勢、就地名詞說明）",
    )
    observe.add_argument("--snapshot", type=Path, required=True)
    observe.add_argument("--date", type=date.fromisoformat, action="append", required=True)
    observe.add_argument("--companies", type=Path)
    observe.add_argument("--stock", action="append", default=[])
    observe.add_argument("--evidence", type=Path)
    observe.add_argument("--name", action="append", default=[], metavar="代號=公司名")
    observe.add_argument(
        "--watchlist", type=Path,
        help="觀察清單 CSV（code,name,group,segment,my_watchlist）；檔案即觀察範圍，my_watchlist 標預設自選",
    )
    observe.add_argument("--output", type=Path, required=True)
    daily = commands.add_parser(
        "daily", help="D1 每日盤前運行：擷取新資料、檢查截止、產生頁面並寫入前瞻帳本",
    )
    daily.add_argument(
        "--date", type=date.fromisoformat,
        help="決策日（預設：現在時間的下一個可運行台股交易日）",
    )
    daily.add_argument("--stock", action="append", default=[], help="觀察股，預設 1216、2330")
    daily.add_argument("--evidence", type=Path)
    daily.add_argument("--snapshot-root", type=Path, default=Path("data/daily"))
    daily.add_argument("--ledger-dir", type=Path, default=Path("data/forward-ledger"))
    daily.add_argument("--lookback-days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    daily.add_argument("--output", type=Path, required=True)
    cases = commands.add_parser("sync-pit-cases", help="建立人工覆核具名案例快照")
    cases.add_argument("--facts", type=Path, required=True)
    cases.add_argument("--events", type=Path, required=True)
    cases.add_argument("--output", type=Path, required=True)
    case = commands.add_parser("pit-case", help="重播具名案例的已知證據")
    case.add_argument("--cases", type=Path, required=True)
    case.add_argument("--stock", required=True)
    case.add_argument("--at", type=datetime.fromisoformat, required=True)
    convert = commands.add_parser("convert-case", help="重播具名公司行動的持股轉換")
    convert.add_argument("--cases", type=Path, required=True)
    convert.add_argument("--at", type=datetime.fromisoformat, required=True)
    convert.add_argument("--position", action="append", required=True, metavar="代號=股數")
    account = commands.add_parser("account-replay", help="重播明確委託的帳戶成本與容量")
    account.add_argument("--snapshot", type=Path, required=True)
    account.add_argument("--companies", type=Path, required=True)
    account.add_argument("--orders", type=Path)
    account.add_argument("--start", type=date.fromisoformat)
    account.add_argument("--end", type=date.fromisoformat)
    account.add_argument("--cases", type=Path)
    account.add_argument("--position", action="append", default=[], metavar="代號=股數")
    account.add_argument("--initial-cash", type=float, required=True)
    account.add_argument("--lookback", type=int, required=True)
    account.add_argument("--fraction", type=float, default=0.01)
    account.add_argument(
        "--cost-model", choices=tuple(COST_MODELS), default=None,
        help="明確證券別成本模型；未指定時沿用 legacy 以重現舊報告",
    )
    baseline = commands.add_parser("baseline-replay", help="重播具名池或分層面板的等權／動能功能基準")
    baseline.add_argument("--snapshot", type=Path, required=True)
    baseline.add_argument("--companies", type=Path, required=True)
    baseline.add_argument("--pool", action="append", default=[], metavar="代號")
    baseline.add_argument("--panel", type=Path, help="分層面板 CSV（code,name,group,segment）")
    baseline.add_argument("--min-turnover", type=float, default=50_000_000,
                          help="面板資格門檻：起始日前 20 日中位成交額")
    baseline.add_argument("--start", type=date.fromisoformat, required=True)
    baseline.add_argument("--end", type=date.fromisoformat, required=True)
    baseline.add_argument("--weight", choices=("equal", "momentum"), default="equal")
    baseline.add_argument("--top", type=int, default=1)
    baseline.add_argument("--momentum-lookback", type=int, default=60)
    baseline.add_argument("--liquidity-lookback", type=int, default=20)
    baseline.add_argument("--fraction", type=float, default=0.01)
    baseline.add_argument("--schedule", choices=("monthly", "none"), default="monthly")
    baseline.add_argument("--initial-cash", type=float, default=1_000_000)
    baseline.add_argument("--cases", type=Path)
    baseline.add_argument(
        "--cost-model", choices=tuple(COST_MODELS), default=None,
        help="明確證券別成本模型；未指定時沿用 legacy 以重現舊報告",
    )
    screen = commands.add_parser("screen-pit-cases", help="篩選具名案例並說明排除原因")
    screen.add_argument("--snapshot", type=Path, required=True)
    screen.add_argument("--companies", type=Path, required=True)
    screen.add_argument("--listings", type=Path, required=True)
    screen.add_argument("--cases", type=Path, help="具名事件快照；不代表事件完整")
    screen.add_argument("--stock", action="append", required=True)
    screen.add_argument("--at", type=datetime.fromisoformat, required=True)
    screen.add_argument("--lookback", type=int, required=True)
    screen.add_argument("--min-turnover", type=float, required=True)
    screen.add_argument("--min-ratio", type=float, required=True)
    return parser


def _display_payload(args, db, days, states, manifest, snapshot_id):
    requested_dates = sorted(set(args.date))
    observed_days = {row.day for row in days}
    missing_dates = [day for day in requested_dates if day not in observed_days]
    if missing_dates:
        raise ValueError(f"快照沒有此台股交易日：{missing_dates[0]}")
    company_manifest, company_id, cards_by_date = None, None, {}
    evidence, evidence_id = [], None
    if args.companies:
        company_manifest, company_id = read_companies(args.companies, snapshot_id, db)
        codes = sorted({stock_code(code) for code in args.stock}) or sorted(
            company_manifest["coverage"]
        )
        if not set(codes) <= company_manifest["coverage"].keys():
            raise ValueError("至少一個指定個股沒有在個股快照內")
        if not all(
            date.fromisoformat(company_manifest["start"]) <= day
            <= date.fromisoformat(company_manifest["end"])
            for day in requested_dates
        ):
            raise ValueError("決策日期須落在個股快照範圍內")
        evidence, evidence_id = read_evidence(args.evidence)
        for day in requested_dates:
            stress_entry = (
                last_stress_entry(days, states, day)
                if states[day][1] == "修復" else None
            )
            cards_by_date[day] = company_cards(
                db, days, day, codes, evidence, stress_entry=stress_entry,
            )
    elif args.stock or args.evidence:
        raise ValueError("--stock 與 --evidence 須搭配 --companies")
    stress_by_date = {
        day: (
            last_stress_entry(days, states, day)
            if states[day][1] == "修復" else None
        )
        for day in requested_dates
    }
    return build_display(
        days, states, requested_dates, snapshot_id,
        market_manifest=manifest,
        cards_by_date=cards_by_date,
        company_id=company_id, company_manifest=company_manifest,
        evidence_id=evidence_id, evidence_count=len(evidence),
        evidence_source=str(args.evidence) if args.evidence else None,
        stress_by_date=stress_by_date,
        inputs={
            "market_snapshot": str(args.snapshot),
            "company_snapshot": str(args.companies) if args.companies else None,
            "evidence": str(args.evidence) if args.evidence else None,
        },
    )


def run(args):
    if args.command == "daily":
        summary = daily_run(
            output=args.output,
            snapshot_root=args.snapshot_root,
            ledger_dir=args.ledger_dir,
            decision_day=args.date,
            stocks=args.stock or list(DEFAULT_STOCKS),
            evidence=args.evidence,
            lookback_days=args.lookback_days,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    if args.command == "sync-pit-cases":
        sync_cases(args.facts, args.events, args.output)
        print(f"已建立具名案例快照：{args.output}")
        return
    if args.command == "pit-case":
        print(json.dumps(case_as_of(args.cases, stock_code(args.stock), args.at),
                         ensure_ascii=False, indent=2))
        return
    if args.command == "convert-case":
        positions = parse_positions(args.position)
        events = []
        for code in positions:
            events.extend(case_as_of(args.cases, code, args.at)["events"])
        output, details = apply_actions(positions, parse_actions(events), args.at)
        print(json.dumps({
            "scope": "具名公司行動重播；非交易、非損益、非完整持股池",
            "snapshot_sha256": case_as_of(args.cases, next(iter(positions)), args.at)[
                "snapshot_sha256"
            ],
            "decision_at": args.at.isoformat(),
            "input_positions": positions,
            "output_positions": output,
            **details,
            "limitations": [
                "only reviewed named actions; missing action data is not proof of no action",
                "no price, cash, fees, taxes, odd lots or trading simulation",
            ],
        }, ensure_ascii=False, indent=2))
        return
    if args.command == "sync":
        sync(args.start, args.end, sorted(set(args.audit_month)), args.output)
        print(f"已建立資料快照：{args.output}")
        return

    with duckdb.connect(config={"TimeZone": "UTC"}) as db:
        manifest, snapshot_id = read_snapshot(args.snapshot, db)
        if args.command == "account-replay":
            costs = LEGACY if args.cost_model is None else cost_model(args.cost_model)
            orders = read_orders(args.orders) if args.orders else []
            seeded = parse_positions(args.position)
            if not orders and not (args.start and args.end and seeded):
                raise ValueError("沒有委託時須提供 --start、--end 與 --position")
            codes = sorted({order["stock_id"] for order in orders} | set(seeded))
            company_manifest, company_id = read_companies(args.companies, snapshot_id, db)
            missing = set(codes) - set(company_manifest["coverage"])
            if missing:
                raise ValueError(f"個股快照未包含：{sorted(missing)}")
            turnovers = read_liquidity_observations(args.companies, company_manifest, codes, db)
            first = args.start or min(order["day"] for order in orders)
            last = args.end or max(order["day"] for order in orders)
            all_sessions = [row[0] for row in db.execute(
                "SELECT day FROM taiex WHERE day <= ? ORDER BY day", [last],
            ).fetchall()]
            start_index = next(
                (index for index, day in enumerate(all_sessions) if day >= first), len(all_sessions),
            )
            sessions = all_sessions[max(0, start_index - args.lookback):]
            calendar = [row[0] for row in db.execute("SELECT day FROM taiex ORDER BY day").fetchall()]
            company_actions = read_company_actions(
                args.companies, company_manifest, codes, calendar,
            )
            case_sha = None
            if args.cases:
                case_sha = case_as_of(
                    args.cases, codes[0], datetime.combine(last, time(8, 30), tzinfo=TAIPEI),
                )["snapshot_sha256"]
            account, daily = replay_orders(
                db, orders, sessions, turnovers, initial_cash=args.initial_cash,
                lookback=args.lookback, fraction=args.fraction, cases=args.cases,
                initial_positions=seeded, company_actions=company_actions,
                costs=costs,
            )
            report = {
                "scope": "明確委託帳戶運算；不含選股訊號、策略目標或損益歸因",
                "market_snapshot_sha256": snapshot_id,
                "company_snapshot_sha256": company_id,
                "case_snapshot_sha256": case_sha,
                "initial_cash": args.initial_cash,
                "initial_positions": seeded,
                "parameters": {"lookback": args.lookback, "fraction": args.fraction},
                "final_cash": account.cash, "final_positions": account.positions,
                "receivables": account.receivables,
                "fills": [fill.record for fill in account.fills],
                "actions": account.actions, "daily": daily,
                "limitations": [
                    "execution prices are hand-entered, not simulated order-book fills",
                    "dividend payment dates are unknown; amounts remain receivables",
                    "no capital reduction, targets, open-price fills or strategy comparison",
                ],
            }
            if args.cost_model is not None:
                report["cost_model"] = costs.record
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "baseline-replay":
            costs = LEGACY if args.cost_model is None else cost_model(args.cost_model)
            validate_period(manifest, args.start, args.end)
            company_manifest, company_id = read_companies(args.companies, snapshot_id, db)
            panel = read_panel(args.panel) if args.panel else None
            codes = sorted({stock_code(code) for code in args.pool})
            if panel:
                codes = sorted({row["code"] for row in panel})
            if not codes:
                raise ValueError("請以 --pool 或 --panel 指定至少一檔股票")
            missing = set(codes) - set(company_manifest["coverage"])
            if missing:
                raise ValueError(f"個股快照未包含：{sorted(missing)}")
            all_sessions = [row[0] for row in db.execute(
                "SELECT day FROM taiex WHERE day <= ? ORDER BY day", [args.end],
            ).fetchall()]
            warmup = max(args.momentum_lookback + 1, args.liquidity_lookback)
            start_index = next(
                (index for index, day in enumerate(all_sessions) if day >= args.start),
                len(all_sessions),
            )
            sessions = all_sessions[max(0, start_index - warmup):]
            panel_report = None
            if panel:
                turnovers_all = {
                    code: dict(db.execute(
                        "SELECT day, turnover FROM company_daily WHERE stock_id = ?", [code],
                    ).fetchall())
                    for code in codes
                }
                eligible, excluded = eligibility(
                    panel, turnovers_all, all_sessions, args.start,
                    args.liquidity_lookback, args.min_turnover,
                )
                if not eligible:
                    raise ValueError("面板在起始日無任何合格股票")
                codes = sorted(row["code"] for row in eligible)
                panel_report = {
                    "source": str(args.panel), "count": len(panel),
                    "min_turnover": args.min_turnover,
                    "eligible": eligible, "excluded": excluded,
                }
            company_actions = read_company_actions(
                args.companies, company_manifest, codes,
                [row[0] for row in db.execute("SELECT day FROM taiex ORDER BY day").fetchall()],
            )
            account, daily = replay_baseline(
                db, codes, sessions, start=args.start, end=args.end,
                initial_cash=args.initial_cash, weight=args.weight, top=args.top,
                momentum_lookback=args.momentum_lookback,
                liquidity_lookback=args.liquidity_lookback, fraction=args.fraction,
                schedule=args.schedule, cases=args.cases,
                company_actions=company_actions, costs=costs,
            )
            report = {
                "scope": "具名池／分層面板功能基準；不是歷史選股母體、策略績效或 alpha 證據",
                "market_snapshot_sha256": snapshot_id,
                "company_snapshot_sha256": company_id,
                "pool": codes,
                "panel": panel_report,
                "group_exposure": (
                    group_exposure(account.positions, panel, {
                        code: db.execute(
                            "SELECT close FROM company_daily WHERE stock_id = ? AND day <= ? "
                            "ORDER BY day DESC LIMIT 1", [code, args.end],
                        ).fetchone()[0]
                        for code in codes
                    }) if panel else None
                ),
                "period": {"start": str(args.start), "end": str(args.end)},
                "parameters": {
                    "weight": args.weight, "top": args.top,
                    "momentum_lookback": args.momentum_lookback,
                    "liquidity_lookback": args.liquidity_lookback,
                    "fraction": args.fraction, "schedule": args.schedule,
                },
                "summary": performance(daily, args.initial_cash, args.start, args.end),
                "calendar_years": calendar_performance(
                    daily, args.initial_cash, args.start, args.end,
                ),
                "etf_0050": etf_baseline(db, args.start, args.end, args.initial_cash, costs),
                "final_cash": account.cash,
                "final_positions": account.positions,
                "fills": [fill.record for fill in account.fills],
                "daily": daily,
                "limitations": [
                    "panel is a convenience stratified sample, not a historical universe",
                    "decisions use prior close and fills use same-day close; no open price",
                    "dividend payment dates unknown; amounts remain receivables",
                    "no capital reduction, price limits, order book or forced liquidation",
                    "functional baseline only; returns are not strategy evidence",
                ],
            }
            if args.cost_model is not None:
                report["cost_model"] = costs.record
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "screen-pit-cases":
            company_manifest, company_id = read_companies(args.companies, snapshot_id, db)
            missing = set(args.stock) - set(company_manifest["coverage"])
            if missing:
                raise ValueError(f"個股快照未包含：{sorted(missing)}")
            listings, sources = read_listings(args.listings)
            turnovers = read_liquidity_observations(args.companies, company_manifest, args.stock, db)
            event_results = (
                {code: case_as_of(args.cases, stock_code(code), args.at) for code in args.stock}
                if args.cases else {}
            )
            results = screen_cases(
                db, args.stock, args.at, listings, sources, lookback=args.lookback,
                min_turnover=args.min_turnover, min_ratio=args.min_ratio,
                events_by_stock={code: value["events"] for code, value in event_results.items()},
                turnovers_by_stock=turnovers,
                facts_by_stock={stock_code(code): value["facts"] for code, value in event_results.items()},
            )
            print(json.dumps({
                "scope": "指定股票研究範例；非全市場或實際成交判定",
                "market_snapshot_sha256": snapshot_id, "company_snapshot_sha256": company_id,
                "listing_file_sha256": digest(args.listings.read_bytes()),
                "case_snapshot_sha256": (
                    next(iter(event_results.values()))["snapshot_sha256"] if event_results else None
                ),
                "decision_at": args.at.isoformat(),
                "parameters": {"lookback": args.lookback, "min_turnover": args.min_turnover,
                               "min_ratio": args.min_ratio},
                "requested_count": len(results),
                "passed_count": sum(row["screen_pass"] for row in results),
                "summary": summarize_screen(results),
                "results": results,
            }, ensure_ascii=False, indent=2))
            return
        if args.command == "sync-companies":
            validate_period(manifest, args.start, args.end)
            sessions = [day for (day,) in db.execute(
                "SELECT day FROM taiex WHERE day BETWEEN ? AND ? ORDER BY day", [args.start, args.end]
            ).fetchall()]
            sync_companies(
                args.stock, sessions, snapshot_id, args.output,
                cache=args.output.parent / f".{args.output.name}-raw-cache",
            )
            print(f"已建立個股快照：{args.output}")
            return
        if args.command == "build-panel":
            validate_period(manifest, args.date, args.date)
            sessions = [row[0] for row in db.execute(
                "SELECT day FROM taiex WHERE day < ? ORDER BY day", [args.date],
            ).fetchall()]
            rows = build_panel(
                sessions, args.date, args.lookback, args.per_industry,
                args.min_turnover, cache=args.output.parent / ".twse-raw-cache",
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            write_panel(rows, args.output)
            counts = {}
            for row in rows:
                counts[row["group"]] = counts.get(row["group"], 0) + 1
            print(json.dumps({
                "panel": str(args.output), "date": str(args.date),
                "lookback": args.lookback, "per_industry": args.per_industry,
                "min_turnover": args.min_turnover, "count": len(rows),
                "groups": counts,
            }, ensure_ascii=False, indent=2))
            return
        days = market_days(db)
        states = decisions(days)
        if args.command == "display":
            payload = _display_payload(args, db, days, states, manifest, snapshot_id)
            write_display(args.output, payload)
            print(f"已建立展示版：{args.output / 'index.html'}")
            return
        if args.command == "observe":
            watchlist_rows, watchlist_id = None, None
            names = {}
            if args.watchlist:
                if not args.companies:
                    raise ValueError("--watchlist 須搭配 --companies")
                watchlist_rows, watchlist_id = read_watchlist(args.watchlist)
                args.stock = [row["code"] for row in watchlist_rows]
                names.update({
                    row["code"]: row["name"] for row in watchlist_rows if row["name"]
                })
            payload = _display_payload(args, db, days, states, manifest, snapshot_id)
            for item in args.name:
                if "=" not in item:
                    raise ValueError(f"--name 格式須為 代號=公司名：{item}")
                code, name = item.split("=", 1)
                code, name = stock_code(code.strip()), name.strip()
                if not name:
                    raise ValueError(f"--name 公司名不得空白：{item}")
                names[code] = name
            series = load_series(db, payload)
            bundle = build_observatory(
                payload, series,
                names=names,
                universe=watchlist_rows,
                default_watchlist=(
                    [row["code"] for row in watchlist_rows if row["my_watchlist"]]
                    if watchlist_rows is not None else None
                ),
                watchlist_source=str(args.watchlist) if args.watchlist else None,
                watchlist_sha256=watchlist_id,
                market_series=load_market_series(db, payload),
            )
            write_observatory(args.output, bundle)
            print(f"已建立台股觀察室：{args.output / 'index.html'}")
            return
        if args.command == "card":
            observed = next((row for row in days if row.day == args.date), None)
            if observed is None:
                raise ValueError(f"快照沒有此台股交易日：{args.date}")
            options = {}
            if args.companies:
                company_manifest, company_id = read_companies(args.companies, snapshot_id, db)
                codes = sorted({stock_code(code) for code in args.stock}) or sorted(company_manifest["coverage"])
                if not set(codes) <= company_manifest["coverage"].keys():
                    raise ValueError("至少一個指定個股沒有在個股快照內")
                if not date.fromisoformat(company_manifest["start"]) <= args.date <= date.fromisoformat(
                    company_manifest["end"]
                ):
                    raise ValueError("決策日期須落在個股快照範圍內")
                evidence, evidence_id = read_evidence(args.evidence)
                stress_entry = (
                    last_stress_entry(days, states, args.date) if states[args.date][1] == "修復" else None
                )
                options = {
                    "companies": company_cards(db, days, args.date, codes, evidence, stress_entry=stress_entry),
                    "company_id": company_id, "evidence_id": evidence_id,
                    "stress_entry": stress_entry,
                }
            elif args.stock or args.evidence:
                raise ValueError("--stock 與 --evidence 須搭配 --companies")
            print(risk_card(observed, states[observed.day], snapshot_id, **options), end="")
            return

    validate_period(manifest, args.start, args.end)
    labels = stress_labels(days, args.end)
    results = simulate(days, states, args.start, args.end, delay=args.delay)
    write_reports(args.output, days, states, labels, results, args.start, args.end, args.delay, snapshot_id)
    print(f"已建立回測：{args.output / 'summary.md'}")


def validate_period(manifest, start, end):
    if not date.fromisoformat(manifest["start"]) <= start <= end <= date.fromisoformat(manifest["end"]):
        raise ValueError("指定區間須完整落在市場快照範圍內")


def main():
    parser = arguments()
    try:
        run(parser.parse_args())
    except (OSError, ValueError, KeyError, duckdb.Error) as error:
        parser.exit(1, f"股票研究：{error}\n")
