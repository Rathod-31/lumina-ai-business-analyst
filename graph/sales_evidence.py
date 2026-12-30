"""Independent checks of the SQLite sales subset. Never invoke the SQL planner here."""
import calendar
import hashlib
import json
import re
from datetime import date, timedelta

import sqlglot
from dateutil.relativedelta import relativedelta
from sqlglot import exp

from database.region_scope import SEPARATE, unresolved_location


def require(condition):
    if not condition:
        raise ValueError("Sales evidence mismatch")


def receipt(question, sql, info, rows, cap):
    """Detect downstream changes without persisting a second copy of the results."""
    data = json.dumps([question, sql, info, rows, cap], sort_keys=True, allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def measure(text):
    if re.search(r"\b(avg|average|mean)\b", text):
        return "avg_revenue", "ROUND(AVG(s.revenue), 2)"
    if re.search(r"\b(units?|quantity|volume)\b", text) and "transaction volume" not in text:
        require(not re.search(r"\b(revenue|turnover)\b", text))
        return "total_units", "SUM(s.quantity)"
    if (re.search(r"\b(how many|number of|count of) sales\b", text)
            or re.search(r"\b(orders?|transactions?|deals?)\b", text)
            and not re.search(r"\b(sales|revenue)\b", text)):
        return "order_count", "COUNT(*)"
    if re.search(r"\b(count|how many|number of|unique|distinct|fewest)\b", text):
        for noun in ("customer", "product"):
            if re.search(rf"\b{noun}s?\b", text):
                return noun + "_count", f"COUNT(DISTINCT s.{noun}_id)"
    require(re.search(r"\b(revenues?|sales|turnover|income|spend|spent|sell|top|bottom|"
                      r"highest|lowest|least|most|rank|best selling)\b", text))
    return "total_revenue", "ROUND(SUM(s.revenue), 2)"


def date_window(text, today):
    """Compute inclusive calendar bounds from the request, independently of period()."""
    require(not re.search(r"\b(weekly|weekends?|weekdays?|fortnight|tomorrow|fiscal|ytd|mtd)\b", text))
    periods = re.findall(r"\b(?:today|yesterday|(?:previous|current|this|last) (?:week|month|quarter|year))\b", text)
    require(len(periods) <= 1 or (len(periods) == 2 and two_months(text)))
    dates = re.findall(r"\b\d{4}-\d\d-\d\d\b", text)
    spans = re.findall(r"\b(?:last|previous|past|pichh?le) (\d+) (?:months?|mahine|mahino[n]?)\b", text)
    if spans:
        require(len(spans) == 1 and not dates and not periods and 1 <= int(spans[0]) <= 120)
        require(not re.search(r"\b(?:19|20)\d\d\b|\bq[1-4]\b", text))
        cutoff = today.replace(day=1)
        return cutoff - relativedelta(months=int(spans[0])), cutoff - timedelta(days=1)
    if dates:
        require(len(dates) <= 2)
        if len(dates) == 2:
            require(re.search(r"\bbetween\b|\b(to|through|until)\b|\d\s*[-–]\s*\d{4}-", text))
        return date.fromisoformat(dates[0]), date.fromisoformat(dates[-1])
    named = [n for n in range(1, 13) if re.search(
        rf"\b({calendar.month_name[n]}|{calendar.month_abbr[n]})\b", text, re.I)]
    quarters = re.findall(r"\bq([1-4])\b", text)
    years = re.findall(r"\b(?:19|20)\d\d\b", text)
    require(len(named) + len(quarters) <= 1 and len(years) <= 1)
    year = int(years[0]) if years else None
    if re.search(r"\b(last|previous) year\b", text):
        year = today.year - 1
    if re.search(r"\b(this|current) year\b", text):
        year = today.year
    if named or quarters:
        month = named[0] if named else 3 * int(quarters[0]) - 2
        length = 1 if named else 3
        if year is None:
            return month, month + length - 1
        start = date(year, month, 1)
        return start, start + relativedelta(months=length, days=-1)
    if year:
        end = today if re.search(r"\b(this|current) year\b", text) else date(year, 12, 31)
        return date(year, 1, 1), end
    if "yesterday" in text:
        return (today - timedelta(days=1),) * 2
    if "today" in text:
        return today, today
    if rolling := re.search(r"\b(last|past) (\d+) days?\b", text):
        return today - timedelta(days=int(rolling[2])-1), today
    month = today.replace(day=1)
    if two_months(text):
        return month - relativedelta(months=1), today
    if rel := re.search(r"\b(last|previous|current|this) (month|week|quarter)\b", text):
        start, delta = {
            "month": (month, relativedelta(months=1)),
            "quarter": (month.replace(month=1+3*((month.month-1)//3)), relativedelta(months=3)),
            "week": (today - timedelta(days=today.weekday()), timedelta(weeks=1)),
        }[rel[2]]
        if rel[1] in ("last", "previous"):
            return start - delta, start - timedelta(days=1)
        return start, today
    require(not re.search(r"\b(week|ytd|mtd|last|previous|past|next|q\d+|mahine)\b", text))
    return None


def two_months(text):
    return bool(re.search(r"\b(last|previous) month\b", text)
                and re.search(r"\b(this|current) month\b", text))


def interval(start, end):
    return f"s.sale_date >= '{start}' AND s.sale_date < '{end + timedelta(days=1)}'"


def excluded_regions(text):
    """Read the operand from word order independently of the compiler regex."""
    words = re.findall(r"\w+", text)
    markers = {"without", "exclude", "excluding", "except", "not", "minus", "bina",
               "alawa", "alava", "nahi", "but", "omit", "omitting", "skip", "skipping",
               "remove", "removing", "removed", "hatakar", "hataakar", "hata", "hataa",
               "chhodkar", "chodkar", "chhod", "chod"}
    positions = [i for i, word in enumerate(words) if word in markers or
                 (i and (words[i-1], word) in {("leave", "out"), ("leaving", "out"),
                                              ("other", "than"), ("apart", "from")})]
    if not positions:
        return set()
    require(len(positions) == 1)
    index = positions[0]
    before, after = words[:index], words[index+1:]
    marker = words[index]
    if marker in {"without", "out", "but"}:
        if marker == "but":
            require(before[-1:] == ["all"] or before[-2:] in (["all", "regions"], ["all", "region"]))
        require(after and after[1:2] not in (["or"], ["plus"]))
        operands = after[:1]
        if after[1:2] == ["and"]:
            require(len(after) == 3)
            operands.append(after[2])
    else:
        require(len(before) >= 2)
        if marker in {"bina", "alawa", "alava"}:
            require(before[-1] == "ke")
        else:
            require(before[-1] == "ko" and (marker in {"hatakar", "hataakar"} or
                    (marker in {"hata", "hataa"} and after[:1] == ["kar"])))
        operands = [before[-2]]
        if before[-3:-2] == ["and"]:
            require(len(before) == 4)
            operands.insert(0, before[0])
    regions = [w for w in words if w in {"north", "south", "east", "west", "central"}]
    require(regions == operands and len(set(regions)) == len(regions))
    return {name.title() for name in regions}


_CALENDAR_COMPARE = re.compile(
    r"compare revenue in (north|south|east|west|central) for ((?:(?:q[1-4]|[a-z]+) )?(?:19|20)\d\d) with last year")


def filters(text, today, excluded):
    if match := _CALENDAR_COMPARE.fullmatch(text):
        start, end = date_window(match[2], today)
        require(end < today)
        prior = start - relativedelta(years=1)
        # Shift the exclusive boundary so February includes leap day when applicable.
        prior_end = (end + timedelta(days=1)) - relativedelta(years=1, days=1)
        name = match[1].title()
        dates = f"({interval(prior, prior_end)}) OR ({interval(start, end)})"
        return f"r.name = '{name}' AND ({dates})", [name, f"matched periods {prior} to {prior_end} and {start} to {end}"]
    if "year-to-date" in text:
        region = re.fullmatch(r"compare year-to-date revenue in (north|south|east|west|central) with last year", text)
        require(region)
        prior = today - relativedelta(years=1)
        periods = " OR ".join(f"({interval(d.replace(month=1, day=1), d)})" for d in (prior, today))
        name = region[1].title()
        return f"r.name = '{name}' AND ({periods})", [name, f"year to date through {prior} and {today}"]
    clauses, labels = [], []
    span = date_window(text, today)
    if span:
        start, end = span
        if isinstance(start, date):
            clauses.append(interval(start, end))
            labels.append(f"{start} to {end}")
        else:
            clauses.append(f"SUBSTRING(s.sale_date, 6, 2) BETWEEN '{start:02}' AND '{end:02}'")
            labels.append(f"months {start:02}–{end:02} across all years")
    for field, options in [
        ("r.name", ["North", "South", "East", "West", "Central"]),
        ("p.category", ["Software", "Electronics", "Hardware", "Services"]),
        ("c.segment", ["Enterprise", "Mid-Market", "SMB"]),
    ]:
        values = [v for v in options if re.search(rf"\b{v.lower()}(?:ern)?\b", text)]
        if field == "r.name" and excluded:
            require(set(values) == excluded)
            clauses.extend(f"r.name <> '{name}'" for name in values)
            labels.append("excluding " + " and ".join(values))
        elif values:
            clauses.append(field + " IN (" + ", ".join(map(repr, values)) + ")")
            labels.extend(values)
    return " AND ".join(clauses), labels


FIELDS = {
    "customer": "c.name", "category": "p.category", "segment": "c.segment", "company": "b.name",
    "product": "p.name", "region": "r.name", "day": "SUBSTRING(s.sale_date, 1, 10)",
    "month": "SUBSTRING(s.sale_date, 1, 7)", "year": "SUBSTRING(s.sale_date, 1, 4)",
    "quarter": "SUBSTRING(s.sale_date, 1, 4) || '-Q' || CAST((CAST(SUBSTRING(s.sale_date, 6, 2) AS INTEGER) - 1) / 3 + 1 AS INTEGER)",
}


def groups(text, ranked):
    if "year-to-date" in text or _CALENDAR_COMPARE.fullmatch(text):
        return {"year"}
    expected = {key for key, word in zip(("month", "year", "quarter", "day"),
                                        ("monthly", "yearly", "quarterly", "daily"))
                if re.search(rf"\b{word}\b", text)}
    if SEPARATE.search(text) or re.search(r"\b(sabhi|saare|baaki|baki) regions?\b", text):
        expected.add("region")
    if two_months(text):
        expected.add("month")
    for key in FIELDS:
        noun = rf"{key}s?"
        if (re.search(rf"\b(by|each|across|per|which|compare|and|for every|highest|lowest|top|bottom) (?:\d+ )?{noun}\b", text)
                or re.search(rf"\b{noun}[- ]wise\b", text)
                or ranked and key not in ("month", "day", "year", "quarter") and re.search(rf"\b{noun}\b", text)):
            expected.add(key)
    return expected


def sql(node):
    return node.sql(dialect="sqlite") if node is not None else ""


def check_task_scope(part, plan):
    """Validate the original clause before its normalized wording replaces it."""
    text = part.lower()
    areas = re.findall(r"\b(?:north|south|east|west|central)\b", text)
    require(len(areas) <= 1)
    require(measure(text)[0] == plan.metric)
    actual = re.findall(r"'(North|South|East|West|Central)'", plan.sql)
    require(actual == [a.title() for a in areas])
    require(("r.name IN (" in plan.sql) == bool(areas))
    window = date_window(text, date.today())
    if window:
        require(interval(*window) in plan.sql)
    else:
        require("s.sale_date >=" not in plan.sql)


def check_sales(state, rows, today):
    question = state.get("sql_question", state["question"])
    info = state["sales_metric"]
    cap, fingerprint = state.pop("_sales_receipt")
    require(receipt(question, state["sql"], info, rows, cap) == fingerprint)
    text = " ".join(question.lower().split()).rstrip("?.!").rstrip()
    require(not re.search(r"\b(cancel(?:l?ed|lations?)|delivered|pending|returned|completed|shipped|"
                          r"refunded|unpaid|paid|failed|order status)\b", text))
    require(not re.search(r"\b(no|zero|without|0) (recorded )?(orders?|sales|revenue|transactions?)\b", text))
    if re.search(r"\bcompare\b.*\b(with|to) (last|previous) year\b", text):
        require(_CALENDAR_COMPARE.fullmatch(text) or re.fullmatch(
            r"compare year-to-date revenue in (north|south|east|west|central) with last year", text))
    elif not text.startswith("compare "):
        text = re.sub(r"\b(year[ -]to[ -]date|ytd)\b", "this year", text)
    numbers = "one two three four five six seven eight nine ten".split()
    for n, word in enumerate(numbers, 1):
        text = re.sub(rf"\b(top|bottom|which) {word}\b", rf"\g<1> {n}", text)
    text = re.sub(r"\bwhich (\d+) customers spent the most\b", r"top \1 customers by revenue", text)
    text = re.sub(r"\bwhich (\d+) customers spent the least\b", r"bottom \1 customers by revenue", text)
    require(not re.search(r"\bwhich \d+ (products?|customers?|regions?|categories|months?|quarters?)\b", text))
    text = re.sub(r"\bbest (?=(month|year|quarter|day) by (sales|revenue)\b)", "highest ", text)
    text = re.sub(r"\bworst (?=(month|year|quarter|day) by (sales|revenue)\b)", "lowest ", text)
    require(not re.search(r"\b(best(?! selling)|worst)\b", text))
    text = re.sub(r"\bbikri\b", "sales", text)
    for term, replacement in [
        (r"product categor(?:y|ies)|categories", "category"), (r"customer segments?", "segment"),
        (r"mid market", "mid-market"), (r"pichh?le (?:mahin(?:e|o|on)|months?)", "last month"),
        (r"(?:iss?|this) (?:month|mahine)", "this month"), (r"aur", "and"),
        (r"har", "each"), (r"sabse (?:zyada|zyda|jyada|jada|adhik)", "highest"),
        (r"sabse (?:kam|kum)", "lowest"),
        (r"companies", "company"), (r"territor(?:y|ies)", "region"), (r"buyers?", "customer"),
    ]:
        text = re.sub(rf"\b(?:{term})\b", replacement, text)
    require(not re.search(r"\b(excluding|except|before|after|since|above|below|versus|vs)\b", text))
    require(not unresolved_location(text))
    dual = bool(re.search(r"\b(dono|both)\b", text) and re.search(r"\b(revenue|sales)\b", text)
                and re.search(r"\b(quantity|units?)\b", text))
    require(bool(info.get("include_units")) == dual)
    if dual:
        require(" and " in text and not re.search(r"\b(order|orders|count|avg|average|mean|transactions?)\b", text))
        text = re.sub(r"\b(quantity|units?)( sold)?\b", "", text)
    require(not re.search(r"\b(revenue|sales|turnover) (and|plus|or) (total )?(orders?|units?|quantity|transactions?)\b", text))
    # A single query cannot verify two separately scoped measurements.
    # This check also covers direct sales reads that bypass chat planning.
    measures = re.findall(r"\b(?:sales|revenue|turnover|orders?|units?|quantity)\b", text)
    areas = re.findall(r"\b(?:north|south|east|west|central)\b", text)
    if not dual:
        require(not (len(areas) >= 2 and len(measures) >= 2))
        require(not ({"sales", "revenue", "turnover"}.intersection(measures)
                     and {"orders", "order", "units", "quantity"}.intersection(measures)))
    metric, aggregate = measure(text)
    rank = re.search(r"\b(top|bottom|highest|lowest|most|least|fewest|rank|best selling)\b(?: (\d+))?", text)
    split = rank and re.search(r"\b(?:per|within|each|every) (?:each )?(region|category)s?\b", text)
    if split:
        partition = split[1]
        require(info["dimensions"] == [partition, "product"])
    ordinal = re.search(r"\b(?:second|2nd)[ -](highest|lowest)\b", text)
    dims = info["dimensions"]
    require(metric == info["metric"] and set(dims) == groups(text, rank) and len(dims) == len(set(dims)))
    excluded = excluded_regions(text)
    if match := _CALENDAR_COMPARE.fullmatch(text):
        year = int(match[2][-4:])
        years = [row["year"] for row in rows]
        require(years == sorted(set(years)) and set(years) <= {str(year-1), str(year)})
    if "region" in dims:
        allowed = {"North", "East", "West", "South", "Central"}
        named = {r for r in allowed if re.search(rf"\b{r.lower()}(?:ern)?\b", text)}
        expected_regions = allowed - excluded if excluded else (named or allowed)
        require(all(row["region"] in expected_regions for row in rows))
    where, labels = filters(text, today, excluded)
    if ordinal:
        labels.append("second " + ordinal[1])
    if "sale_date" not in where:
        labels.append("all recorded dates")

    outer = sqlglot.parse_one(state["sql"], read="sqlite")
    require(isinstance(outer, exp.Select))
    selects = list(outer.find_all(exp.Select))
    require(len(selects) == (3 if split else 1))
    base = selects[-1]
    for node in selects:
        require(all(not val or key in {"expressions", "from", "order", "where", "joins", "group", "limit", "offset"}
                    for key, val in node.args.items()))
    require(sql(base.args["from"]) == "FROM sales AS s")
    require(sql(base.args.get("where")) == ("WHERE " + where if where else ""))
    keys = [FIELDS[d] for d in dims]
    projection = [f"{FIELDS[d]} AS {d}" for d in dims] + [f"{aggregate} AS {metric}"]
    if dual:
        projection.append("SUM(s.quantity) AS total_units")
    if split:
        projection.append("s.product_id AS pid")
    require([sql(x) for x in base.expressions] == projection)
    required = {"r": ("regions", "region"), "p": ("products", "product"),
                "c": ("customers", "customer"), "b": ("companies", "company")}
    joins = [f"JOIN {table} AS {alias} ON {alias}.id = s.{key}_id"
             for alias, (table, key) in required.items() if alias + "." in " ".join(keys + [where])]
    require([sql(j) for j in base.args.get("joins", [])] == joins)
    keys.extend(f"s.{d}_id" for d in dims if d in ("customer", "company", "product"))
    require(sql(base.args.get("group")) == ("GROUP BY " + ", ".join(keys) if keys else ""))
    limit = cap
    if rank:
        direction = "ASC" if rank[1] in ("bottom", "lowest", "least", "fewest") else "DESC"
        n = int(rank[2] or (10 if rank[1] in ("top", "bottom") else 1))
        if split:
            labels.append(f"{rank[1]} {n} per {partition}")
            middle = selects[1]
            require([sql(x) for x in outer.expressions] == [partition, "product", metric])
            require([sql(x) for x in middle.expressions] == [
                "g.*", f"ROW_NUMBER() OVER (PARTITION BY {partition} ORDER BY {metric} {direction}, product, pid) AS pos"])
            require(sql(outer.args.get("where")) == f"WHERE pos <= {n}")
            require(sql(outer.args.get("order")) == f"ORDER BY {partition}, pos")
            for node in (middle, base):
                require(not any(node.args.get(k) for k in ("order", "limit", "offset")))
            require(not any(node.args.get(k) for node in (middle, outer) for k in ("group", "joins")))
            require(not middle.args.get("where"))
        else:
            if rank[1] != "rank":
                limit = n
            require(sql(base.args.get("order")) == f"ORDER BY {metric} {direction}, " + ", ".join(keys))
    elif keys:
        chronological = any(d in dims for d in ("year", "month", "quarter", "day"))
        ordering = keys if chronological else [metric + " DESC", *keys]
        if "year-to-date" in text or _CALENDAR_COMPARE.fullmatch(text):
            ordering = ["year"]
        require(sql(base.args.get("order")) == "ORDER BY " + ", ".join(ordering))
    else:
        require(not base.args.get("order"))
    require(sql(outer.args.get("limit")) == f"LIMIT {limit}")
    require(sql(outer.args.get("offset")) == ("OFFSET 1" if ordinal else ""))
    require(info["scope"] == ", ".join(labels))
